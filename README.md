# RV Fuel Monitor

An offline fuel-stop advisory tool for gasoline-powered recreational vehicles. RV Fuel Monitor estimates remaining driving range and identifies trusted fuel stations near the vehicle or ahead of its current heading, without requiring a planned route or destination.

**Status:** development after v0.1.0 — standalone command-line tools. Live telemetry and a dashboard are planned, not implemented in this release.

## Features

- Nationwide US retailer database built from All The Places location records.
- SQLite RTree spatial searches, with no network connection required during queries.
- Local radius, forward heading and fuel-range search modes.
- Configurable tank capacity, reserve, fuel economy margin and road-distance multiplier.
- Estimated arrival fuel, station confidence attributes and nearby alternatives.
- Human-readable and JSON output.

## Requirements

Linux (development on Ubuntu; Raspberry Pi deployment planned), Python 3.9 or newer recommended, and Python's SQLite module with RTree support. The `sqlite3` command-line utility is useful for inspecting the database but is not required by the Python query engine. Internet access is needed to download or refresh source data. No third-party Python packages are required for the current builder and query engine.

## Getting started

From the repository directory:

```sh
python3 download_trusted.py
python3 build_trusted_db.py
python3 -m unittest -v test_trusted_db test_query_stations
```

The downloader saves retailer GeoJSON files under `data/trusted/`. Existing downloads may be reused; check their freshness before rebuilding. The builder uses `trusted_rules.json` to classify and consolidate records and creates `rvfuel-trusted.sqlite3`. Review download failures and the build report before using the resulting database.

The database and downloaded files are intentionally excluded from Git. `inspect_trusted.py` and `inventory_trusted.py` are optional tools for inspecting source attributes and retailer coverage.

## Usage

All coordinates below are illustrative public geographic coordinates, not recorded vehicle telemetry.

Find trusted stations within 30 air miles:

```sh
python3 query_stations.py --lat 39.0 --lon -104.0 --radius 30
```

Find stations ahead, between 10 and 100 estimated road miles:

```sh
python3 query_stations.py --lat 39.0 --lon -104.0 \
    --heading 90 --min-distance 10 --max-distance 100
```

Estimate fuel range and search ahead with 60% fuel and 7.5 MPG:

```sh
python3 query_stations.py --lat 39.0 --lon -104.0 \
    --heading 90 --fuel 60 --mpg 7.5
```

Append `--json` for machine-readable output or use `--help` for all options. Heading is in degrees clockwise from north, fuel is a percentage, and distances and fuel economy use miles and US gallons.

### Default configuration

| Parameter | Default |
|---|---:|
| Tank capacity (`--tank`) | 55 US gallons |
| Reserve (`--reserve`) | 25% |
| Heading tolerance (`--angle`) | 30 degrees either side |
| MPG reduction (`--margin`) | 0.15 |
| Road-distance multiplier (`--road-factor`) | 1.15 |
| Nearby fallback (`--fallback-radius`) | 30 estimated road miles |

Estimated range to empty is remaining gallons multiplied by MPG. Range to reserve uses only fuel above the configured reserve. Conservative estimates reduce MPG by the configured margin. Estimated road distance is great-circle distance multiplied by the road-distance factor; it is not a routed distance.

## Station selection

The builder assigns tiers using retailer identity, gasoline evidence, RV-related attributes and exclusion rules. Tier 1 is reserved for stronger RV fueling evidence; Tier 2 contains trusted candidates. The query engine searches tiers 1 and 2 only. Lower-tier records are retained for future evaluation, not silently substituted into recommendations.

`confirmed` gasoline means the source record explicitly reports a positive gasoline-related attribute. `inferred` means gasoline is inferred from approved retailer and facility characteristics. Neither is a live verification. RV amenities and travel-center characteristics are evidence of possible accessibility, not proof that a gasoline pump can accommodate a particular RV.

The development snapshot produced 1,656 trusted candidates: 835 with explicit gasoline evidence and 821 with inferred gasoline availability, across Love's, Pilot, Flying J, Maverik, TA, Petro and Buc-ee's. Counts will vary with source data and rules.

Ahead fuel-mode results prioritize preserving the conservative reserve, ranking those stations farthest first to maximize distance between fuel stops. Reachable stations below reserve follow, nearest first. Nearby alternatives always rank nearest first. Tier and RV evidence break distance ties. Gasoline confidence is diagnostic only. Critically low estimated arrival fuel is still displayed as advisory information. Nearby alternatives exclude stations already displayed in the ahead list. Arrival risk uses conservative arrival fuel: LOW at 25% or above, MODERATE at 15–25%, HIGH at 5–15%, and CRITICAL below 5% but above zero. Lower bounds are inclusive. Unreachable stations are excluded. Configure the three boundaries with `--arrival-thresholds 5 15 25`.

## Data and licensing

Location data is obtained through [All The Places](https://www.alltheplaces.xyz/), which collects retailer location-directory information. See its [API documentation](https://github.com/alltheplaces/alltheplaces/blob/master/API.md) for data access and licensing information. All The Places publishes its data under CC0; review applicable upstream terms before redistributing source records or derived databases. Retailer names and marks belong to their respective owners. This project is not affiliated with the listed retailers.

The MIT license in this repository applies to the project's software, not automatically to third-party data. Raw records may contain source URLs or other fields unsuitable for public distribution. Do not commit downloaded data, generated databases, private configuration or vehicle telemetry.

## Limitations

This is a driver advisory tool, not a navigation or safety assurance system. Database coverage, current operation, fuel availability, opening hours and RV access are not guaranteed. Heading-based searches cannot account for road topology, mountain passes, detours or barriers. Fuel gauge readings and MPG estimates can be inaccurate. Verify stops and maintain adequate fuel margins; do not interact with the interface while driving.

Source dates in the current rules are manually configured for the development snapshot and must be updated when refreshing data. The query reports the date range of trusted station records, not a live verification date. Station-level dates are retained. Nationwide completeness and Raspberry Pi road performance have not yet been validated.

## Roadmap

- Subscribe to GPS and vehicle fuel telemetry over MQTT.
- Integrate fuel economy estimates from Node-RED.
- Publish continuous fuel advisory status over MQTT.
- Develop a browser-based RV dashboard and conduct road testing.

## License

MIT — see [LICENSE](LICENSE).

### Emergency fuel search (v07)
The MQTT service automatically searches all directions across tiers 1–3 when the best normal arrival estimate is below the critical threshold or no normal candidates exist. With no ahead candidates but adequate nearby fuel options, it searches trusted stations in all directions. `--allow-tier4` enables a last-resort search of tier 4 with confirmed or inferred gasoline only. Tier 0 and unknown gasoline are never suggested. Beyond-range diagnostic results are limited to a search radius of max(100, conservative range + 50) estimated road miles; stop safely and arrange assistance rather than attempting to reach them. The dashboard offers a manual tier 3 view during normal operation, intended for parked use. Normal ranking is unchanged. Additional lists increase MQTT payload size temporarily.
