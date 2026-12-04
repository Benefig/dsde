"""Scrape the area (km2) of the 50 Bangkok districts.

Source : Thai Wikipedia, "รายชื่อเขตของกรุงเทพมหานคร" (CC BY-SA). The page has two tables from the
         Department of Provincial Administration: population per district (2548-2566) and population density
         per km2 (2546-2565). The page has no area column, so the area is derived for one common year:
             area_km2 = population_2565 / density_2565
         (density is published as population / area, so this recovers the area to rounding error).
Output : raw_output/district_area.csv   one row per district (50)
Checks : 50 districts, total area within 1% of the published 1,568.7 km2.

One request, cached in cache/ (git-ignored). robots.txt of wikipedia.org allows it. Run from the repo root:
  python 4_web_scraping/Geo/District_Area/scrape_district_area.py
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
URL = "https://th.wikipedia.org/wiki/รายชื่อเขตของกรุงเทพมหานคร"
UA = "DSDE-course-project/1.0 (Chulalongkorn course project; one request)"
YEAR = "2565"
BKK_AREA_KM2 = 1568.7                       # published total area of Bangkok (BMA)
CACHE = ROOT / "cache" / "wikipedia_th_bkk_districts.html"
OUT = HERE / "raw_output" / "district_area.csv"


def num(s: str) -> float | None:
    s = re.sub(r"[^0-9.]", "", s.replace(",", ""))
    return float(s) if s else None


def table_by_title(soup: BeautifulSoup, key: str):
    for t in soup.find_all("table"):
        first = t.find("tr")
        if first and key in first.get_text(" ", strip=True):
            return t
    raise SystemExit(f"table '{key}' not found: the page layout changed")


def read_year(table, year: str) -> dict[str, float]:
    rows = table.find_all("tr")
    for i, r in enumerate(rows):               # header row that has the year column
        heads = [c.get_text(" ", strip=True) for c in r.find_all(["th", "td"])]
        if any(h.endswith(year) for h in heads):
            col = next(j for j, h in enumerate(heads) if h.endswith(year))
            name_col = heads.index("เขต")
            break
    else:
        raise SystemExit(f"year {year} not found")
    out = {}
    for r in rows[i + 1:]:
        cells = [c.get_text(" ", strip=True) for c in r.find_all(["th", "td"])]
        if len(cells) <= col or not cells[name_col].startswith("เขต"):
            continue
        v = num(cells[col])
        if v:
            out[cells[name_col].removeprefix("เขต").strip()] = v
    return out


def main() -> None:
    if CACHE.exists():
        html = CACHE.read_text(encoding="utf-8")
    else:
        r = requests.get(URL, headers={"User-Agent": UA}, timeout=60)
        r.raise_for_status()
        html = r.text
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(html, encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    pop = read_year(table_by_title(soup, "จำนวนประชากร พ.ศ. 2548"), YEAR)
    den = read_year(table_by_title(soup, "ความหนาแน่นประชากร"), YEAR)
    assert len(pop) == len(den) == 50 and set(pop) == set(den), (len(pop), len(den), set(pop) ^ set(den))
    rows = [(d, int(pop[d]), den[d], round(pop[d] / den[d], 3)) for d in sorted(pop)]
    total = sum(r[3] for r in rows)
    assert abs(total / BKK_AREA_KM2 - 1) < 0.01, f"total area {total:.1f} km2 is not within 1% of {BKK_AREA_KM2}"
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["district_name_th", f"population_{YEAR}", f"density_{YEAR}_per_km2", "area_km2", "source_url"])
        w.writerows([(*r, URL) for r in rows])
    print(f"wrote {OUT} ({len(rows)} districts, total {total:.1f} km2)")


if __name__ == "__main__":
    main()
