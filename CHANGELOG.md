# Changelog

## [Unreleased]

- Query engine v05: distance-first ranking within reserve groups; gasoline confidence retained as diagnostic data.
- Configurable conservative arrival-risk labels; critical reachable stations remain eligible.
- Nearby alternatives exclude displayed ahead stations.
- Display city, state and retailer reference; report trusted-record source dates.
- Added regression tests for risk, reachability, dates and duplicate removal.

## [0.1.0] — 2026-12-08

Initial standalone development release.

### Added

- All The Places retailer data downloader and inspection utilities.
- Configurable trusted-station database builder (v02), including geographic deduplication, gasoline evidence, RV accessibility classification and SQLite RTree indexing.
- Offline query engine (v04) with local, ahead and fuel-range searches, conservative arrival estimates, reserve-aware ranking, nearby alternatives and JSON output.
- Unit tests for database construction, classification and geographic/fuel search behavior.
- Project documentation, MIT software license and Git exclusions for local data.

### Validated

- Development database: 1,656 trusted station candidates across seven brands.
- All eight query-engine unit tests passed.
- Four real-database command-line scenarios tested on Ubuntu, including low and critical fuel levels.

### Known limitations

- Distances are estimates rather than routed distances; station availability and RV access are not independently verified.
- Source dates are manually configured and the database-wide date may be unknown.
- Ahead and nearby results can overlap; confidence-first ranking can favor distant stations.
- Live MQTT telemetry, dashboard and Raspberry Pi road testing are not included.
