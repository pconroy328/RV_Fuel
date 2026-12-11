# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
import sqlite3
import unittest
from types import SimpleNamespace
from query_stations import distance_bearing, fuel_status, search, arrival_risk, source_dates, unique_fallback, emergency_search

class SearchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''CREATE TABLE stations(id INTEGER PRIMARY KEY, source TEXT, feature_id TEXT, ref TEXT, brand TEXT, name TEXT, city TEXT, state TEXT, address TEXT, latitude REAL, longitude REAL, gasoline TEXT, rv_access TEXT, tier INTEGER, reason TEXT, source_date TEXT, opening_hours TEXT);
        CREATE VIRTUAL TABLE station_rtree USING rtree(id,min_latitude,max_latitude,min_longitude,max_longitude);''')
        self.a = SimpleNamespace(lat=0,lon=0,road_factor=1.15,angle=30,fuel=60,mpg=7.5,tank=55,margin=.15,reserve=25)
    def add(self, id, lon, gas='confirmed', tier=2, lat=0):
        self.db.execute('INSERT INTO stations(id,latitude,longitude,gasoline,tier,name) VALUES (?,?,?,?,?,?)',(id,lat,lon,gas,tier,'Synthetic station'))
        self.db.execute('INSERT INTO station_rtree VALUES (?,?,?,?,?)',(id,lat,lat,lon,lon))
    def ids(self, heading=90, high=210):
        return [r['id'] for r in search(self.db,self.a,0,high,heading,True)[0]]
    def test_emergency_expansion(self):
        self.a.fuel=5
        self.add(1,.18); self.add(2,-.03,tier=3); self.add(3,.01,tier=0)
        ahead,_=search(self.db,self.a,0,17.5,90,True)
        status,rows,beyond=emergency_search(self.db,self.a,17.5,ahead,[])
        self.assertEqual(status,'emergency')
        self.assertEqual([r['id'] for r in rows],[2,1])
    def test_no_range(self):
        self.a.fuel=1
        self.add(1,.2); self.add(2,.1,gas='no',tier=3)
        status,rows,beyond=emergency_search(self.db,self.a,3.5,[],[])
        self.assertEqual(status,'no_range')
        self.assertEqual(rows,[])
        self.assertEqual([r['id'] for r in beyond],[1])
    def test_tier4_opt_in(self):
        self.a.fuel=5
        self.add(1,.03,tier=4); self.add(2,.01,gas='unknown',tier=4)
        self.assertEqual(emergency_search(self.db,self.a,17.5,[],[])[0],'no_range')
        self.a.allow_tier4=True
        self.assertEqual([r['id'] for r in emergency_search(self.db,self.a,17.5,[],[])[1]],[1])
    def test_distance(self):
        d,b=distance_bearing(0,0,0,1)
        self.assertAlmostEqual(d,69.09,places=1)
        self.assertAlmostEqual(b,90)
    def test_status(self):
        self.assertEqual(fuel_status(25,[15,25,30,40]),'RESERVE')
        self.assertEqual(fuel_status(None,[15,25,30,40]),'UNKNOWN')
    def test_filter_and_rank(self):
        self.add(1,.5,'inferred'); self.add(2,1); self.add(3,.1,tier=3); self.add(4,.1,'no'); self.add(5,-.2); self.add(6,.2)
        self.assertEqual(self.ids(),[2,1,6])
    def test_reserve_priority(self):
        self.add(1,1.8); self.add(2,.5,'inferred'); self.add(3,3)
        self.assertEqual(self.ids(high=300),[2,1])
    def test_reserve_required_nearest(self):
        self.a.fuel=20
        self.add(1,.5); self.add(2,.2,'inferred')
        self.assertEqual(self.ids(),[2,1])
    def test_mixed_reserve_order(self):
        self.add(1,.2); self.add(2,1); self.add(3,1.8); self.add(4,2.2)
        self.assertEqual(self.ids(),[2,1,3,4])
    def test_nearby_nearest_even_below_reserve(self):
        self.a.fuel=30
        self.add(1,.35); self.add(2,.1); self.add(3,.3)
        self.assertEqual(self.ids(None,30),[2,3,1])
    def test_fallback_road_radius(self):
        self.add(1,-.35); self.add(2,-.4)
        self.assertEqual(self.ids(None,30),[1])
    def test_local_air_radius(self):
        self.a.fuel=None
        self.add(1,.4)
        self.assertEqual(len(search(self.db,self.a,0,30)[0]),1)
    def test_heading_wrap(self):
        self.add(1,-.01,lat=.2)
        self.assertEqual(self.ids(0),[1])

    def test_arrival_risk(self):
        for value, expected in [(None,None),(0,'UNREACHABLE'),(.1,'CRITICAL'),(5,'HIGH'),(15,'MODERATE'),(25,'LOW')]:
            self.assertEqual(arrival_risk(value),expected)
        self.assertEqual(arrival_risk(6,(10,20,30)),'CRITICAL')
    def test_critical_reachable(self):
        self.a.fuel=5
        self.add(1,.18); self.add(2,.3)
        rows,_=search(self.db,self.a,0,100,90,True)
        self.assertEqual([r['id'] for r in rows],[1])
        self.assertEqual(rows[0]['arrival_risk'],'CRITICAL')
    def test_source_dates(self):
        self.add(1,.1); self.add(2,.2); self.add(3,.3,tier=3)
        self.db.execute("UPDATE stations SET source_date='2026-01-01' WHERE id=1")
        self.db.execute("UPDATE stations SET source_date='2026-02-01' WHERE id=2")
        self.db.execute("UPDATE stations SET source_date='2025-01-01' WHERE id=3")
        self.assertEqual(source_dates(self.db),['2026-01-01','2026-02-01'])
    def test_unique_fallback(self):
        self.assertEqual(unique_fallback([{'id':1}],[{'id':1},{'id':2}]),[{'id':2}])

if __name__=='__main__': unittest.main()
