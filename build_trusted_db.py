#!/usr/bin/env python3
# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
"""Build an offline retailer station database. Standard library only."""
import argparse
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path


def norm(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def yes(p, key):
    return str(p.get(key, '')).lower() in ('yes', 'true', '1')


def distance(a, b):
    lat1, lat2 = map(math.radians, (a['latitude'], b['latitude']))
    dlat = lat2-lat1
    dlon = math.radians(b['longitude']-a['longitude'])
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 12742000*math.asin(min(1, math.sqrt(h)))


def classify(p, source, rules):
    brand = str(p.get('brand') or '').lower()
    name = str(p.get('name') or '').lower()
    positive = [k for k in rules['gasoline_keys'] if yes(p, k)]
    negative = str(p.get('fuel:gasoline', '')).lower() == 'no' or (source == 'travelcenters_of_america_us' and all(str(p.get(k, '')).lower() == 'no' for k in ('fuel:octane_87', 'fuel:octane_89', 'fuel:octane_93')))
    if negative:
        gas = 'conflict' if positive else 'no'
    elif positive:
        gas = 'confirmed'
    elif p.get('amenity') == 'fuel' and source in rules['inferred_fuel_sources']:
        gas = 'inferred'
    else:
        gas = 'unknown'
    travel = brand in rules['travel_center_brands']
    rv = 'unknown'
    if yes(p, 'rv') or yes(p, 'sanitary_dump_station'):
        rv = 'rv_amenity'
    elif travel or yes(p, 'hgv') or p.get('highway') == 'services':
        rv = 'likely'
    if any(str(p.get(k, '')).lower() in ('no', 'private') for k in ('rv', 'motorhome')):
        rv = 'restricted'
    blocked = (brand in rules['excluded_brands'] or 'cardlock' in name or
               p.get('shop') == 'truck_repair' or gas in ('no', 'conflict') or
               rv == 'restricted' or any(str(p.get(k, '')).lower() in ('private', 'no', 'customers_only') for k in ('access', 'motorcar')) or
               any(yes(p, k) for k in ('closed', 'disused', 'abandoned', 'seasonal')) or
               str(p.get('opening_hours', '')).lower() in ('closed', 'off'))
    approved = brand in rules['approved_brands']
    if source == 'seven_eleven_ca_us' and not brand and p.get('amenity') == 'fuel':
        approved = True  # retailer dataset, exact fuel brand unknown
    hours = str(p.get('opening_hours') or '')
    tier = 0 if blocked else 4
    if not blocked and approved and gas == 'confirmed' and brand not in rules['deferred_brands']:
        tier = 3
        if travel and rv in ('likely', 'rv_amenity') and (yes(p, 'hgv') or p.get('highway') == 'services' or source == 'travelcenters_of_america_us'):
            tier = 2
    exception = False
    if not blocked and approved and gas == 'inferred' and brand not in rules['deferred_brands']:
        exception = any(
            source == rule['source'] and brand in rule['brands']
            and rv in rule['rv_access']
            and rule.get('name_contains', '') in name
            for rule in rules.get('inferred_tier2_rules', [])
        )
        if exception:
            tier = 2
    reason = f'gas={gas}; evidence={",".join(positive) or "none"}; rv={rv}; approved={approved}; blocked={blocked}; inferred_exception={exception}'
    return gas, rv, tier, reason


def shop_identity(features):
    shops = defaultdict(list)
    for f in features:
        p = f.get('properties') or {}
        ref = str(p.get('ref') or '')
        if ref.endswith('_SHOP') and p.get('shop') == 'convenience':
            shops[ref[:-5]].append(p)
    return shops


def matched_shop(p, shops):
    if p.get('amenity') != 'fuel' or not p.get('ref'):
        return None
    keys = ('addr:street_address', 'addr:city', 'addr:state', 'addr:country')
    candidates = [s for s in shops.get(str(p['ref']), [])
                  if all(norm(p.get(k)) and norm(p.get(k)) == norm(s.get(k)) for k in keys)]
    return candidates[0] if len(candidates) == 1 else None


def load(directory, rules):
    counts = Counter()
    rows = []
    for path in sorted(directory.glob('*.geojson')):
        source = path.stem
        data = json.loads(path.read_text())
        shops = shop_identity(data['features']) if source == 'seven_eleven_ca_us' else {}
        for f in data['features']:
            counts['input'] += 1
            p = f.get('properties') or {}
            if str(p.get('addr:country', '')).upper() not in ('US', 'USA', 'UNITED STATES'):
                counts['non_us'] += 1
                continue
            try:
                g = f['geometry']
                if g['type'] != 'Point':
                    raise ValueError('not point')
                lon, lat = map(float, g['coordinates'][:2])
                if not (math.isfinite(lat) and math.isfinite(lon) and 18 <= lat <= 72 and -180 <= lon <= -60):
                    raise ValueError('coordinate bounds')
            except (KeyError, TypeError, ValueError, IndexError):
                counts['invalid_geometry'] += 1
                continue
            gas, rv, tier, reason = classify(p, source, rules)
            shop = matched_shop(p, shops)
            display_name = str(p.get('name') or p.get('brand') or 'Unnamed fuel location')
            if shop and display_name == 'Unnamed fuel location':
                display_name = str(shop.get('name') or shop.get('brand') or display_name)
                if display_name != 'Unnamed fuel location':
                    reason += '; identity=matched_shop; shop_ref=' + str(shop['ref'])
                    counts['shop_identity_enriched'] += 1
            rows.append(dict(source=source, feature_id=str(f.get('id') or ''), ref=str(p.get('ref') or ''), latitude=lat, longitude=lon, name=display_name, brand=str(p.get('brand') or ''), address=str(p.get('addr:street_address') or ''), city=str(p.get('addr:city') or ''), state=str(p.get('addr:state') or ''), postcode=str(p.get('addr:postcode') or ''), phone=str(p.get('phone') or ''), website=str(p.get('website') or ''), opening_hours=str(p.get('opening_hours') or ''), gasoline=gas, rv_access=rv, tier=tier, reason=reason, source_date=rules['source_dates'].get(source, rules['source_dates']['default']), tags_json=json.dumps(p, ensure_ascii=False)))
    return rows, counts


def dedupe(rows, meters):
    # Conservative identity match: same brand AND street address, or same source/ref.
    # No proximity-only merges, no cross-brand attribute promotion.
    index = defaultdict(list)
    groups = []
    for r in rows:
        keys = []
        if r['brand'] and r['address'] and r['city']:
            keys.append(('address', norm(r['brand']), norm(r['address']), norm(r['city']), norm(r['state'])))
        if r['ref']:
            keys.append(('ref', r['source'], r['ref']))
        candidates = {i for k in keys for i in index[k]}
        match = next((i for i in sorted(candidates) if all(distance(r, x) <= meters for x in groups[i])), None)
        if match is None:
            match = len(groups)
            groups.append([])
        groups[match].append(r)
        for k in keys:
            if match not in index[k]:
                index[k].append(match)
    return groups


def build(directory, output, rules):
    rows, counts = load(directory, rules)
    if not rows:
        raise ValueError('No valid US records; refusing to replace database')
    groups = dedupe(rows, rules['dedupe_meters'])
    temp = output.with_name(output.name + '.tmp')
    if temp.exists():
        temp.unlink()
    db = sqlite3.connect(temp)
    try:
        db.executescript('''CREATE TABLE stations (id INTEGER PRIMARY KEY, source TEXT, feature_id TEXT, ref TEXT, latitude REAL, longitude REAL, name TEXT, brand TEXT, address TEXT, city TEXT, state TEXT, postcode TEXT, phone TEXT, website TEXT, opening_hours TEXT, gasoline TEXT, rv_access TEXT, tier INTEGER, reason TEXT, source_date TEXT, tags_json TEXT);
        CREATE VIRTUAL TABLE station_rtree USING rtree(id,min_latitude,max_latitude,min_longitude,max_longitude);
        CREATE TABLE station_sources(station_id INTEGER REFERENCES stations(id), record_json TEXT NOT NULL);
        CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
        CREATE INDEX station_tier ON stations(tier);
        CREATE INDEX station_brand ON stations(brand);
        CREATE INDEX idx_station_source_ref ON stations(source,ref);
        CREATE INDEX source_station ON station_sources(station_id);
        CREATE VIEW recommended_stations AS SELECT * FROM stations WHERE tier IN (1,2);''')
        for i, group in enumerate(groups, 1):
            # Negative or contradictory evidence wins; otherwise prefer strongest record.
            r = min(group, key=lambda x: (x['tier'] if x['tier'] else -1, x['gasoline'] != 'confirmed', not bool(x['opening_hours']), x['source']))
            cols = list(r)
            db.execute('INSERT INTO stations(id,'+','.join(cols)+') VALUES ('+','.join('?' for _ in range(len(cols)+1))+')', [i]+[r[k] for k in cols])
            db.execute('INSERT INTO station_rtree VALUES (?,?,?,?,?)', (i,r['latitude'],r['latitude'],r['longitude'],r['longitude']))
            db.executemany('INSERT INTO station_sources VALUES (?,?)', [(i,json.dumps(x,ensure_ascii=False)) for x in group])
        db.executemany('INSERT INTO metadata VALUES (?,?)', [('schema_version','1'),('provider','All The Places'),('rules',json.dumps(rules)),('coverage','US retailer records; completeness unverified')])
        db.commit()
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('SQLite integrity check failed')
        print('Input:', dict(counts))
        print('Valid US records:', len(rows), 'Groups:',len(groups),'Merged:',len(rows)-len(groups))
        for title, sql in [('TIERS','SELECT tier,count(*) FROM stations GROUP BY tier ORDER BY tier'),('GASOLINE','SELECT gasoline,count(*) FROM stations GROUP BY gasoline'),('BRANDS BY TIER','SELECT brand,tier,count(*) FROM stations GROUP BY brand,tier ORDER BY brand,tier'),('RECOMMENDED BY STATE','SELECT state,count(*) FROM recommended_stations GROUP BY state ORDER BY state')]:
            print('\n'+title)
            for row in db.execute(sql): print(*row,sep='\t')
    finally:
        db.close()
    temp.replace(output)
    print('\nDatabase:',output,output.stat().st_size,'bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=Path('data/trusted'))
    parser.add_argument('--rules',type=Path,default=Path('trusted_rules.json'))
    parser.add_argument('-o','--output',type=Path,default=Path('rvfuel-trusted.sqlite3'))
    args = parser.parse_args()
    build(args.input,args.output,json.loads(args.rules.read_text()))


if __name__ == '__main__':
    main()
