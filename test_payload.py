# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
import json
import math
import unittest
from rvfuel import compact_station, encode_payload, STATION_LISTS, STATION_FIELDS


class PayloadTests(unittest.TestCase):
    def test_all_lists_and_debug(self):
        station = dict.fromkeys(STATION_FIELDS, 'sample')
        station.update(latitude=40.12345678, longitude=-105.12345678,
                       conservative_pct=3.9999, road_miles=4.4999,
                       bearing=22.4999, reason='diagnostic', source='source')
        payload = {'stations': {key: [station] for key in STATION_LISTS}, 'status': 'OK'}
        payload['stations']['otherCount'] = 106
        compact = json.loads(encode_payload(payload))
        self.assertEqual(json.loads(encode_payload(payload, True)), payload)
        self.assertEqual(compact['stations']['otherCount'], 106)
        for key in STATION_LISTS:
            row = compact['stations'][key][0]
            self.assertEqual(set(row), set(STATION_FIELDS))
            self.assertEqual(row['conservative_pct'], 3.99)
            self.assertEqual(row['road_miles'], station['road_miles'])
            self.assertEqual(row['bearing'], station['bearing'])
            self.assertEqual(row['latitude'], 40.123457)
        self.assertEqual(station['conservative_pct'], 3.9999)
        self.assertLess(len(encode_payload(payload)), len(encode_payload(payload, True)))

    def test_arrival_thresholds(self):
        for pct in (0, 0.00001, 0.0099, 0.01, 0.99999, 1, 4.999999, 25, -0.1):
            actual = compact_station({'conservative_pct': pct})['conservative_pct']
            self.assertEqual(math.floor(actual), math.floor(pct))
            self.assertEqual(actual > 0, pct > 0)

    def test_empty_lists(self):
        payload = {'stations': {key: [] for key in STATION_LISTS}}
        self.assertEqual(json.loads(encode_payload(payload)), payload)
