#!/usr/bin/env python3
"""Download BMA monthly intersection vehicle counts and assign them to khwaeng.

Install: python -m pip install openpyxl
Run: python scrape_bangkok_vehicle_counts.py --months 6 --format csv --output traffic.csv --coverage-output coverage.csv
By default, fetch the two latest published XLSX reports. No API key.
"""

import argparse
import csv
import io
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
from zipfile import BadZipFile

from openpyxl import load_workbook

SOURCE = "https://traffic.bangkok.go.th/re_intersection/intersection/intersection.html"
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
REPORT_NAME = re.compile(r"(Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sep|Oct|Nov|Dec)(20\d{2})\.xlsx$", re.I)
REPORT_PATH = re.compile(r"""["']((?:\./)?25\d{2}/([A-Za-z]+\d{4}\.xlsx))["']""", re.I)
THAI_DATE = re.compile(r"\(?(\d{1,2})\s*([ก-๙.\s]+?)\s*(\d{2}|\d{4})\s*\)?$")
COLUMNS = (
    "report_month", "district", "district_code", "khwaeng", "khwaeng_code",
    "survey_date", "intersection_id", "intersection", "road", "time_band", "time_label",
    "passenger_cars", "vans_pickups", "large_buses", "small_buses", "trucks", "three_wheelers",
    "count_vehicles", "road_total_reported", "intersection_total_reported",
    "latitude", "longitude", "area_status", "near_boundary_within_20m", "source_row",
)
COVERAGE_COLUMNS = (
    "report_month", "district", "district_code", "coverage_status",
    "intersection_count", "observation_count",
)

BOUNDARY_LAYER = (
    "https://services1.arcgis.com/jSaRWj2TDlcN1zOC/arcgis/rest/services/"
    "TH_Bangkok_Subdistrict/FeatureServer/0"
)
BOUNDARY_QUERY = BOUNDARY_LAYER + "/query?" + urlencode({
    "where": "1=1",
    "outFields": "AMP_CODE,TAM_CODE,AMP_NAMT,AMP_NAME,TAM_NAMT,TAM_NAME",
    "outSR": "4326",
    "f": "geojson",
})
def read_areas(document):
    if document.get("type") != "FeatureCollection" or document.get("exceededTransferLimit"):
        raise ValueError("ArcGIS did not return a complete GeoJSON FeatureCollection.")
    areas = {}
    for feature in document["features"]:
        properties, geometry = feature["properties"], feature["geometry"]
        district_code = "10" + properties["AMP_CODE"]
        khwaeng_code = district_code + properties["TAM_CODE"]
        area = areas.setdefault(khwaeng_code, {
            "district_code": district_code,
            "district": properties["AMP_NAMT"].strip(),
            "district_en": properties["AMP_NAME"].strip(),
            "khwaeng_code": khwaeng_code,
            "khwaeng": properties["TAM_NAMT"].strip(),
            "khwaeng_en": properties["TAM_NAME"].strip(),
            "polygons": [],
        })
        if geometry["type"] == "Polygon":
            polygons = [geometry["coordinates"]]
        elif geometry["type"] == "MultiPolygon":
            polygons = geometry["coordinates"]
        else:
            raise ValueError("Unexpected ArcGIS geometry type.")
        for polygon in polygons:
            xs, ys = zip(*polygon[0])
            area["polygons"].append((polygon, (min(xs), min(ys), max(xs), max(ys))))
    if len({area["district_code"] for area in areas.values()}) != 50:
        raise ValueError("Expected boundaries for 50 Bangkok districts.")
    return sorted(areas.values(), key=lambda area: area["khwaeng_code"])


def ring_position(x, y, ring):
    """Return 0 outside, 1 inside, 2 on the boundary."""
    inside = False
    x1, y1 = ring[-1]
    for x2, y2 in ring:
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) < 1e-12 and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
            return 2
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
        x1, y1 = x2, y2
    return int(inside)


def contains(area, lon, lat):
    for rings, (west, south, east, north) in area["polygons"]:
        if west <= lon <= east and south <= lat <= north:
            if ring_position(lon, lat, rings[0]) and all(
                ring_position(lon, lat, hole) != 1 for hole in rings[1:]
            ):
                return True
    return False


def normalized(text, prefix=""):
    value = unicodedata.normalize("NFKC", text).strip().lower()
    return re.sub(r"[\s_-]+", "", value.removeprefix(prefix))


def matches(query, code, thai, english, prefix):
    return not query or normalized(query, prefix) in {
        normalized(code), normalized(thai, prefix), normalized(english),
    }


THAI_MONTHS = ("มค", "กพ", "มีค", "เมย", "พค", "มิย", "กค", "สค", "กย", "ตค", "พย", "ธค")


def filename_month(filename):
    match = REPORT_NAME.fullmatch(filename)
    if match:
        return f"{match[2]}-{MONTHS.index(match[1][:3].lower()) + 1:02}"


def download(url):
    try:
        request = Request(url, headers={"User-Agent": "BangkokMonthlyTraffic/1.0"})
        with urlopen(request, timeout=20) as response:
            return response.read()
    except OSError as error:
        raise ValueError(f"Download failed for {url}: {error}") from error


def select_reports(month, months):
    archive = download(SOURCE).decode("utf-8")
    reports = {}
    # The archive can list XLSX paths in the data used to render its paginated cards.
    for href, filename in REPORT_PATH.findall(archive):
        report_month = filename_month(filename)
        if report_month:
            reports[report_month] = urljoin(SOURCE, href)
    if not reports:
        raise ValueError("No monthly XLSX files found on the BMA traffic page.")
    if month and month not in reports:
        raise ValueError(f"No monthly XLSX is listed for {month}.")
    available = sorted(report_month for report_month in reports if not month or report_month <= month)
    if len(available) < months:
        raise ValueError(
            f"Requested {months} reports, but only {len(available)} monthly XLSX reports "
            f"are listed through {available[-1]}."
        )
    return [(report_month, reports[report_month]) for report_month in available[-months:]]


def threshold_neighbors(areas, lon, lat, match_code):
    cos_lat = math.cos(math.radians(lat))
    labels = []
    for area in areas:
        if area["khwaeng_code"] == match_code:
            continue
        near = False
        for rings, (west, south, east, north) in area["polygons"]:
            if not (west - 0.0002 <= lon <= east + 0.0002 and south - 0.0002 <= lat <= north + 0.0002):
                continue
            for ring in rings:
                previous = ring[-1]
                for current in ring:
                    px, py = (lon - previous[0]) * 111195 * cos_lat, (lat - previous[1]) * 111195
                    dx, dy = (current[0] - previous[0]) * 111195 * cos_lat, (current[1] - previous[1]) * 111195
                    length2 = dx * dx + dy * dy
                    t = max(0, min(1, (px * dx + py * dy) / length2)) if length2 else 0
                    if math.hypot(px - t * dx, py - t * dy) <= 20:
                        near = True
                        break
                    previous = current
                if near:
                    break
            if near:
                break
        if near:
            labels.append(area["district"] + " / " + area["khwaeng"])
    return labels


def locate(areas, source_point):
    result = {key: None for key in ("latitude", "longitude", "district", "district_code", "khwaeng", "khwaeng_code")}
    result.update(area_status="no_coordinates", near_boundary_within_20m=None)
    points = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*", source_point or "")
    if not points:
        return result
    lat, lon = map(float, points.groups())
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return result
    result.update(latitude=lat, longitude=lon)
    hits = [area for area in areas if contains(area, lon, lat)]
    if len(hits) != 1:
        result["area_status"] = "ambiguous_boundary" if hits else "outside_boundary"
        if hits:
            result["near_boundary_within_20m"] = " | ".join(a["district"] + " / " + a["khwaeng"] for a in hits)
        return result
    area = hits[0]
    for key in ("district", "district_code", "khwaeng", "khwaeng_code"):
        result[key] = area[key]
    nearby = threshold_neighbors(areas, lon, lat, area["khwaeng_code"])
    result.update(area_status="near_boundary" if nearby else "matched",
                  near_boundary_within_20m=" | ".join(nearby) if nearby else None)
    return result


def split_survey_label(label, report_month):
    label = label.strip() if label else ""
    match = THAI_DATE.search(label)
    if not match:
        return " ".join(label.split()), None
    day, thai_month, year = match.groups()
    mon = re.sub(r"[\s.]+", "", thai_month)
    if mon not in THAI_MONTHS:
        return " ".join(label.split()), None
    year = int(year)
    if year < 100:
        reference = int(report_month[:4]) + 543
        year += reference - reference % 100
        if year > reference + 50:
            year -= 100
    if year > 2400:
        year -= 543
    name = " ".join(label[:match.start()].strip(" (\n").split())
    try:
        return name, date(year, THAI_MONTHS.index(mon) + 1, int(day)).isoformat()
    except ValueError:
        return " ".join(label.split()), None


def count_value(value):
    if isinstance(value, str):
        value = value.strip().replace(",", "")
        return int(value) if re.fullmatch(r"\d+", value) else None
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return math.floor(value + 0.5)  # round half up; the BMA files sometimes hold decimals (e.g. 48047.7)
    return None


def parse_report(raw, month, areas):
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        sheets = [[(i, tuple(row)) for i, row in enumerate(sheet.iter_rows(max_col=14, values_only=True), 1)]
                  for sheet in workbook]
    finally:
        workbook.close()
    rows = next((rows for rows in sheets if any("ลำดับ" in str(row[0]) and "ช่วงเวลา" in str(row[3]) for _, row in rows)), [])
    if not rows:
        raise ValueError("Could not find the BMA intersection worksheet in this XLSX.")
    groups = []
    for row_no, row in rows:
        point_id = count_value(row[0])
        if point_id is not None and row_no > 3:
            groups.append((point_id, []))
        if groups:
            groups[-1][1].append((row_no, row))
    records = []
    for point_id, block in groups:
        labels = [str(row[1]) for _, row in block if row[1] is not None]
        intersection, observed_date = split_survey_label(" ".join(labels), month)
        coords = next((str(row[13]) for _, row in block if row[13] is not None), None)
        area = locate(areas, coords)
        road = None
        for row_no, row in block:
            if isinstance(row[2], str) and row[2].strip():
                road = row[2].strip()
            label, volume = row[3], count_value(row[10])
            if not isinstance(label, str) or volume is None:
                continue
            line = re.sub(r"\s+", " ", label).strip()
            band = ("off_peak" if "นอกเร่งด่วน" in line else "morning" if "เช้า" in line
                    else "evening" if "เย็น" in line else "other")
            types = dict(zip(COLUMNS[11:17], map(count_value, row[4:10])))
            records.append({
                "report_month": month, **area, "survey_date": observed_date,
                "intersection_id": point_id, "intersection": intersection or None,
                "road": road, "time_band": band, "time_label": line, **types,
                "count_vehicles": volume, "road_total_reported": count_value(row[11]),
                "intersection_total_reported": count_value(row[12]), "source_row": row_no,
            })
    if not records:
        raise ValueError("No traffic-count observations were found in the BMA report.")
    return records


def district_coverage(month, districts, rows):
    observation_counts = Counter()
    intersections = defaultdict(set)
    for row in rows:
        code = row["district_code"]
        if code:
            observation_counts[code] += 1
            intersections[code].add(row["intersection_id"])
    return [
        {
            "report_month": month,
            "district": name,
            "district_code": code,
            "coverage_status": "observed" if observation_counts[code] else "no_data",
            "intersection_count": len(intersections[code]),
            "observation_count": observation_counts[code],
        }
        for code, name in sorted(districts.items())
    ]


def get_data(month, input_path, district, khwaeng, months=1):
    if input_path:
        month = month or filename_month(input_path.name)
        if month is None:
            raise ValueError("Use --month YYYY-MM with an XLSX whose filename does not identify its month.")
    with ThreadPoolExecutor(max_workers=2) as pool:
        boundaries = pool.submit(download, BOUNDARY_QUERY)
        selected = [(month, None)] if input_path else select_reports(month, months)
        areas = read_areas(json.loads(boundaries.result()))

    selected_areas = [
        area for area in areas
        if matches(district, area["district_code"], area["district"], "", "เขต")
        and matches(khwaeng, area["khwaeng_code"], area["khwaeng"], "", "แขวง")
    ]
    districts = {area["district_code"]: area["district"] for area in selected_areas}
    khwaeng_codes = {area["khwaeng_code"] for area in selected_areas}
    rows, coverage_rows = [], []
    for report_month, url in selected:
        raw = input_path.read_bytes() if input_path else download(url)
        try:
            records = parse_report(raw, report_month, areas)
        except (BadZipFile, ValueError) as error:
            raise ValueError(f"Could not parse report for {report_month}: {error}") from error
        if district or khwaeng:
            records = [row for row in records if row["khwaeng_code"] in khwaeng_codes]
        records.sort(key=lambda row: (row["khwaeng_code"] or "999999", row["source_row"]))
        rows.extend(records)
        coverage_rows.extend(district_coverage(report_month, districts, records))

    single_month, single_url = selected[0] if len(selected) == 1 else (None, None)
    return {
        "report_month": single_month, "metric": "vehicle_count", "unit": "vehicles", "source_frequency": "monthly",
        "source_page": SOURCE, "source_xlsx": single_url, "boundary_source": BOUNDARY_LAYER,
        "reports": [{"report_month": month, "source_xlsx": url} for month, url in selected],
        "coverage": {
            "district_count": len({row["district_code"] for row in rows if row["district_code"]}),
            "expected_district_count": len(districts),
            # Intersection IDs are numbered independently in each workbook.
            "intersection_count": len({(row["report_month"], row["intersection_id"]) for row in rows}),
            "khwaeng_count": len({row["khwaeng_code"] for row in rows if row["khwaeng_code"]}),
            "unassigned_intersection_count": len({
                (row["report_month"], row["intersection_id"]) for row in rows if not row["khwaeng_code"]
            }),
        },
        "district_coverage": coverage_rows,
        "rows": rows,
    }


def csv_content(rows, columns):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def write_output(content, destination, encoding):
    temp = NamedTemporaryFile(mode="w", encoding=encoding, newline="", dir=destination.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        path.replace(destination)
    finally:
        path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", help="End at this published month (YYYY-MM, Gregorian); defaults to one report")
    parser.add_argument("--months", type=int, metavar="N",
                        help="Number of published XLSX reports to combine, skipping unlisted months (default: 2)")
    parser.add_argument("--input", type=Path, help="Use a local BMA XLSX")
    parser.add_argument("--district", help="Thai name or district code")
    parser.add_argument("--khwaeng", help="Thai name or six-digit code")
    parser.add_argument("--format", choices=("json", "csv"), default="json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--coverage-output", type=Path, help="Write a CSV of district coverage per report month")
    args = parser.parse_args()
    if args.month and not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", args.month):
        parser.error("--month must be YYYY-MM, for example 2026-09")
    if args.months is not None and args.months < 1:
        parser.error("--months must be a positive integer")
    if args.input and args.months not in (None, 1):
        parser.error("--input accepts a single workbook; use --months 1 or omit --months")
    if args.output and args.coverage_output and args.output.resolve() == args.coverage_output.resolve():
        parser.error("--output and --coverage-output must use different files")
    months = args.months or (1 if args.month or args.input else 2)
    try:
        data = get_data(args.month, args.input, args.district, args.khwaeng, months)
        if args.format == "json":
            content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        else:
            content = csv_content(data["rows"], COLUMNS)
        if args.output:
            encoding = "utf-8-sig" if args.format == "csv" else "utf-8"
            write_output(content, args.output, encoding)
        else:
            sys.stdout.write(content)
        if args.coverage_output:
            write_output(csv_content(data["district_coverage"], COVERAGE_COLUMNS),
                         args.coverage_output, "utf-8-sig")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Traffic report failed: {error}\n")


if __name__ == "__main__":
    main()
