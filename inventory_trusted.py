#!/usr/bin/env python3

import json
from pathlib import Path
from collections import Counter

DATA = Path("data/trusted")

total = 0
total_us = 0
total_fuel = 0
all_brands = Counter()

print(f"{'Dataset':35s} {'Total':>8s} {'US':>8s} "
      f"{'US Fuel':>8s} {'Unknown':>8s}")
print("-" * 75)

for filename in sorted(DATA.glob("*.geojson")):

    with filename.open(encoding="utf-8") as source:
        features = json.load(source)["features"]

    countries = Counter()
    brands = Counter()

    us_count = 0
    fuel_count = 0
    unknown_count = 0

    for feature in features:

        props = feature.get("properties") or {}

        country = str(
            props.get("addr:country") or ""
        ).strip().upper()

        countries[country or "UNKNOWN"] += 1

        if not country:
            unknown_count += 1

        if country not in ("US", "USA", "UNITED STATES"):
            continue

        us_count += 1

        if props.get("amenity") == "fuel":
            fuel_count += 1

        brand = (
            props.get("brand")
            or props.get("name")
            or "UNKNOWN"
        )

        brands[brand] += 1
        all_brands[brand] += 1

    print(
        f"{filename.stem:35s}"
        f"{len(features):8,}"
        f"{us_count:8,}"
        f"{fuel_count:8,}"
        f"{unknown_count:8,}"
    )

    total += len(features)
    total_us += us_count
    total_fuel += fuel_count

    for brand, count in brands.most_common(15):
        print(f"    {brand:40s} {count:8,}")

print("-" * 75)

print(
    f"{'TOTAL':35s}"
    f"{total:8,}"
    f"{total_us:8,}"
    f"{total_fuel:8,}"
)

print("\nTOP 50 US BRANDS")

for brand, count in all_brands.most_common(50):
    print(f"  {brand:40s} {count:8,}")
