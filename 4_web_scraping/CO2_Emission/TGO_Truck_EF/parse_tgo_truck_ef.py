"""Extract topic 6 "Truck Transportations" (188 items) from the TGO / Thai Carbon Label emission-factor PDF to CSV.

Source : Thailand Greenhouse Gas Management Organization (TGO), Thai Carbon Label "Emission Factor by industry group"
         https://thaicarbonlabel.tgo.or.th/  (document dated UPDATE 2 Oct 2569 / 2026)
Needs  : pip install pymupdf        (everything else is the standard library)

Why a local PDF and not a download: the site's robots.txt disallows /tools/ (where the file link lives), so this
script does NOT fetch it. Download the PDF once by hand (browser), save it as input/TGO_emission_factors_2569.pdf,
then run:

    python parse_tgo_truck_ef.py                       # reads input/TGO_emission_factors_2569.pdf
    python parse_tgo_truck_ef.py --pdf other.pdf --out my_folder

Output : raw_output/truck_emission_factors.csv   one row per item (188 expected), UTF-8 with BOM for Excel
         Columns: item_no, name_th, description_th, unit, factor_kgco2e_per_unit, source, updated,
                  vehicle_th, drive_mode, loading_pct, max_payload_ton, fuel
         unit = km  -> kg CO2e per vehicle-km;   unit = tkm -> kg CO2e per tonne-km.

The PDF is a table whose cells are vertically centred, so plain text extraction mixes the rows up. This script reads
word positions, finds the row number of every item, and gives each word to the item whose row centre is nearest.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

try:
    import pymupdf
except ImportError:                      # older PyMuPDF
    import fitz as pymupdf

HERE = Path(__file__).parent
TOPIC_START = "การขนส่งโดยรถบรรทุก"      # heading 6: Truck Transportations
TOPIC_END = "กลุ่มสิ่งทอ"                # heading 7: Textile (next group)
EXPECTED_ITEMS = 188
HEADER_BOTTOM = 88.0                     # words above this y are the page header / column titles

# x ranges (PDF points, page width 792) of the table columns, from the column titles
COLUMNS = [("name", 78, 228), ("description", 228, 422), ("unit", 422, 458),
           ("factor", 458, 543), ("source", 543, 682), ("updated", 682, 800)]


def find_heading(doc, text: str, first_page: int = 0):
    for pno in range(first_page, len(doc)):
        hits = doc[pno].search_for(text)
        for r in hits:
            if r.x0 < 120:               # a group heading starts at the left edge
                return pno, r.y0
    raise SystemExit(f"heading not found in the PDF: {text!r} (is this the right file?)")


def cell_text(words) -> str:
    """Join words into reading order; no space when a word overlaps the previous one (Thai marks split by the PDF)."""
    lines: list[list] = []
    for w in sorted(words, key=lambda w: (round(w[1], 0), w[0])):
        if lines and abs(lines[-1][0][1] - w[1]) <= 2.5:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for line in lines:
        line.sort(key=lambda w: w[0])
        s = line[0][4]
        for prev, w in zip(line, line[1:]):
            s += ("" if w[0] - prev[2] < 1.0 else " ") + w[4]
        out.append(s)
    return " ".join(out).strip()


def parse(pdf: Path) -> list[dict]:
    doc = pymupdf.open(pdf)
    p0, y0 = find_heading(doc, TOPIC_START)
    p1, y1 = find_heading(doc, TOPIC_END, p0)
    items = []
    for pno in range(p0, p1 + 1):
        words = [w for w in doc[pno].get_text("words") if w[1] > HEADER_BOTTOM]
        if pno == p0:
            words = [w for w in words if w[1] > y0 + 8]          # below the topic heading
        if pno == p1:
            words = [w for w in words if w[3] < y1 - 2]          # above the next heading
        anchors = [(int(w[4][:-1]), (w[1] + w[3]) / 2) for w in words
                   if re.fullmatch(r"\d{1,3}\.", w[4]) and w[0] < 75]
        cells: dict[int, dict[str, list]] = {n: {c[0]: [] for c in COLUMNS} for n, _ in anchors}
        for w in words:
            if w[0] < 78:
                continue                                          # the row-number column
            col = next((c[0] for c in COLUMNS if c[1] <= w[0] < c[2]), None)
            if col and anchors:
                n = min(anchors, key=lambda a: abs(a[1] - (w[1] + w[3]) / 2))[0]
                cells[n][col].append(w)
        for n, _ in anchors:
            row = {k: cell_text(v) for k, v in cells[n].items()}
            row["item_no"] = n
            row["page"] = pno + 1
            items.append(row)
    return items


def enrich(row: dict) -> dict:
    name, desc = row["name"], row["description"]
    normal, rough = "ปกติ" in name, "สมบุกสมบัน" in name          # names mix "วิ่งปกติ", "วิ่ง แบบปกติ", "วิ่งแบบ สมบุกสมบัน" ...
    mode = "normal+rough" if normal and rough else "rough" if rough else "normal" if normal else ""
    ml = re.search(r"(\d+)\s*%\s*Loading", name)
    pay = re.search(r"บรรทุกสูงสุด\s*([\d.]+)\s*ตัน", desc)
    fuel = next((e for k, e in (("ไบโอดีเซล", "biodiesel"), ("ดีเซล", "diesel"), ("เบนซิน", "gasoline"), ("NGV", "NGV"),
                                ("CNG", "CNG"), ("LPG", "LPG"), ("ไฟฟ้า", "electric")) if k in desc), "")
    factor = row["factor"].replace(",", "")
    return {
        "item_no": row["item_no"], "name_th": name, "description_th": desc, "unit": row["unit"],
        "factor_kgco2e_per_unit": factor, "source": row["source"], "updated": row["updated"],
        "vehicle_th": re.sub(r"\s*วิ่ง.*$", "", name).strip(),
        "drive_mode": mode,                                          # normal | rough (สมบุกสมบัน) | normal+rough
        "loading_pct": ml.group(1) if ml else "",
        "max_payload_ton": pay.group(1) if pay else "", "fuel": fuel,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pdf", default=str(HERE / "input" / "TGO_emission_factors_2569.pdf"))
    ap.add_argument("--out", default=str(HERE / "raw_output"))
    args = ap.parse_args()
    pdf = Path(args.pdf)
    if not pdf.exists():
        sys.exit(f"PDF not found: {pdf}\nDownload it by hand from the TGO Thai Carbon Label site (see the header of this script).")

    rows = [enrich(r) for r in parse(pdf)]
    rows.sort(key=lambda r: r["item_no"])

    # checks: every item numbered once and in sequence, with a unit and exactly one numeric factor
    nums = [r["item_no"] for r in rows]
    problems = []
    if len(rows) != EXPECTED_ITEMS:
        problems.append(f"{len(rows)} items found, expected {EXPECTED_ITEMS}")
    if nums != list(range(nums[0], nums[0] + len(nums))):
        problems.append("item numbers are not a continuous sequence")
    bad = [r["item_no"] for r in rows if not re.fullmatch(r"\d+(\.\d+)?", r["factor_kgco2e_per_unit"]) or r["unit"] not in ("km", "tkm")]
    if bad:
        problems.append(f"items without a clean unit/factor: {bad}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cols = list(rows[0].keys())
    with open(out / "truck_emission_factors.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} items (no. {nums[0]}-{nums[-1]}) -> {(out / 'truck_emission_factors.csv').resolve()}")
    for p in problems:
        print("WARNING:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
