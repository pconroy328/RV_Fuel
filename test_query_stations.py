import sqlite3
import unittest
from types import SimpleNamespace
from query_stations import distance_bearing, fuel_status, search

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
    def test_distance(self):
        d,b=distance_bearing(0,0,0,1)
        self.assertAlmostEqual(d,69.09,places=1)
        self.assertAlmostEqual(b,90)
    def test_status(self):
        self.assertEqual(fuel_status(25,[15,25,30,40]),'RESERVE')
        self.assertEqual(fuel_status(None,[15,25,30,40]),'UNKNOWN')
    def test_filter_and_rank(self):
        self.add(1,.5,'inferred'); self.add(2,1); self.add(3,.1,tier=3); self.add(4,.1,'no'); self.add(5,-.2); self.add(6,.2)
        self.assertEqual(self.ids(),[6,2,1])
    def test_reserve_priority(self):
        self.add(1,1.8); self.add(2,.5,'inferred'); self.add(3,3)
        self.assertEqual(self.ids(high=300),[2,1])
    def test_reserve_required_nearest(self):
        self.a.fuel=20
        self.add(1,.5); self.add(2,.2,'inferred')
        self.assertEqual(self.ids(),[2,1])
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

if __name__=='__main__': unittest.main()
