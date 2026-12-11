#!/usr/bin/env python3
# Copyright (c) 2026 Patrick Conroy - DoNotFreezeSoftware.com
"""RV fuel advisory MQTT service; fuel telemetry is simulated in this release."""
import argparse
import json
import logging
import math
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from query_stations import search, source_dates, unique_fallback, fuel_status, emergency_search


def parse_gps(payload):
    p = json.loads(payload)
    if p['mode'] not in ('2D', '3D'):
        raise ValueError('no valid GPS fix')
    lat, lon, speed, track = (float(p[k]) for k in ('latitude', 'longitude', 'speed', 'track'))
    stamp = datetime.fromisoformat(p['dateTime'])
    if stamp.tzinfo is None or not all(map(math.isfinite, (lat, lon, speed, track))):
        raise ValueError('invalid GPS timestamp or numbers')
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and speed >= 0 and 0 <= track <= 360):
        raise ValueError('GPS values out of range')
    return dict(lat=lat, lon=lon, speed=speed, track=track % 360, stamp=stamp.timestamp())


class GPSState:
    def __init__(self):
        self.lock = threading.Lock()
        self.fix = None
        self.heading = None

    def update(self, fix, minimum_speed, max_age):
        with self.lock:
            age = time.time() - fix['stamp']
            if not -5 <= age <= max_age:
                return
            if self.fix and fix['stamp'] < self.fix['stamp']:
                return
            if self.fix and fix['stamp'] - self.fix['stamp'] > max_age:
                self.heading = None
            self.fix = fix
            if fix['speed'] >= minimum_speed:
                self.heading = fix['track']

    def invalidate(self):
        with self.lock:
            self.fix = self.heading = None

    def snapshot(self):
        with self.lock:
            return self.fix, self.heading


def build_payload(db, args, fix, heading, dates, now=None):
    now = time.time() if now is None else now
    age = now - fix['stamp'] if fix else None
    valid = age is not None and -5 <= age <= args.gps_max_age
    gallons = args.tank * args.fuel / 100
    reserve = max(0, args.tank * (args.fuel - args.reserve) / 100)
    safe_mpg = args.mpg * (1 - args.margin)
    fuel = dict(percent=args.fuel, gallons=gallons, tankCapacity=args.tank,
                mpg=args.mpg, mpgSource='simulated', source='simulated',
                conservativeMpg=safe_mpg, reservePercent=args.reserve,
                rangeToEmpty=gallons*args.mpg, rangeToReserve=reserve*args.mpg,
                conservativeRangeToEmpty=gallons*safe_mpg,
                conservativeRangeToReserve=reserve*safe_mpg,
                warning=fuel_status(args.fuel, args.thresholds))
    ahead, nearby = [], []
    emergency_status, emergency, beyond = None, [], []
    other = []
    if valid:
        q = SimpleNamespace(**vars(args))
        q.lat, q.lon = fix['lat'], fix['lon']
        reach = gallons * safe_mpg
        if heading is not None:
            ahead, _ = search(db, q, 0, reach, heading, True)
        nearby, _ = search(db, q, 0, min(args.fallback_radius, reach), None, True)
        nearby = unique_fallback(ahead[:args.limit], nearby)
        emergency_status, emergency, beyond = emergency_search(db,q,reach,ahead,nearby)
        if emergency_status == "normal":
            other,_ = search(db,q,0,reach,None,True,(3,))
    status = ('GPS_UNAVAILABLE' if not fix else 'GPS_STALE') if not valid else 'OK'
    station_status = None
    if valid:
        station_status = ('reserve_preserving_candidate' if any(r['preserves_reserve'] for r in ahead) else
                          'reserve_preserving_nearby' if any(r['preserves_reserve'] for r in nearby) else
                          'reserve_required' if ahead or nearby else 'no_reachable_trusted_candidate')
    return dict(topic=args.output_topic, version='1.0', dateTime=datetime.fromtimestamp(now, timezone.utc).astimezone().isoformat(),
                status=status, simulation=True, gpsSimulated=args.simulate, gpsValid=valid,
                fuelValid=False, simulatedFuelValid=True, gpsAgeSeconds=age,
                heading=heading if valid else None, fuel=fuel,
                stations=dict(aheadCount=len(ahead), nearbyCount=len(nearby), ahead=ahead[:args.limit], nearby=nearby[:args.limit], status=station_status, sourceDates=dates, emergencyStatus=emergency_status, emergencyCount=len(emergency), otherCount=len(other), emergency=emergency[:args.limit], beyondRange=beyond, other=other[:args.limit]),
                warning='SIMULATED FUEL AND MPG. Estimated distances; station access and availability not guaranteed.')


# Keep display inputs intact where rounding could change a displayed value or arrow.
STATION_FIELDS = (
    'id', 'ref', 'brand', 'name', 'city', 'state', 'address',
    'latitude', 'longitude', 'gasoline', 'rv_access', 'tier',
    'opening_hours', 'road_miles', 'bearing', 'conservative_pct',
    'arrival_risk',
)
STATION_LISTS = ('ahead', 'nearby', 'emergency', 'beyondRange', 'other')


def compact_station(station):
    result = {key: station[key] for key in STATION_FIELDS if key in station}
    for key in ('latitude', 'longitude'):
        if result.get(key) is not None:
            result[key] = round(result[key], 6)
    pct = result.get('conservative_pct')
    if pct is not None and pct >= 0.01:
        # Never cross an integer threshold or turn a positive value into zero.
        reduced = math.floor(pct * 100) / 100
        if math.floor(reduced) == math.floor(pct) and reduced > 0:
            result['conservative_pct'] = reduced
    return result


def encode_payload(payload, debug=False):
    if not debug:
        stations = dict(payload['stations'])
        for key in STATION_LISTS:
            if key in stations:
                stations[key] = [compact_station(s) for s in stations[key]]
        payload = dict(payload, stations=stations)
    return json.dumps(payload, separators=(',', ':'), allow_nan=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--broker', default='localhost')
    p.add_argument('--port', type=int, default=1883)
    p.add_argument('--gps-topic', default='GPS')
    p.add_argument('--output-topic', default='RV/FUEL')
    p.add_argument('--db', default='rvfuel-trusted.sqlite3')
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--simulate-fuel', action='store_true')
    modes.add_argument('--simulate', action='store_true')
    p.add_argument('--no-mqtt', action='store_true')
    p.add_argument('--once', action='store_true')
    p.add_argument('--debug-payload', action='store_true', help='Include full station diagnostics in output')
    for name, default in [('fuel',60),('mpg',7.5),('tank',55),('reserve',25),('margin',.15),('road-factor',1.15),('angle',30),('fallback-radius',30),('interval',5),('gps-max-age',30),('minimum-speed',5),('lat',39.0),('lon',-105.0),('heading',0),('speed',60)]:
        p.add_argument('--'+name,type=float,default=default)
    p.add_argument('--allow-tier4',action='store_true',help='Last resort: include tier 4 with gasoline evidence only')
    p.add_argument('--limit',type=int,default=10)
    p.add_argument('--thresholds',type=float,nargs=4,default=[15,25,30,40])
    p.add_argument('--arrival-thresholds',type=float,nargs=3,default=[5,15,25])
    a=p.parse_args()
    if not all(math.isfinite(v) for v in vars(a).values() if isinstance(v,float)) or not (0<=a.fuel<=100 and 0<a.mpg<=100 and 0<a.tank<=1000 and 0<=a.reserve<=100 and 0<=a.margin<1 and a.road_factor>=1 and 0<=a.angle<=180 and a.interval>0 and a.gps_max_age>0 and a.minimum_speed>0 and a.fallback_radius>=0 and a.limit>0 and -90<=a.lat<=90 and -180<=a.lon<=180 and 0<=a.heading<=360 and a.speed>=0 and 0<a.port<=65535):
        p.error('invalid numeric configuration')
    if not (0<a.arrival_thresholds[0]<a.arrival_thresholds[1]<a.arrival_thresholds[2]<=100 and 0<=a.thresholds[0]<a.thresholds[1]<a.thresholds[2]<a.thresholds[3]<=100):
        p.error('invalid thresholds')
    if a.no_mqtt and not a.simulate: p.error('--no-mqtt requires --simulate')
    logging.basicConfig(level=logging.INFO)
    state=GPSState()
    client=None
    db=sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    try:
        dates=source_dates(db)
        if not a.no_mqtt:
            import paho.mqtt.client as mqtt
            client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2) if hasattr(mqtt,'CallbackAPIVersion') else mqtt.Client()
            def connected(c,u,flags,rc,*extra):
                if rc==0 and not a.simulate: c.subscribe(a.gps_topic)
            def message(c,u,msg):
                try: state.update(parse_gps(msg.payload),a.minimum_speed,a.gps_max_age)
                except (ValueError,TypeError,KeyError,OverflowError): state.invalidate(); logging.warning('Invalid GPS message')
            client.on_connect=connected
            client.on_message=message
            client.reconnect_delay_set(1,30)
            client.connect_async(a.broker,a.port,60)
            client.loop_start()
        while True:
            if a.simulate:
                state.update(dict(lat=a.lat,lon=a.lon,speed=a.speed,track=a.heading%360,stamp=time.time()),a.minimum_speed,a.gps_max_age)
            fix,heading=state.snapshot()
            payload=build_payload(db,a,fix,heading,dates)
            encoded=encode_payload(payload,a.debug_payload)
            if client and client.is_connected(): client.publish(a.output_topic,encoded,qos=0,retain=False)
            print(encoded,flush=True)
            if a.once: break
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        if client: client.disconnect(); client.loop_stop()
        db.close()


if __name__=='__main__': main()
