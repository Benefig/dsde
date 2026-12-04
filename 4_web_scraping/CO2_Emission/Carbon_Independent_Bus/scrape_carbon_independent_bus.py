"""Scrape "Emissions from bus travel" (Carbon Independent, page 20) into CSV.

Source : https://www.carbonindependent.org/20.html   (robots.txt: 404 = no restrictions; checked 2026-11-16)
Needs  : standard library only.

    python scrape_carbon_independent_bus.py            # fetch once (cached in cache/), parse, write raw_output/
    python scrape_carbon_independent_bus.py --refresh  # ignore the cache and fetch again

Output : raw_output/bus_coach_factors.csv   mode, g_per_km, g_per_mile, g_per_km_converted, g_per_mile_converted,
                                        source, source_ref, notes
         raw_output/references.csv          ref, text
         "converted" = the page shows the value in italics, i.e. calculated from the other unit by the site.

Caveats for use in this project: figures are UK, per PASSENGER (g CO2 per passenger-km), CO2 from fuel only, and the
sources date from 2006-2007. The CCTV proxy counts vehicles, so these are a cross-check, not a per-vehicle factor.
Credit: Carbon Independent (carbonindependent.org). Check their copyright page before redistributing the CSV.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

URL = "https://www.carbonindependent.org/20.html"
UA = "Mozilla/5.0 (DSDE course project; educational use)"
HERE = Path(__file__).parent


def fetch(refresh: bool) -> str:
    cache = HERE / "cache" / "20.html"
    if cache.exists() and not refresh:
        return cache.read_text(encoding="utf-8", errors="replace")
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", errors="replace")
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(html, encoding="utf-8")
            return html
        except Exception as e:                       # network hiccup: wait and retry
            last = e
            time.sleep(2 * (attempt + 1))
    sys.exit(f"download failed: {last}")


class Tables(HTMLParser):
    """Collect every <table> as rows of cells; a cell is (text, is_italic). Also remember the bold label before it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.label, self._bold, self._last_bold = [], "", False, ""
        self._t = self._row = self._cell = None
        self._ital = 0
        self._cell_ital = False

    def handle_starttag(self, tag, attrs):
        if tag == "b":
            self._bold, self._last_bold = True, ""
        elif tag == "table":
            self._t = {"class": dict(attrs).get("class", ""), "label": self._last_bold, "rows": []}
        elif tag == "tr" and self._t is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._cell_ital = [], False
        elif tag == "i" and self._cell is not None:
            self._cell_ital = True

    def handle_endtag(self, tag):
        if tag == "b":
            self._bold = False
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append((re.sub(r"\s+", " ", "".join(self._cell)).strip(), self._cell_ital))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._t["rows"].append(self._row)
            self._row = None
        elif tag == "table" and self._t is not None:
            self.tables.append(self._t)
            self._t = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        elif self._bold:
            self._last_bold += data


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="ignore the cached page")
    ap.add_argument("--out", default=str(HERE / "raw_output"))
    args = ap.parse_args()

    html = fetch(args.refresh)
    p = Tables()
    p.feed(html)

    rows, problems, notes_ = [], [], []
    for t in p.tables:
        if t["class"] != "data":
            continue
        mode = re.sub(r"(?i)\s*travel", "", t["label"]).strip(": ").lower()        # "bus" | "coach"
        for r in t["rows"][1:]:                                              # skip the header row
            (km, km_i), (mi, mi_i), (src, _), (notes, _) = (r + [("", False)] * 4)[:4]
            ref = re.search(r"\[(\d+)\]", src)
            rows.append({
                "mode": mode, "g_per_km": km, "g_per_mile": mi,
                "g_per_km_converted": int(km_i), "g_per_mile_converted": int(mi_i),
                "source": re.sub(r"\s*\[\d+\]", "", src).strip(), "source_ref": ref.group(1) if ref else "",
                "notes": notes,
            })
    refs = []
    for t in p.tables:
        if t["class"] == "references":
            for r in t["rows"]:
                if len(r) >= 2 and re.fullmatch(r"\[\d+\]", r[0][0]):
                    refs.append({"ref": r[0][0].strip("[]"), "text": r[1][0]})

    # checks: both modes present, numbers parse, km and mile agree within 5% (1 mile = 1.609 km)
    if {r["mode"] for r in rows} != {"bus", "coach"}:
        problems.append(f"modes found: {sorted({r['mode'] for r in rows})}")
    for r in rows:
        if not (r["g_per_km"].isdigit() and r["g_per_mile"].isdigit()):
            problems.append(f"non-numeric row: {r}")
        elif abs(int(r["g_per_km"]) * 1.609 - int(r["g_per_mile"])) > 0.05 * int(r["g_per_mile"]) + 1:
            notes_.append(f"source inconsistency kept as published (km x 1.609 != mile): {r['source']} {r['mode']} "
                          f"{r['g_per_km']} g/km vs {r['g_per_mile']} g/mile")
    cited = {r["source_ref"] for r in rows if r["source_ref"]}
    if cited - {x["ref"] for x in refs}:
        problems.append(f"source refs without reference text: {sorted(cited - {x['ref'] for x in refs})}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("bus_coach_factors.csv", rows), ("references.csv", refs)):
        with open(out / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            w.writerows(data)
    print(f"{len(rows)} factor rows ({sum(r['mode'] == 'bus' for r in rows)} bus, {sum(r['mode'] == 'coach' for r in rows)} coach), "
          f"{len(refs)} references -> {out.resolve()}")
    for x in notes_:
        print("NOTE:", x)
    for x in problems:
        print("WARNING:", x)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
