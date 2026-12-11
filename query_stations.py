#!/usr/bin/env python3
# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
"""Offline fuel station search. Distances are estimates, not routed distances."""
import argparse
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path

EARTH_MI = 3958.7613
def fuel_status(fuel, thresholds):
    if fuel is None: return 'UNKNOWN'
    for threshold, status in zip(thresholds, ('CRITICAL','RESERVE','REFUEL SOON','PLAN STOP')):
        if fuel <= threshold: return status
    return 'NORMAL'


DEFAULT_ARRIVAL_THRESHOLDS = (5, 15, 25)


def arrival_risk(fuel, thresholds=DEFAULT_ARRIVAL_THRESHOLDS):
    if fuel is None: return None
    if fuel <= 0: return 'UNREACHABLE'
    for threshold, risk in zip(thresholds, ('CRITICAL', 'HIGH', 'MODERATE')):
        if fuel < threshold: return risk
    return 'LOW'


def source_dates(db):
    dates = [r[0] for r in db.execute("SELECT DISTINCT source_date FROM stations WHERE tier IN (1,2) AND source_date IS NOT NULL AND source_date != '' ORDER BY source_date")]
    return dates


def unique_fallback(rows, fallback):
    ids = {r['id'] for r in rows}
    return [r for r in fallback if r['id'] not in ids]


def distance_bearing(lat, lon, lat2, lon2):
    a, b = map(math.radians, (lat, lat2))
    d = math.radians(lon2 - lon)
    h = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(d/2)**2
    distance = 2*EARTH_MI*math.asin(math.sqrt(min(1, max(0, h))))
    bearing = math.degrees(math.atan2(math.sin(d)*math.cos(b), math.cos(a)*math.sin(b)-math.sin(a)*math.cos(b)*math.cos(d))) % 360
    return distance, bearing


def candidates(db, lat, lon, radius, tiers=(1,2)):
    angle = min(math.pi, radius/EARTH_MI)
    delta = math.degrees(angle)
    south, north = max(-90, lat-delta), min(90, lat+delta)
    sql = 'SELECT s.id,s.source,s.feature_id,s.ref,s.brand,s.name,s.city,s.state,s.address,s.latitude,s.longitude,s.gasoline,s.rv_access,s.tier,s.reason,s.source_date,s.opening_hours FROM station_rtree r JOIN stations s ON s.id=r.id WHERE s.tier IN (' + ",".join("?" for _ in tiers) + ') AND r.max_latitude>=? AND r.min_latitude<=?'
    args = [*tiers, south, north]
    if south > -90 and north < 90:
        width = math.degrees(math.asin(min(1, math.sin(angle)/math.cos(math.radians(lat)))))
        west, east = lon-width, lon+width
        if west < -180:
            sql += ' AND (r.min_longitude<=? OR r.max_longitude>=?)'
            args += [east, west+360]
        elif east > 180:
            sql += ' AND (r.max_longitude>=? OR r.min_longitude<=?)'
            args += [west, east-360]
        else:
            sql += ' AND r.max_longitude>=? AND r.min_longitude<=?'
            args += [west, east]
    return db.execute(sql, args)


def search(db, a, low, high, heading=None, fuel=False, tiers=(1,2), beyond=False):
    results = []
    factor = a.road_factor if heading is not None or fuel else 1
    for row in candidates(db, a.lat, a.lon, high/factor, tiers):
        if row['tier'] not in tiers or row['gasoline'] not in ('confirmed', 'inferred'):
            continue
        air, bearing = distance_bearing(a.lat, a.lon, row['latitude'], row['longitude'])
        road = air*a.road_factor
        distance = air*factor
        deviation = abs((bearing-heading+180)%360-180) if heading is not None else None
        if not low <= distance <= high or (deviation is not None and air > 1e-6 and deviation > a.angle):
            continue
        arrival = conservative = None
        if a.fuel is not None:
            arrival = a.fuel - 100*road/(a.mpg*a.tank)
            conservative = a.fuel - 100*road/(a.mpg*(1-a.margin)*a.tank)
            if conservative <= 0 and not beyond:
                continue
        preserves = conservative >= a.reserve if conservative is not None else None
        result = {k: row[k] for k in ('id','source','feature_id','ref','brand','city','state','address','latitude','longitude','gasoline','rv_access','tier','reason','source_date','opening_hours')}
        result.update(name=row['name'] or row['brand'] or 'Unnamed station', air_miles=air, road_miles=road, bearing=bearing, deviation=deviation, arrival_pct=arrival, conservative_pct=conservative, preserves_reserve=preserves)
        result['arrival_risk'] = arrival_risk(conservative, getattr(a, 'arrival_thresholds', DEFAULT_ARRIVAL_THRESHOLDS))
        # Ahead: maximize distance while preserving reserve. Otherwise prefer proximity.
        # Gasoline evidence is diagnostic only.
        rv_quality = {'rv_amenity': 0, 'likely': 1}.get(row['rv_access'], 2)
        if fuel and heading is not None:
            score = (not preserves, -road if preserves else road, row['tier'], rv_quality)
        else:
            score = (distance, row['tier'], rv_quality)
        results.append((score, row['id'], result))
    results.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in results], len(results)


def emergency_search(db, a, reach, ahead, nearby):
    """Separate emergency results; never alter normal ranking."""
    best = max((r['conservative_pct'] for r in ahead + nearby), default=0)
    trigger = best < getattr(a, 'arrival_thresholds', DEFAULT_ARRIVAL_THRESHOLDS)[0]
    if not trigger and ahead:
        return 'normal', [], []
    # Full range, all directions; include lower confidence only with gasoline evidence.
    tiers = (1,2,3) if trigger else (1,2)
    rows, _ = search(db,a,0,reach,None,True,tiers)
    if trigger and not rows and getattr(a,'allow_tier4',False):
        rows,_ = search(db,a,0,reach,None,True,(4,))
    if rows:
        return ('emergency' if trigger else 'no_ahead'), rows, []
    # Beyond-range results are diagnostic only, never reachable suggestions.
    distant,_ = search(db,a,0,max(100,reach+50),None,True,(1,2,3),True)
    distant = [r for r in distant if r['conservative_pct'] <= 0]
    return 'no_range', [], distant[:3]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',default='rvfuel-trusted.sqlite3')
    for key in ('lat','lon','heading','radius','min-distance','max-distance','fuel','mpg'):
        p.add_argument('--'+key,type=float,required=key in ('lat','lon'))
    for key,default in [('tank',55),('reserve',25),('angle',30),('road-factor',1.15),('margin',0.15),('fallback-radius',30)]:
        p.add_argument('--'+key,type=float,default=default)
    p.add_argument('--limit',type=int,default=10)
    p.add_argument('--json',action='store_true')
    p.add_argument('--thresholds', type=float, nargs=4, default=[15,25,30,40], metavar=('CRITICAL','RESERVE','SOON','PLAN'))
    p.add_argument('--arrival-thresholds', type=float, nargs=3, default=DEFAULT_ARRIVAL_THRESHOLDS, metavar=('HIGH','MODERATE','LOW'))
    a=p.parse_args()
    if not 0 < a.arrival_thresholds[0] < a.arrival_thresholds[1] < a.arrival_thresholds[2] <= 100:
        p.error('invalid arrival thresholds')
    if not all(math.isfinite(x) for x in a.thresholds) or not 0 <= a.thresholds[0] < a.thresholds[1] < a.thresholds[2] < a.thresholds[3] <= 100:
        p.error('invalid thresholds')
    if any(isinstance(v,float) and not math.isfinite(v) for v in vars(a).values()): p.error('numeric values must be finite')
    if not (-90<=a.lat<=90 and -180<=a.lon<=180 and 0<=a.reserve<=100 and 0<=a.angle<=180 and 0<=a.margin<1 and a.tank>0 and a.road_factor>=1 and a.limit>0 and a.fallback_radius>=0): p.error('invalid configuration or coordinates')
    if (a.fuel is None)!=(a.mpg is None) or (a.fuel is not None and not (0<=a.fuel<=100 and a.mpg>0)): p.error('provide fuel 0–100 and positive MPG together')
    if a.heading is not None and not 0<=a.heading<=360: p.error('heading must be 0–360')
    ranges=None
    if a.radius is not None:
        if any(v is not None for v in (a.heading,a.min_distance,a.max_distance,a.fuel)): p.error('radius mode is separate from ahead and fuel modes')
        low,high,mode=0,a.radius,'local'
    elif a.fuel is not None:
        if a.heading is None or a.min_distance is not None or a.max_distance is not None: p.error('fuel mode requires heading and no explicit distance window')
        total=a.fuel*a.tank/100*a.mpg
        target=max(0,(a.fuel-a.reserve)*a.tank/100*a.mpg)
        safe=target*(1-a.margin)
        ranges=dict(gallons=a.fuel*a.tank/100,empty_miles=total,reserve_miles=target,conservative_empty_miles=total*(1-a.margin),conservative_reserve_miles=safe)
        low,high,mode=0,ranges['conservative_empty_miles'],'fuel'
    else:
        if a.heading is None or a.min_distance is None or a.max_distance is None: p.error('provide radius, heading and distance window, or heading and fuel/MPG')
        low,high,mode=a.min_distance,a.max_distance,'ahead'
    if not 0<=low<=high: p.error('invalid distance window')
    start=time.perf_counter()
    try:
        with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row
            metadata=dict(db.execute('SELECT key,value FROM metadata'))
            dates=source_dates(db)
            rows,raw=search(db,a,low,high,a.heading,mode=='fuel')
            fallback,fallback_raw=search(db,a,0,min(a.fallback_radius, ranges['conservative_empty_miles']),None,True) if mode=='fuel' else ([],0)
    except (sqlite3.Error, OSError, ValueError) as exc:
        p.exit(1,f'Database error: {exc}\n')
    fallback=unique_fallback(rows[:a.limit],fallback)
    date_label = dates[0] if len(dates)==1 else f'{dates[0]} to {dates[-1]}' if dates else 'unknown'
    output=dict(mode=mode,coverage=metadata.get('coverage','unknown'),source_date=date_label,source_dates=dates,window_miles=[low,high],ranges=ranges,count=len(rows),raw_count=raw,fallback_raw_count=fallback_raw,fallback_count=len(fallback),fuel_status=fuel_status(a.fuel,a.thresholds),station_status=('reserve_preserving_candidate' if any(r['conservative_pct']>=a.reserve for r in rows) else 'reserve_preserving_nearby' if any(r['preserves_reserve'] for r in fallback) else 'reserve_required' if rows or fallback else 'no_reachable_trusted_candidate') if mode=='fuel' else None,coverage_status='unverified_at_search_window',stations=rows[:a.limit],fallback=fallback[:5],elapsed_ms=(time.perf_counter()-start)*1000,warning='Estimated distances only; coverage, road access, fuel availability and opening status are not guaranteed.')
    if a.json:
        print(json.dumps(output,indent=2)); return
    print(f"Coverage: {output['coverage']} | Source date: {output['source_date']}")
    if ranges:
        print('Fuel status:', output['fuel_status'])
        for k,v in ranges.items(): print(f'{k:30s} {v:7.1f}')
    print(f'Window: {low:.1f}–{high:.1f} miles ({"air" if mode=="local" else "estimated road"}) | {len(rows)} candidates (trusted only)')
    def display(items):
        print(f'{"Station":32s} {"Air":>6s} {"Road~":>6s} {"Brg":>4s} {"Fuel%":>6s} {"Safe%":>6s}  Risk / Gasoline / RV access / tier')
        for r in items:
            f=lambda x: '-' if x is None else f'{x:.1f}'
            print(f"{r['name'][:32]:32s} {r['air_miles']:6.1f} {r['road_miles']:6.1f} {r['bearing']:4.0f} {f(r['arrival_pct']):>6s} {f(r['conservative_pct']):>6s}  {r['arrival_risk'] or '-'} / {r['gasoline']} / {r['rv_access']} / {r['tier']}")
            print('    ' + ', '.join(str(x) for x in (r['city'], r['state']) if x) + (f" | Store/ref: {r['ref']}" if r['ref'] else ''))
        if not items: print('No matching mapped stations.')
    display(output['stations'])
    if mode=='fuel':
        print(f'\nNearby fallback (within {a.fallback_radius:g} estimated road miles, any heading):'); display(output['fallback'])
        if not any(r['conservative_pct']>=a.reserve for r in rows): print('WARNING: No matching ahead station preserves the conservative reserve.')
        print('Station status:', output['station_status'])
    print(f"\nQuery: {output['elapsed_ms']:.2f} ms. {output['warning']}")


if __name__=='__main__':
    main()
