"""Scrape the cumulative number of registered vehicles by type for Bangkok (DLT statistics).

Source : Department of Land Transport, Transport Statistics Sub-Division, "จำนวนรถจดทะเบียน (สะสม) (รายจังหวัด)"
         https://web.dlt.go.th/statistics/  (page m1_collect_new_car.php lists one Excel file per month end;
         load_file_select_new_car.php?t=3&data_file=<id> downloads it). The site has no robots.txt.
Output : raw_output/dlt_registered_vehicles.csv   one row per vehicle-type row of the sheet, three columns:
         whole kingdom, Bangkok, regional (the file has all 77 provinces; only these three are kept)
Cache  : cache/dlt_registered_<as_of>.xlsx (git-ignored), so the file is downloaded once.

Two requests (the listing page and one Excel file). Run from the repo root:
  python 4_web_scraping/Vehicle_Registration/DLT_Registered/scrape_dlt_registered.py            # newest month end
  python 4_web_scraping/Vehicle_Registration/DLT_Registered/scrape_dlt_registered.py --file-id 1299   # a specific file
"""
from __future__ import annotations

import argparse
import csv
import re
from datetime import date
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "https://web.dlt.go.th/statistics/"
UA = "DSDE-course-project/1.0 (Chulalongkorn course project; two requests)"
OUT = HERE / "raw_output" / "dlt_registered_vehicles.csv"
LABEL = "จำนวนรถจดทะเบียน (สะสม) (รายจังหวัด)"
MONTHS = {m: i for i, m in enumerate(
    ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
     "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"], 1)}


def thai_date(s: str) -> date:
    d, m, y = s.split()
    return date(int(y) - 543, MONTHS[m.replace("กรกฏาคม", "กรกฎาคม")], int(d))


def newest_file() -> tuple[str, date]:
    html = requests.get(BASE + "m1_collect_new_car.php", headers={"User-Agent": UA}, timeout=60).text
    i = html.find(LABEL)
    if i < 0:
        raise SystemExit("listing label not found: the page layout changed")
    sel = re.search(r'<select name="year_search1".*?</select>', html[i:], flags=re.S)
    opts = [(v, t.strip()) for v, t in re.findall(r'<option value="(\d+)"[^>]*>([^<]*)', sel.group(0))]
    best = max(((thai_date(t), v) for v, t in opts), key=lambda x: x[0])
    return best[1], best[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file-id")
    a = ap.parse_args()
    if a.file_id:
        fid, as_of = a.file_id, None
    else:
        fid, as_of = newest_file()
    url = f"{BASE}load_file_select_new_car.php?t=3&data_file={fid}"
    cache = ROOT / "cache" / f"dlt_registered_{fid}.xlsx"
    if not cache.exists():
        r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
        r.raise_for_status()
        assert r.content[:2] == b"PK", "not an Excel file"
        cache.parent.mkdir(exist_ok=True)
        cache.write_bytes(r.content)
    raw = pd.read_excel(cache, header=None)
    title = str(raw.iloc[0, 0])
    m = re.search(r"วันที่\s+(\d+\s+\S+\s+\d{4})", title)
    as_of = thai_date(m.group(1)) if m else as_of
    hdr = raw.index[raw[1].astype(str).str.strip().eq("ทั่วประเทศ")]
    assert len(hdr) == 1 and raw.iloc[hdr[0], 2] == "กรุงเทพฯ", "header row not found"
    rows = []
    for k, r in raw.iloc[hdr[0] + 2:].iterrows():
        label, nums = str(r[0]).strip(), pd.to_numeric(r[[1, 2, 3]], errors="coerce")
        if nums.isna().any() or label in ("nan", ""):
            continue
        code = re.match(r"^(รย\.\s*\d+)", label)
        rows.append((as_of.isoformat(), len(rows) + 1, re.sub(r"\s+", "", code.group(1)) if code else "",
                     label, *[int(x) for x in nums], url))
    assert any(r[2] == "รย.12" for r in rows) and any(r[2] == "รย.1" for r in rows), "sedan or motorcycle row missing"
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["as_of_date", "row_order", "type_code", "type_label", "whole_kingdom", "bangkok", "regional", "source_url"])
        w.writerows(rows)
    bk = {r[2]: r[5] for r in rows if r[2]}
    print(f"wrote {OUT} ({len(rows)} rows, as of {as_of}); Bangkok sedans {bk['รย.1']:,}, motorcycles {bk['รย.12']:,}, "
          f"ratio {bk['รย.12'] / bk['รย.1']:.3f}")


if __name__ == "__main__":
    main()
