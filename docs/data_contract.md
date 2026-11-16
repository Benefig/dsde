# Data contract and lake layout (T02)

Owner: DE1 + DS1. Any schema change is edited here first, then in `lakehouse_notebooks/00_lake_setup_T02.ipynb`.
Pattern reference: `step0_pyducklake_primer.ipynb` and `tutorial.ipynb` (bronze = raw text + ingest metadata, silver = typed and validated).

## Lake

- Engine: `pyducklake` 1.0.19 (DuckLake on DuckDB). Smoke test passed, so the DuckDB fallback (D3) is not needed.
- Catalog: `lake/metadata.ducklake`. Parquet data: `lake/data/`. Catalog name in SQL: `cctv` (`cctv.<schema>.<table>`). Both git-ignored.
- The catalog stores the absolute `data_path`. Reopen with the same path or recreate the lake (`RESET = True`).
- Raw images stay in `data/cctv_images/<camera_id>/` (read-only, git-ignored). The lake stores only a manifest with checksums.
- Settings in every notebook: `data_inlining_row_limit = 0` (always write Parquet) and `SET TimeZone = 'Asia/Bangkok'`.
- Layers: `bronze` (raw, all text), `silver` (typed, validated, one row per key), `gold` (analysis-ready).

## Keys

| Key | Type | Meaning |
|---|---|---|
| `camera_id` | INTEGER | CCTV camera id (`cctv_info.csv`, file-name prefix) |
| `district_id` | VARCHAR | BMA district code, set by T18 (point-in-polygon) |
| `subdistrict_id` | VARCHAR | BMA subdistrict code |
| `captured_at` / `ts` | TIMESTAMPTZ | Bangkok time. From the file name; OCR (T22) is a cross-check |
| `image_id` | VARCHAR | `<camera_id>_<YYYYMMDD>_<HHMMSS>`, unique per image |

## Bronze (raw text + ingest metadata)

Every source column is `STRING` and nullable. Four ingest-metadata columns are added to every bronze table:

| Column | Meaning |
|---|---|
| `source_file` | file name (csv) or camera folder (images) the row came from |
| `source_row_number` | position inside that source, 1 = first |
| `file_sha256` | SHA-256 of the source file (images: of the image bytes) |
| `ingested_at` | TIMESTAMPTZ, load time |

| Table | Source columns (text) | Guard against duplicates |
|---|---|---|
| `bronze.camera_info` | `camera_id, location, location_detail, location_en, location_detail_en, latitude, longitude, ip_address, image_count` | same file hash → skip file; known `camera_id` → skip row |
| `bronze.image_manifest` | `file_name, rel_path, size_bytes, width, height, is_readable` | known `rel_path` → not hashed or inserted again |

Scraped bronze tables (loaded by `lakehouse_notebooks/02_green_area_bronze_silver_T05.ipynb` from the CSVs written by `scrape/Green_Area/Park_Green_Area/scrape_bkk_park.py`; source: Rocket Media Lab "Bangkok parks 2025", CC BY 4.0, from the BMA Environment Office). Same four ingest columns plus `source_url`:

| Table | Rows | Source columns (text) | Guard |
|---|---|---|---|
| `bronze.green_area` | 50 | `district, population, green_area_sqm, green_sqm_per_person, accessible_park_sqm, accessible_park_sqm_per_person` | file hash; content + occurrence number |
| `bronze.park_accessible` | 281 | `district, park_name, coordinates, size_sqm, size_class_radius` | same |
| `bronze.park_15min` | 495 | `district, park_name, coordinates, development_type, area_rai_ngan_wa, area_sqm, owner` | same |

Row guard: a row is new unless a row with identical content and the same occurrence number is already in bronze, so repeated rows in the source are kept (bronze keeps what was received). Known source issues for T07: 3 duplicate `(district, park_name, coordinates)` in `park_accessible` (one pair with conflicting sizes 1,050.80 vs 1000); 2 of 495 15-minute-park coordinates do not parse and 6 fall outside the Bangkok box. Green area is **district level only** (risk R5). Attribute the data to Rocket Media Lab and the BMA Environment Office wherever it is shown.

Still to come: `candidate_sites` (T05, vacant-land layer), `emission_factor` (T08), `vehicle_density` (T10).

## Silver (typed + validated)

| Table | Key | Columns and rules |
|---|---|---|
| `silver.camera_info` | `camera_id` | typed; `latitude` 13.4–14.1, `longitude` 100.2–101.0; `image_count` = count claimed by the csv |
| `silver.image_manifest` | `image_id` (also unique `rel_path`) | `camera_id`, `captured_at`, `service_date`, `hour_bkk`, `rel_path`, `file_name`, `size_bytes`, `width`, `height`, `file_sha256`. Only readable images with a known camera |
| `silver.green_area` | `district_name_th` | from `bronze.green_area`: `population`, `green_area_sqm`, `green_sqm_per_person` (published), `green_sqm_per_person_calc` (own division), `accessible_park_sqm`, `accessible_park_sqm_per_person`, `meets_who_benchmark` (>= 9 m2/person). Rejects rows where the published ratio differs from green/population by more than 0.01. No `district_id` yet (needs the official district code list) |
| `silver.detections` (T12) | `image_id` | `camera_id`, `ts`, `ts_source` (`ocr`\|`filename`), `district_id`, `subdistrict_id`, `n_car`, `n_motorcycle`, `n_bus`, `n_truck`, `n_total`, `lighting` (`day`\|`dusk`\|`night`), `is_valid` |

Later silver tables: `green_area`, `candidate_sites` (T07), `population` (T09).

## Gold (later tasks)

`green_ratio` (district and subdistrict), `candidate_sites`, `vehicle_emission` (camera/district/hour), `district_tier` (+ Top 10).

## Rules

- Writes are idempotent: re-running a notebook never duplicates rows and creates no snapshot when nothing changed.
- `append` matches columns **by position**: build Arrow tables in schema order.
- Mock data for the dashboard (R7) uses these exact schemas.
- Counts from images are a relative density index, not tonnes of CO2 (D6).

## Dataset facts found in T03

- 100 cameras, 61,319 images, every image readable, every camera's count matches the csv.
- Capture window 2026-08-25 to 2026-08-31, about 06:00–21:00 each day. There is no true night, so "night" means dusk and dawn.
- 60,174 images are 352×288. The rest are 348×261, 400×266 or 246×205.
