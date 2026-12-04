# Data contract and lake layout (T02)

Owner: DE1 + DS1. Any schema change is edited here first, then in `lakehouse_notebooks/setup/00_lake_setup_T02.ipynb`.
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

Scraped bronze tables (loaded by `lakehouse_notebooks/green_area/02_green_area_bronze_silver_T05.ipynb` from the CSVs written by `scrape/Green_Area/Park_Green_Area/scrape_bkk_park.py`; source: Rocket Media Lab "Bangkok parks 2025", CC BY 4.0, from the BMA Environment Office). Same four ingest columns plus `source_url`:

| Table | Rows | Source columns (text) | Guard |
|---|---|---|---|
| `bronze.green_area` | 50 | `district, population, green_area_sqm, green_sqm_per_person, accessible_park_sqm, accessible_park_sqm_per_person` | file hash; content + occurrence number |
| `bronze.park_accessible` | 281 | `district, park_name, coordinates, size_sqm, size_class_radius` | same |
| `bronze.park_15min` | 495 | `district, park_name, coordinates, development_type, area_rai_ngan_wa, area_sqm, owner` | same |

Silver rule: silver is rebuilt from the **newest bronze version of every key** and written only when the result differs (a corrected re-scrape updates silver, nothing new = no snapshot). Row guard (bronze): a row is new unless a row with identical content and the same occurrence number is already in bronze, so repeated rows in the source are kept (bronze keeps what was received). Known source issues for T07: 3 duplicate `(district, park_name, coordinates)` in `park_accessible` (one pair with conflicting sizes 1,050.80 vs 1000); 2 of 495 15-minute-park coordinates do not parse and 6 fall outside the Bangkok box. Green area is **district level only** (risk R5). Attribute the data to Rocket Media Lab and the BMA Environment Office wherever it is shown.

Emission-factor bronze tables `ecosticker_vehicles`, `bus_coach_factors`, `truck_emission_factors`: see `lakehouse_notebooks/co2_emission/03_COemit_bronze_silver_T23.ipynb`.

Traffic bronze tables (loaded by `lakehouse_notebooks/traffic/04_traffic_density_bronze_silver_T10.ipynb`; source: BMA Traffic and Transport Dept monthly intersection counts, scraped by `scrape/Traffic_Density/Dense/scrape_bangkok_vehicle_counts.py`). Same ingest columns plus `source_url`:

| Table | Source file | Source columns (text) |
|---|---|---|
| `bronze.traffic_count` | `Dense/raw_output/t.csv` | `report_month, district, district_code, khwaeng, khwaeng_code, survey_date, intersection_id, intersection, road, time_band, time_label, passenger_cars, vans_pickups, large_buses, small_buses, trucks, three_wheelers, count_vehicles, road_total_reported, intersection_total_reported, latitude, longitude, area_status, near_boundary_within_20m, source_row` |
| `bronze.traffic_coverage` | `Dense/district_coverage.csv` | `report_month, district, district_code, coverage_status, intersection_count, observation_count` |
| `bronze.traffic_coord_fix` | `Dense/clean/coord_fixes.csv` (team-curated) | `report_month, intersection_id, intersection, latitude, longitude, district_code, district, khwaeng_code, khwaeng, outside_boundary_m, coord_source, confidence` |
| `bronze.traffic_intersection_alias` | `Dense/clean/intersection_aliases.csv` (team-curated) | `alias, canonical, reason` |

`Dense/clean/t_clean.csv` and `district_mean.csv` are silver-level reference outputs, not bronze: notebook 04 rebuilds them from bronze and asserts that silver matches them.

CO2 vehicle classes: **car, van, truck, bus, motorbike, pickup** (silver `final_type` is Car, Van, Truck, Bus, Motorcycle, Pickup). `lakehouse_notebooks/co2_emission/05_co2_class_average_T13.ipynb` writes `scrape/CO2_Emission/clean/co2_emission_by_vehicle_class.csv` (one row per class, average g/km) from the raw CSVs and asserts that `silver.vehicle_emissions` has the same classes, record counts and statistics. Only `bus` is per **passenger**-km (`co2_basis`); the other five are per vehicle-km. Van is Eco Sticker body style `รถตู้` or the whole word `van` (not "Avant"); PPV passenger SUVs count as pickup.

Prediction and area bronze tables (same four ingest columns plus `source_url` for the first):

| Table | Source file | Source columns (text) |
|---|---|---|
| `bronze.cctv_vehicle_count` (`lakehouse_notebooks/cctv/07_...`) | `predictions/yolo_vehicle_counts.csv` (YOLOv8n `best.pt` output; **drop-in slot**, column contract in `predictions/README.md`) | `camera_id, ts_text (CSV `timestamp`), motorcycle, car, pickup, van, bus, truck, total, filename` |
| `bronze.district_area` (`lakehouse_notebooks/geo/08_...`) | `scrape/Geo/District_Area/raw_output/district_area.csv` (Thai Wikipedia, DOPA population and density 2565) | `district_name_th, population_2565, density_2565_per_km2, area_km2, source_url` |

| `bronze.dlt_registered_vehicle` (`lakehouse_notebooks/traffic/10_...`) | `scrape/Vehicle_Registration/DLT_Registered/raw_output/dlt_registered_vehicles.csv` (DLT cumulative registrations by vehicle type, month end) | `as_of_date, row_order, type_code, type_label, whole_kingdom, bangkok, regional, source_url` |

Dropped from scope: `candidate_sites` (vacant-land layer). There is not enough data to recommend planting sites or places.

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
| `silver.cctv_vehicle_count` (notebook 07) | `image_id` | `camera_id`, `captured_at`, `district_id` (district of the camera), `n_motorcycle`, `n_car`, `n_pickup`, `n_van`, `n_bus`, `n_truck`, `n_total`, `file_name`. Newest bronze row per `filename`; kept only if the camera and the timestamp equal `silver.image_manifest` and `n_total` is the sum of the six classes. The YOLO model has six classes (not the four of `silver.detections` below) |
| `silver.district_area` (notebook 08) | `district_id` | `district_name_th`, `area_km2` (derived: population 2565 / density 2565, total within 0.1 % of Bangkok's 1,568.7 km2), `population_2565`, `density_2565_per_km2`, `source_url` |
| `silver.dlt_registered_vehicle` (notebook 10) | (`as_of_date`, `row_order`) | `type_code`, `type_label`, `vehicle_class` (car = Sedan <= 7 seats, pickup_van, motorbike = private motorcycle, bus, truck; else null), `whole_kingdom`, `bangkok`, `regional` (registered stock, not vehicles on the road) |
| `silver.detections` (T12) | `image_id` | `camera_id`, `ts`, `ts_source` (`ocr`\|`filename`), `district_id`, `subdistrict_id`, `n_car`, `n_motorcycle`, `n_bus`, `n_truck`, `n_total`, `lighting` (`day`\|`dusk`\|`night`), `is_valid` |

Population (T09) is `silver.green_area.population`: registered residents per district (Dept of Provincial Administration, via Rocket Media Lab). The analysis unit is the **district**, so no khwaeng-level population is needed.

## Gold

Built from silver only, rebuilt when the result differs (no change, no snapshot).

| Table | Key | Columns and rules |
|---|---|---|
| `gold.co2_by_vehicle_class` (notebook 06) | `vehicle_class` (`car`, `van`, `truck`, `bus`, `motorbike`, `pickup`) | `n_records`, `avg_co2_g_km`, `median_co2_g_km`, `min_co2_g_km`, `max_co2_g_km`, `avg_co2_g_km_excl_bev`, `n_bev`, `co2_basis` (`per_vehicle_km`; **bus is `per_passenger_km`**), `co2_metric` (`CO2`, trucks `CO2e`), `unit`, `source`, `note`. From `silver.vehicle_emissions` (`Motorcycle` becomes `motorbike`). Equals `scrape/CO2_Emission/clean/co2_emission_by_vehicle_class.csv` |

| `gold.district_motorcycle_estimate` (notebook 07) | `district_id` | all 50 districts: `n_cameras`, `n_images`, `cars_detected`, `motorcycles_detected`, `moto_per_car_cctv`, `moto_per_car_used` (district ratio if >= 300 cars detected, else Bangkok-wide), `ratio_source`, `passenger_cars` (BMA), `motorcycles_est`, `vehicles_observed`, `vehicles_with_motorcycle_est`, `note`. The BMA counts have no motorcycle class, so this is an estimate |
| `gold.model_parameter` (notebook 09) | `name` | `value`, `unit`, `kind` (`input` assumption or `derived` threshold P33/P60/P67), `source`. Every assumption of the carbon model (km per counted passage, night traffic, bus occupancy, canopy share, 0.829 kg CO2/m2 canopy, 30 % canopy target, tree survival ...) |
| `gold.district_vehicle_emission` (notebook 09) | (`district_id`, `vehicle_class`) | 50 x 6 rows (car, pickup, van, bus, truck, motorbike): `vehicles_counted`, `count_basis` (`bma`, `bma_split_cctv`, `bma_split_bangkok`, `cctv_estimate`), `ef_g_km_vehicle` (bus: per-passenger factor x passengers), `co2_t_year`, `share_of_district`. `vans_pickups` is split by the CCTV pickup share; three-wheelers have no factor and are left out |
| `gold.district_carbon_balance` (notebook 09) | `district_id` | `area_km2`, `population`, `green_area_sqm`, `canopy_m2`, `canopy_pct`, `emission_t_year` (E), `sequestration_t_year` (S), `net_t_year` (N = E - S), `intensity_t_km2_year` (I = N / area), `intensity_band` (high I > P67, moderate P33 < I <= P67, low 0 < I <= P33, balanced I <= 0), `canopy_below_target` (< 30 %), `tier` 1-4 + `tier_name`, `color`, `action_th`, `action_en`, `priority_rank`, `is_top10`, `canopy_gap_to_target_km2`, planting need to the P60 target and to net zero (`delta_s_*_t_year`, `canopy_to_add_*_m2`, `canopy_to_add_p60_rai`, `trees_to_plant_*`). Dashboard source (PO1, PO2, PD2) |

| `gold.vehicle_mix_check` (notebook 10) | (`source`, `vehicle_class`) | motorbike, pickup_van, bus, truck vehicles **per car** for `dlt_registered_bangkok` (registered stock) and `cctv_current` (model detections), and `ratio_vs_dlt` (CCTV per-car / DLT per-car; 1 = same mix). Plausibility check of the prediction model, not ground truth |
| `gold.district_priority` (notebook 09) | `district_id` | all 50 districts, one row each, ordered by `priority_rank`: `is_top10`, tier, population, `green_sqm_per_person`, canopy, emission, net, intensity, `top_emitting_class` and `top_class_share`, planting need and feasibility, action text. The Top 10 report (PD2) is `WHERE is_top10` |
| `gold.district_priority_score` (notebook 13) | `district_id` | 50 rows: `i_score`, `g_score`, `o_score`, `priority_score` (Pd = 0.5 I* + 0.3 G* + 0.2 O*), `level` 1-5 (1 = most urgent), `score_rank`, `action_th`, `offset_ratio_pct`, `net_zero`. **The dashboard takes its level, rank and action text from here**, replacing the Tier of notebook 09 |
| `gold.priority_score_parameter` (notebook 13) | `name` | weights, green target and level cut-offs of the score |
| `gold.dashboard_district` (notebook 11) | `district_id` | 50 rows for the Streamlit dashboard: BMA traffic counts by vehicle type (`count_vehicles_main_road`, `count_vehicles_per_road`, `n_intersections`, `n_roads`), population and green area, `cameras`, and the **placeholder** `index_score`, `tier_th` (ดี / พอใช้ / เฝ้าระวัง / วิกฤต), `district_rank`, `few_points`. Not the carbon tier of `district_carbon_balance` |
| `gold.dashboard_intersection` (notebook 11) | `district_id`, `intersection_key`, `time_band`, `report_month` | one row per intersection and time band (3,144), `report_month` as `YYYY-MM`, with coordinates |
| `gold.dashboard_camera` (notebook 11) | `camera_id` | the 100 cameras with `district_id` (from `silver.cctv_vehicle_count`), location and coordinates |

`district_carbon_balance` also has `canopy_to_add_p60_pct_of_area` (can exceed 100 %), `planting_alone_feasible` (needed canopy fits in the room up to the 30 % target), `max_absorption_at_target_t_year` and `emission_cut_needed_p60_t_year` (the part of the extra absorption that planting cannot deliver).

Not built: subdistrict `green_ratio` and `candidate_sites`. The analysis unit is the district; no planting sites are recommended.

## Rules

- Writes are idempotent: re-running a notebook never duplicates rows and creates no snapshot when nothing changed.
- `append` matches columns **by position**: build Arrow tables in schema order.
- Mock data for the dashboard (R7) uses these exact schemas.
- Counts from images are a relative density index, not tonnes of CO2 (D6).

## Dataset facts found in T03

- 100 cameras, 61,319 images, every image readable, every camera's count matches the csv.
- Capture window 2026-08-25 to 2026-08-31, about 06:00–21:00 each day. There is no true night, so "night" means dusk and dawn.
- 60,174 images are 352×288. The rest are 348×261, 400×266 or 246×205.
