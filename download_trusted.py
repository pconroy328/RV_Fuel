#!/usr/bin/env python3

import json
import time
import urllib.request
from pathlib import Path

BASE = "https://data.alltheplaces.xyz/runs/latest"

OUTPUT = Path("data/trusted")

SPIDERS = [
    # Travel centers
    "loves_us",
    "pilot_flying_j",
    "travelcenters_of_america_us",
    "bucees_us",

    # Major gasoline brands
    "shell",
    "chevron_us",
    "phillips_66_conoco_76",
    "exxon_mobil",
    "sinclair_us",
    "valero",
    "bp",
    "marathon_petroleum_us",
    "sunoco_us",

    # Convenience store and gasoline chains
    "maverik",
    "quiktrip_us",
    "circle_k",
    "seven_eleven_ca_us",
    "speedway_us",
    "murphy_usa_us",
    "caseys_general_store_us",
    "sheetz",
    "wawa"
]

def download(spider):

    url = f"{BASE}/output/{spider}.geojson"
    filename = OUTPUT / f"{spider}.geojson"

    print(f"\nDownloading {spider}...")
    if filename.exists() and filename.stat().st_size > 0:

        with filename.open(encoding="utf-8") as source:
            existing = json.load(source)

        features = existing.get("features", [])

        if existing.get("type") == "FeatureCollection" and features:

            print(
                f"Skipping {spider}: "
                f"{len(features):,} existing records"
            )

            return {
                "spider": spider,
                "source_url": url,
                "records": len(features),
                "filename": filename.name,
                "cached": True
            }


    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/geo+json, application/json, */*"
        }
    )

    with urllib.request.urlopen(request, timeout=120) as response:
        source_url = response.geturl()
        data = json.load(response)

    if data.get("type") != "FeatureCollection":
        raise RuntimeError("Unexpected GeoJSON format")

    features = data.get("features", [])

    if not features:
        raise RuntimeError("No features returned")

    temporary = filename.with_suffix(".tmp")

    with temporary.open("w", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False)

    temporary.replace(filename)

    print(f"  Records: {len(features):,}")
    print(f"  Size:    {filename.stat().st_size:,} bytes")
    print(f"  Source:  {source_url}")

    return {
        "spider": spider,
        "source_url": source_url,
        "records": len(features),
        "filename": filename.name
    }


def main():

    start = time.monotonic()
    OUTPUT.mkdir(parents=True, exist_ok=True)

    results = []
    failures = []

    for spider in SPIDERS:
        try:
            results.append(download(spider))
        except Exception as exc:
            failures.append(spider)
            print(f"ERROR: {spider}: {exc}")

    metadata = {
        "downloaded_at": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ",
            time.gmtime()
        ),
        "datasets": results,
        "failures": failures
    }

    with (OUTPUT / "metadata.json").open("w") as output:
        json.dump(metadata, output, indent=4)

    print("\nDOWNLOAD SUMMARY")

    total = 0

    for result in results:
        print(
            f"{result['spider']:35s}"
            f"{result['records']:8,}"
        )
        total += result["records"]

    print(f"{'TOTAL':35s}{total:8,}")

    print(f"\nFailed: {len(failures)}")
    print(f"Elapsed: {time.monotonic() - start:.2f} seconds")

    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

