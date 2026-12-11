# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
import json
import tempfile
import unittest
from pathlib import Path
import sqlite3
from build_trusted_db import classify, build, load

RULES = json.loads(Path(__file__).with_name('trusted_rules.json').read_text())

class Tests(unittest.TestCase):
    def test_classification(self):
        for source, props, tier in [
            ('loves_us', {'brand': "Love's", 'fuel:octane_87':'yes','hgv':'yes'},2),
            ('pilot_flying_j', {'brand':'Pilot','amenity':'fuel','hgv':'yes'},4),
            ('circle_k', {'brand':'Circle K','fuel:gasoline':'yes'},3),
            ('loves_us', {'brand':'Speedco','fuel:octane_87':'yes'},0),
            ('travelcenters_of_america_us', {'brand':'TA', **{f'fuel:octane_{n}':'no' for n in (87,89,93)}},0),
            ('maverik', {'brand':'Maverik','fuel:e15':'yes','rv':'yes'},4),
        ]:
            with self.subTest(source=source, props=props):
                self.assertEqual(classify(props,source,RULES)[2],tier)

    def test_inferred_exceptions(self):
        for source, props, expected in [
            ('pilot_flying_j', {'brand':'Pilot','name':'Pilot Travel Center'},2),
            ('pilot_flying_j', {'brand':'Flying J','name':'Flying J Travel Center Cardlock'},0),
            ('pilot_flying_j', {'brand':'Pilot','name':'Pilot Travel Center','access':'private'},0),
            ('pilot_flying_j', {'brand':'Pilot','name':'Pilot Travel Center','fuel:gasoline':'no'},0),
            ('pilot_flying_j', {'brand':'Pilot','name':'Pilot'},4),
            ('bucees_us', {'brand':"Buc-ee's"},2),
            ('maverik', {'brand':'Maverik','rv':'yes'},2),
            ('maverik', {'brand':'Maverik','hgv':'yes'},4),
            ('maverik', {'brand':'Maverik','rv':'yes','seasonal':'yes'},0),
        ]:
            with self.subTest(props=props):
                gas, rv, tier, reason = classify({'amenity':'fuel', **props},source,RULES)
                self.assertEqual(tier,expected)
                if tier == 2:
                    self.assertEqual(gas,'inferred')

    def test_shop_identity(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            base = {'addr:country':'US','addr:street_address':'123 Main St',
                    'addr:city':'Example','addr:state':'CO'}
            fuel = dict(base, ref='123', amenity='fuel', **{'fuel:octane_87':'yes'})
            shop = dict(base, ref='123_SHOP', shop='convenience', brand='Speedway', name='Speedway')
            def feature(props):
                return {'properties':props,'geometry':{'type':'Point','coordinates':[-104,39]}}
            path = p/'seven_eleven_ca_us.geojson'
            path.write_text(json.dumps({'features':[feature(fuel),feature(shop)]}))
            rows, counts = load(p,RULES)
            self.assertEqual(rows[0]['name'],'Speedway')
            self.assertEqual(rows[0]['brand'],'')
            self.assertEqual(rows[0]['tier'],3)
            self.assertEqual(json.loads(rows[0]['tags_json']),fuel)
            self.assertEqual(counts['shop_identity_enriched'],1)
            shop['addr:street_address'] = '999 Other St'
            path.write_text(json.dumps({'features':[feature(fuel),feature(shop)]}))
            rows, counts = load(p,RULES)
            self.assertEqual(rows[0]['name'],'Unnamed fuel location')

    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            props={'brand':"Love's",'addr:country':'US','ref':'1','hgv':'yes','fuel:octane_87':'yes'}
            f={'type':'Feature','properties':props,'geometry':{'type':'Point','coordinates':[-104,39]}}
            (p/'loves_us.geojson').write_text(json.dumps({'features':[f,f]}))
            build(p,p/'test.sqlite3',RULES)
            with sqlite3.connect(p/'test.sqlite3') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM recommended_stations').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM station_sources').fetchone()[0],2)

if __name__=='__main__': unittest.main()
