"""Download public Thai ECO Sticker vehicle data and save it as CSV or JSON."""
import argparse
from contextlib import contextmanager
import csv
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

CAR_API = "https://api-car.ecosticker.go.th/api/v2/landing-page/"
MOTO_API = "https://api-motorcycle.ecosticker.go.th/api/v1/"
CAR_STICKER_API = "https://api-car.ecosticker.go.th/api/v1/eco-sticker/public/by-car-id"
PAGE_SIZE = 500
COLUMNS = (
    "vehicle_type", "brand", "model", "body_style", "model_year", "powertrain",
    "co2_g_km", "co2_source", "sticker_url", "api_url", "record_id",
)


@dataclass(frozen=True)
class Source:
    list_url: str
    detail_prefix: str
    sticker_prefix: str
    envelope: str
    list_key: str
    powertrain_key: str
    co2_key: str


SOURCES = {
    "car": Source(
        CAR_API + "cars", CAR_API, "https://car.ecosticker.go.th/landing-page/detail/",
        "data", "car_list", "cartype_name", "emissions_CO2",
    ),
    "motorcycle": Source(
        MOTO_API + "application/motor-list", MOTO_API + "application/motor-detail/",
        "https://motorcycle.ecosticker.go.th/motor-detail/",
        "value", "motor_list", "motor_type_name", "guarantee_tisi_co2",
    ),
}


class PublicAPI:
    def __init__(self, delay=0.25):
        self.delay = delay
        self.last_request = 0.0

    def get(self, url, envelope):
        for attempt in range(4):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            request = Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"})
            wait = 2 ** attempt
            try:
                with urlopen(request, timeout=25) as response:
                    data = json.load(response)[envelope]
                if not isinstance(data, dict):
                    raise ValueError(f"Unexpected API response at {url}")
                return data
            except HTTPError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                    raise
                retry_after = exc.headers.get("Retry-After", "")
                if retry_after.isdecimal():
                    wait = max(wait, int(retry_after))
            except (URLError, TimeoutError):
                if attempt == 3:
                    raise
            print(f"Retrying after {wait} seconds: {url}", file=sys.stderr)
            time.sleep(wait)


def iter_listings(api, source, limit=None):
    seen = set()
    page = 1
    total = None
    while True:
        query = urlencode({"page": page, "row": min(limit, PAGE_SIZE) if limit else PAGE_SIZE})
        payload = api.get(f"{source.list_url}?{query}", source.envelope)
        info = payload["info"]
        if total is None:
            total = info["total_rows"]
        if info["current_page"] != page or info["total_rows"] != total:
            raise ValueError(f"Catalogue changed while reading {source.list_url}; run it again.")
        for item in payload[source.list_key]:
            record_id = item["id"]
            UUID(record_id)
            if record_id in seen:
                raise ValueError(f"Duplicate ID across pages: {record_id}")
            seen.add(record_id)
            yield item
            if limit is not None and len(seen) >= limit:
                return
        if page >= info["total_pages"]:
            if len(seen) != total:
                raise ValueError(f"Received {len(seen)} of {total} entries from {source.list_url}")
            return
        page += 1


def clean_text(value):
    return " ".join(str(value if value is not None else "").split())


def parse_co2(value):
    text = clean_text(value).replace(",", "")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        return None
    return float(text) if "." in text else int(text)


def model_year(value):
    text = clean_text(value)
    if not text.isascii() or not text.isdecimal():
        return None
    year = int(text)
    if year >= 2500:
        year -= 543
    return year if 1900 <= year <= 2200 else None


def lookup_sticker_co2(api, vehicle_type, record_id, detail):
    """Read the car's published sticker when its model-detail CO2 field is blank."""
    if vehicle_type != "car":
        return None, None, None
    url = f"{CAR_STICKER_API}?{urlencode({'car_id': record_id})}"
    try:
        sticker = api.get(url, "data")
    except HTTPError as exc:
        if exc.code == 404:
            return None, None, None
        raise
    if sticker.get("car_id") != record_id:
        raise ValueError(f"Sticker ID mismatch: {record_id}")
    value = parse_co2((sticker.get("standard_main") or {}).get("co2"))
    label = clean_text(detail.get("eco_sticker_id"))
    page = None
    if label:
        query = urlencode({"type": "eco_sticker_id", "id": label})
        page = f"https://car.ecosticker.go.th/landing-page/sticker-search?{query}"
    return value, url, page


def fetch_row(api, vehicle_type, listing):
    source = SOURCES[vehicle_type]
    record_id = listing["id"]
    detail_url = source.detail_prefix + record_id
    detail = api.get(detail_url, source.envelope)
    if detail.get("id") != record_id:
        raise ValueError(f"Detail ID mismatch: {record_id}")
    powertrain = clean_text(detail.get(source.powertrain_key) or listing.get(source.powertrain_key))
    value = parse_co2(detail[source.co2_key])
    basis, api_url = "detail_api", detail_url
    sticker_url = source.sticker_prefix + record_id
    if value is None:
        value, fallback_url, fallback_page = lookup_sticker_co2(api, vehicle_type, record_id, detail)
        if value is not None:
            basis, api_url = "sticker_api", fallback_url
            sticker_url = fallback_page or sticker_url
        elif powertrain.upper() == "BEV":
            basis, value = "bev_tailpipe_zero", 0
        else:
            basis = "missing"
    return {
        "vehicle_type": vehicle_type,
        "brand": clean_text(detail.get("brand") or listing.get("brand")),
        "model": clean_text(detail.get("model") or listing.get("model")),
        "body_style": clean_text(detail.get("car_style")) if vehicle_type == "car" else "",
        "model_year": model_year(detail.get("model_year")),
        "powertrain": powertrain,
        "co2_g_km": value,
        "co2_source": basis,
        "sticker_url": sticker_url,
        "api_url": api_url,
        "record_id": record_id,
    }


def excel_safe(value):
    # CSV text that starts like a formula stays literal when opened in Excel.
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@contextmanager
def atomic_text_output(path, encoding):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = NamedTemporaryFile(
        mode="w", encoding=encoding, newline="", dir=path.parent,
        prefix=path.stem + "_", suffix=".tmp", delete=False,
    )
    temporary = Path(file.name)
    try:
        with file:
            yield file
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def export_csv(rows, path):
    with atomic_text_output(path, encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: excel_safe(row[key]) for key in COLUMNS})


def export_json(rows, path):
    with atomic_text_output(path, encoding="utf-8") as file:
        json.dump(rows, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vehicle", choices=["all", *SOURCES], default="all")
    parser.add_argument("--limit", type=int, help="Maximum records per vehicle type, for a quick test")
    parser.add_argument(
        "--output", type=Path, default=Path("ecosticker_vehicles.csv"),
        help="Output file ending in .csv or .json (default: ecosticker_vehicles.csv)",
    )
    opts = parser.parse_args()
    if opts.limit is not None and opts.limit < 1:
        parser.error("--limit must be a positive integer")
    exporters = {".csv": export_csv, ".json": export_json}
    export = exporters.get(opts.output.suffix.lower())
    if export is None:
        parser.error("--output must end with .csv or .json")

    api = PublicAPI()
    rows = []
    kinds = SOURCES if opts.vehicle == "all" else [opts.vehicle]
    try:
        for kind in kinds:
            print(f"Fetching {kind} records...", file=sys.stderr)
            listings = list(iter_listings(api, SOURCES[kind], opts.limit))
            for index, entry in enumerate(listings, 1):
                rows.append(fetch_row(api, kind, entry))
                if index % 100 == 0 or index == len(listings):
                    print(f"{kind}: {index}/{len(listings)}", file=sys.stderr)
        export(rows, opts.output)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Scrape failed: {exc}", file=sys.stderr)
        return 1
    print(f"Saved {len(rows):,} records to {opts.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
