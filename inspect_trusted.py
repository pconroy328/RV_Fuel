#!/usr/bin/env python3

import json
from collections import Counter
from pathlib import Path

DATA = Path("data/trusted")

KEYWORDS = (
    "fuel",
    "rv",
    "hgv",
    "truck",
    "parking",
    "access",
    "opening",
    "amenity",
    "motorhome",
    "caravan",
    "brand",
    "country",
    "seasonal",
    "capacity",
    "disused",
    "closed",
    "highway",
    "service",
    "shop",
    "operator",
    "dump",
    "sanitary",
    "drive",
    "lanes",
    "motorcar",
    "restriction"
)

def inspect(filename):

    with filename.open(encoding="utf-8") as source:
        data = json.load(source)

    # Extract all features
    features = data["features"]

    # Retain only US locations
    features = [
        feature for feature in features
        if (feature.get("properties") or {}).get(
            "addr:country", ""
        ).upper() == "US"
    ]

    if not features:
        return

    keys = Counter()
    values = {}

    print("\n" + "=" * 75)
    print(filename.name)
    print("=" * 75)

    print(f"\nTotal features: {len(features):,}")

    for feature in features:

        props = feature.get("properties") or {}

        for key, value in props.items():

            if value is None or value == "":
                continue

            keys[key] += 1

            if any(k in key.lower() for k in KEYWORDS):

                values.setdefault(key, Counter())
                values[key][str(value)] += 1

    print("\nPROPERTY COVERAGE")

    for key, count in keys.most_common():

        percent = 100 * count / len(features)

        print(
            f"  {key:40s}"
            f"{count:7,}"
            f"{percent:7.1f}%"
        )

    print("\nRELEVANT PROPERTY VALUES")

    for key in sorted(values):

        print(f"\n  {key}")

        for value, count in values[key].most_common(15):
            print(f"    {value:45s} {count:7,}")

    print("\nSAMPLE FEATURE")

    if features:
        print(json.dumps(features[0], indent=4))


def main():

    for filename in sorted(DATA.glob("*.geojson")):
        inspect(filename)


if __name__ == "__main__":
    main()
