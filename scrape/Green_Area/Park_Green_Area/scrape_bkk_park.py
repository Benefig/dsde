"""Download the Bangkok green-area data from Rocket Media Lab as CSV files.

Source : https://rocketmedialab.co/bkk-park-2025/   (data page: /database-bkk-park-2025/)
Licence: CC BY 4.0, credit "Rocket Media Lab" and the BMA Environment Office when you use the data.
Needs  : Python 3.9+ standard library only (no pip install).

Usage  : python scrape_bkk_park.py                  # CSVs with the original Thai headers
         python scrape_bkk_park.py --english        # CSVs with English headers
         python scrape_bkk_park.py --out my_folder  # choose the output folder (default: ./output)

Output : raw_output/green_area_by_district.csv   50 rows   population, green area, green m2 per person, accessible-park area
         raw_output/accessible_parks.csv        281 rows   district, park name, coordinates, size, size class / radius
         raw_output/parks_15min.csv             495 rows   district, park name, coordinates, development type, area, owner

The data is a "published to the web" Google Sheet embedded on the data page. This script
finds the sheet on the page, reads its tab list, and downloads each tab as CSV.
It makes about 5 requests, one second apart. robots.txt of the site has no rules.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DATA_PAGE = "https://rocketmedialab.co/database-bkk-park-2025/"
USER_AGENT = "Mozilla/5.0 (DSDE course project; educational use)"
PAUSE = 1.0   # seconds between requests

# Thai header row of each tab -> (output file name, English headers)
TABS = {
    ("เขต", "จำนวนประชากร (คน)", "ขนาดพื้นที่สีเขียว (ตร.ม.)", "อัตราพื้นที่สีเขียวต่อประชากร (ตร.ม./คน)",
     "ขนาดพื้นที่สวนฯที่เข้าถึงได้ (ตร.ม.)", "อัตราพื้นที่สวนฯ ที่เข้าถึงได้ต่อประชากร (ตร.ม./คน)"): (
        "green_area_by_district.csv",
        ["district", "population", "green_area_sqm", "green_sqm_per_person",
         "accessible_park_sqm", "accessible_park_sqm_per_person"]),
    ("เขต", "สวนสาธารณะ", "พิกัด", "ขนาด (ตร.ม.)", "ไซส์/รัศมี"): (
        "accessible_parks.csv",
        ["district", "park_name", "coordinates", "size_sqm", "size_class_radius"]),
    ("เขต", "ชื่อสวน", "พิกัด", "การพัฒนาพื้นที่", "พื้นที่", "ตร.ม. (ตร.ม.)", "เจ้าของพื้นที่"): (
        "parks_15min.csv",
        ["district", "park_name", "coordinates", "development_type", "area_rai_ngan_wa", "area_sqm", "owner"]),
}


def get(url: str, attempts: int = 5) -> str:
    """GET a URL politely. Retries with a growing pause: DNS and Wi-Fi hiccups are common."""
    time.sleep(PAUSE)
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == attempts:
                raise
            wait = 2 ** attempt
            print(f"  retry {attempt}/{attempts - 1} in {wait}s ({type(e).__name__}: {e})")
            time.sleep(wait)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(Path(__file__).parent / "raw_output"), help="output folder")
    ap.add_argument("--english", action="store_true", help="write English column names instead of the Thai headers")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. data page -> published sheet id
    page = get(DATA_PAGE)
    m = re.search(r"docs\.google\.com/spreadsheets/d/e/(2PACX-[\w-]+)/pubhtml", page)
    if not m:
        sys.exit("could not find the published Google Sheet on the data page (layout changed?)")
    sheet_id = m.group(1)

    # 2. sheet -> tab ids
    pub = get(f"https://docs.google.com/spreadsheets/d/e/{sheet_id}/pubhtml")
    gids = re.findall(r'items\.push\(\{name:\s*"[^"]*".*?gid:\s*"(\d+)"', pub, flags=re.S)
    print(f"sheet {sheet_id[:14]}... has {len(gids)} tabs")

    # 3. each tab -> CSV; the Thai header row tells which table it is
    done = set()
    for gid in gids:
        text = get(f"https://docs.google.com/spreadsheets/d/e/{sheet_id}/pub?gid={gid}&single=true&output=csv")
        rows = list(csv.reader(io.StringIO(text)))
        header = tuple(rows[0]) if rows else ()
        if header not in TABS:
            print(f"  gid {gid}: skipped (notes / unknown tab)")
            continue
        name, english = TABS[header]
        if args.english:
            rows[0] = english
        # utf-8-sig = UTF-8 with BOM, so Excel shows the Thai text correctly
        with open(out / name, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(rows)
        done.add(name)
        print(f"  gid {gid}: {name}  ({len(rows) - 1} rows)")

    expected = {v[0] for v in TABS.values()}
    if done != expected:
        sys.exit(f"missing tabs: {sorted(expected - done)} (the sheet layout may have changed)")
    print(f"done -> {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
