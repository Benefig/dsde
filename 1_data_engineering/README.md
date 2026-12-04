# 1_data_engineering

Cleansing and preparation, from raw files to bronze, silver and gold. Model and analysis notebooks (`gold_carbon_balance_tiers`, `gold_priority_score`) are in `2_data_science/`. **The folder says which data domain a notebook works on.** The run order is the `NOTEBOOKS` list in `run_pipeline.py`.

```
1_data_engineering/
├── 00_setup/       the lake itself
│   ├── lake_setup                                creates lake, schemas, contract tables
│   └── run_summary                               read-only: rows per table, this run's snapshots, tiers, Top 10
├── 01_cctv/        CCTV images and what the model sees in them
│   ├── bronze_silver_ingest                      cctv_info.csv + ~61k images → camera_info, image_manifest
│   └── cctv_vehicle_counts_motorcycle_estimate   YOLO counts → cctv_vehicle_count → district motorcycle estimate
├── 02_green_area/  parks and green area
│   └── green_area_bronze_silver                  green area, accessible parks, 15-minute parks
├── 03_co2_emission/ emission factors
│   ├── COemit_bronze_silver                      Eco Sticker + bus/coach + TGO trucks → silver.vehicle_emissions
│   ├── co2_class_average                         raw CSVs → one CSV of average CO2 per vehicle class (cross-check of gold_co2_by_vehicle_class)
│   └── gold_co2_by_vehicle_class                 gold: emission factor per vehicle class
├── 04_traffic/     BMA intersection counts
│   ├── traffic_density_bronze_silver             counts, coverage, the 50 district codes
│   └── registered_vehicle_mix_check              DLT registered vehicles (Bangkok) vs CCTV vehicle mix → gold.vehicle_mix_check
├── 05_geo/         geography
│   └── district_area_bronze_silver               district area (km2)
└── 06_dataprep/    camera → district script (runs outside the lake)
```

## Dependencies (run the left side first)

| Notebook | Needs |
|---|---|
| `00_setup/lake_setup` | nothing |
| `01_cctv/bronze_silver_ingest`, `02_green_area/green_area_bronze_silver`, `03_co2_emission/COemit_bronze_silver`, `04_traffic/traffic_density_bronze_silver`, `05_geo/district_area_bronze_silver` | `00_setup/lake_setup` (and `04_traffic/traffic_density_bronze_silver` for `silver.district`, which `05_geo/district_area_bronze_silver` joins) |
| `03_co2_emission/co2_class_average` | `03_co2_emission/COemit_bronze_silver` (checks silver against raw) |
| `03_co2_emission/gold_co2_by_vehicle_class` | `03_co2_emission/COemit_bronze_silver` |
| `01_cctv/cctv_vehicle_counts_motorcycle_estimate` | `01_cctv/bronze_silver_ingest` (image manifest), `04_traffic/traffic_density_bronze_silver` (districts, BMA counts), `2_data_science/01_vehicle_counting/predictions/yolo_vehicle_counts.csv` |
| `04_traffic/registered_vehicle_mix_check` | `04_traffic/traffic_density_bronze_silver` (district codes), `01_cctv/cctv_vehicle_counts_motorcycle_estimate` (CCTV counts), the DLT CSV from `4_web_scraping/Vehicle_Registration/` |
| `00_setup/run_summary` | everything (read-only summary; runs last in `run_pipeline.py`) |
| `2_data_science/02_carbon_balance/gold_carbon_balance_tiers` | `03_co2_emission/gold_co2_by_vehicle_class`, `01_cctv/cctv_vehicle_counts_motorcycle_estimate`, `04_traffic/traffic_density_bronze_silver`, `02_green_area/green_area_bronze_silver`, `05_geo/district_area_bronze_silver` |
| `2_data_science/02_carbon_balance/gold_priority_score` | `2_data_science/02_carbon_balance/gold_carbon_balance_tiers`, `02_green_area/green_area_bronze_silver` |

## Run it all

`python run_pipeline.py` from `dsde/` runs every notebook of `1_data_engineering/` and `2_data_science/` in the order of its `NOTEBOOKS` list, with `run_summary` last (see the main README, section 3.0).

## Rules

* A new notebook goes in the folder of its **data domain**; a table built from several domains for analysis goes in `2_data_science/`. Name it after what it builds and add it to `NOTEBOOKS` in `run_pipeline.py`.
* Every notebook finds the repo root by walking up from its own folder, so the folder depth does not matter. Run from `dsde/`:
  `.venv/Scripts/python -m nbconvert --to notebook --execute --inplace 1_data_engineering/<domain>/<file>.ipynb`
* Notebooks are saved **with outputs**, are idempotent and create no snapshot when nothing changed. Details: the main [`README.md`](../README.md) and [`docs/data_contract.md`](../docs/data_contract.md).
