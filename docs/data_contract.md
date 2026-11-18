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

Silver rule: silver is rebuilt from the **newest bronze version of every key** and written only when the result differs (a corrected re-scrape updates silver, nothing new = no snapshot). Row guard (bronze): a row is new unless a row with identical content and the same occurrence number is already in bronze, so repeated rows in the source are kept (bronze keeps what was received). Known source issues for T07: 3 duplicate `(district, park_name, coordinates)` in `park_accessible` (one pair with conflicting sizes 1,050.80 vs 1000); 2 of 495 15-minute-park coordinates do not parse and 6 fall outside the Bangkok box. Green area is **district level only** (risk R5). Attribute the data to Rocket Media Lab and the BMA Environment Office wherever it is shown.

Emission-factor bronze tables `ecosticker_vehicles`, `bus_coach_factors`, `truck_emission_factors`: see `lakehouse_notebooks/03_COemit_bronze_silver_T23.ipynb`.

Traffic bronze tables (loaded by `lakehouse_notebooks/04_traffic_density_bronze_silver_T10.ipynb`; source: BMA Traffic and Transport Dept monthly intersection counts, scraped by `scrape/Traffic_Density/Dense/scrape_bangkok_vehicle_counts.py`). Same ingest columns plus `source_url`:

| Table | Source file | Source columns (text) |
|---|---|---|
| `bronze.traffic_count` | `Dense/raw_output/t.csv` | `report_month, district, district_code, khwaeng, khwaeng_code, survey_date, intersection_id, intersection, road, time_band, time_label, passenger_cars, vans_pickups, large_buses, small_buses, trucks, three_wheelers, count_vehicles, road_total_reported, intersection_total_reported, latitude, longitude, area_status, near_boundary_within_20m, source_row` |
| `bronze.traffic_coverage` | `Dense/district_coverage.csv` | `report_month, district, district_code, coverage_status, intersection_count, observation_count` |
| `bronze.traffic_coord_fix` | `Dense/clean/coord_fixes.csv` (team-curated) | `report_month, intersection_id, intersection, latitude, longitude, district_code, district, khwaeng_code, khwaeng, outside_boundary_m, coord_source, confidence` |
| `bronze.traffic_intersection_alias` | `Dense/clean/intersection_aliases.csv` (team-curated) | `alias, canonical, reason` |

`Dense/clean/t_clean.csv` and `district_mean.csv` are silver-level reference outputs, not bronze: notebook 04 rebuilds them from bronze and asserts that silver matches them.

CO2 vehicle classes: **car, van, truck, bus, motorbike, pickup** (silver `final_type` is Car, Van, Truck, Bus, Motorcycle, Pickup). `lakehouse_notebooks/05_co2_class_average_T13.ipynb` writes `scrape/CO2_Emission/clean/co2_emission_by_vehicle_class.csv` (one row per class, average g/km) from the raw CSVs and asserts that `silver.vehicle_emissions` has the same classes, record counts and statistics. Only `bus` is per **passenger**-km (`co2_basis`); the other five are per vehicle-km. Van is Eco Sticker body style `รถตู้` or the whole word `van` (not "Avant"); PPV passenger SUVs count as pickup.

Still to come: `candidate_sites` (T05, vacant-land layer).

## Silver (typed + validated)

| Table | Key | Columns and rules |
|---|---|---|
| `silver.camera_info` | `camera_id` | typed; `latitude` 13.4–14.1, `longitude` 100.2–101.0; `image_count` = count claimed by the csv |
| `silver.image_manifest` | `image_id` (also unique `rel_path`) | `camera_id`, `captured_at`, `service_date`, `hour_bkk`, `rel_path`, `file_name`, `size_bytes`, `width`, `height`, `file_sha256`. Only readable images with a known camera |
| `silver.green_area` | `district_name_th` | from `bronze.green_area`: `population`, `green_area_sqm`, `green_sqm_per_person` (published), `green_sqm_per_person_calc` (own division), `accessible_park_sqm`, `accessible_park_sqm_per_person`, `meets_who_benchmark` (>= 9 m2/person). Rejects rows where the published ratio differs from green/population by more than 0.01. Join `silver.district` by `district_name_th` for `district_id` |
| `silver.park_accessible` | (`district_name_th`, `park_name`, `coordinates`) | `latitude`, `longitude`, `coord_status` (`ok`\|`unparsed`\|`outside_bangkok`), `size_sqm`, `size_class_radius`, `n_source_rows`, `first_source_row`. Repeated source rows merged (first kept); bad coordinates kept but flagged |
| `silver.park_15min` | (`district_name_th`, `park_name`, `coordinates`) | same coordinate rules; `development_type`, `area_rai_ngan_wa`, `area_sqm`, `owner`, `n_source_rows`, `first_source_row` |
| `silver.district` | `district_id` | `district_name_th`. The 50 official BMA district codes (`1001`–`1050`) from the traffic coverage file; 1:1 code ↔ name |
| `silver.district_traffic_coverage` | (`report_month`, `district_id`) | `coverage_status` (`observed`\|`no_data`), `intersection_count`, `observation_count` (raw survey files, before cleaning) |
| `silver.traffic_count` | (`district_id`, `intersection_key`, `road`, `time_band`) | `district_name_th`, `subdistrict_id`, `khwaeng_name_th`, `report_month`, `survey_date`, `intersection_id`, `intersection_name`, `time_label`, six class counts, `count_vehicles`, `road_total_reported`, `intersection_total_reported`, `latitude`, `longitude`, `area_status`, `coord_fix_confidence`, `source_row`. Cleaning rules from `Dense/clean/clean_t.ipynb`; latest survey per intersection; rebuilt (overwrite) only when the result changes. Equals `t_clean.csv` |
| `silver.district_traffic_mean` | `district_id` | sums of the six classes and `count_vehicles`, `n_intersections`, per-intersection `*_mean`, `n_roads`, `count_vehicles_main_road`, `count_vehicles_per_road`. Equals `district_mean.csv` |
| `silver.vehicle_emissions` | `record_id` | `final_type` (Motorcycle, Car, Van, Pickup, **Bus** = bus and coach merged, Truck), `vehicle_type` (published wording), `brand`, `model`, `body_style`, `powertrain` (ICE/BEV/PHEV; trucks: diesel/diesel_b5/cng), `co2_g_km`, `co2_metric`, `co2_source`, `entity_name`, `drive_mode`, `source_dataset`, lineage columns, **`co2_basis`** (`per_vehicle_km` or `per_passenger_km`: only Bus rows are per passenger, **never multiply a vehicle count by them**), `loading_pct`, `co2_g_km_min`, `co2_g_km_max` (trucks: lowest and highest published scenario). Trucks: one record per configuration and fuel (24; plain and B5 diesel are separate), headline = normal driving at 50 % loading. Bus `record_id` is built from the published row, not the file hash |
| `silver.detections` (T12) | `image_id` | `camera_id`, `ts`, `ts_source` (`ocr`\|`filename`), `district_id`, `subdistrict_id`, `n_car`, `n_motorcycle`, `n_bus`, `n_truck`, `n_total`, `lighting` (`day`\|`dusk`\|`night`), `is_valid` |

Later silver tables: `candidate_sites` (T07). Population (T09) is `silver.green_area.population`: registered residents per district (Dept of Provincial Administration, via Rocket Media Lab). The analysis unit is the **district**, so no khwaeng-level population is needed.

## Gold

Built from silver only, rebuilt when the result differs (no change, no snapshot).

| Table | Key | Columns and rules |
|---|---|---|
| `gold.co2_by_vehicle_class` (notebook 06) | `vehicle_class` (`car`, `van`, `truck`, `bus`, `motorbike`, `pickup`) | `n_records`, `avg_co2_g_km`, `median_co2_g_km`, `min_co2_g_km`, `max_co2_g_km`, `avg_co2_g_km_excl_bev`, `n_bev`, `co2_basis` (`per_vehicle_km`; **bus is `per_passenger_km`**), `co2_metric` (`CO2`, trucks `CO2e`), `unit`, `source`, `note`. From `silver.vehicle_emissions` (`Motorcycle` becomes `motorbike`). Equals `scrape/CO2_Emission/clean/co2_emission_by_vehicle_class.csv` |

Later gold tables: `green_ratio` (district and subdistrict), `candidate_sites`, `vehicle_emission` (camera/district/hour; multiplies counts by `gold.co2_by_vehicle_class`, never uses the bus value for a vehicle count), `district_tier` (+ Top 10).

## Rules

- Writes are idempotent: re-running a notebook never duplicates rows and creates no snapshot when nothing changed.
- `append` matches columns **by position**: build Arrow tables in schema order.
- Mock data for the dashboard (R7) uses these exact schemas.
- Counts from images are a relative density index, not tonnes of CO2 (D6).

## Dataset facts found in T03

- 100 cameras, 61,319 images, every image readable, every camera's count matches the csv.
- Capture window 2026-08-25 to 2026-08-31, about 06:00–21:00 each day. There is no true night, so "night" means dusk and dawn.
- 60,174 images are 352×288. The rest are 348×261, 400×266 or 246×205.
