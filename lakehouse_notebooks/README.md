# lakehouse_notebooks

All pipeline code. **The folder says which data domain a notebook works on; the number in the file name is the run order** (global, lowest first); `Txx` is the Gantt task.

```
lakehouse_notebooks/
├── setup/          the lake itself
│   ├── 00_lake_setup_T02                         creates lake, schemas, contract tables
│   └── 12_run_summary_T14                        read-only: rows per table, this run's snapshots, tiers, Top 10
├── cctv/           CCTV images and what the model sees in them
│   ├── 01_bronze_silver_ingest_T03               cctv_info.csv + ~61k images → camera_info, image_manifest
│   └── 07_cctv_vehicle_counts_motorcycle_estimate_T12   YOLO counts → cctv_vehicle_count → district motorcycle estimate
├── green_area/     parks and green area
│   └── 02_green_area_bronze_silver_T05           green area, accessible parks, 15-minute parks
├── co2_emission/   emission factors
│   ├── 03_COemit_bronze_silver_T23               Eco Sticker + bus/coach + TGO trucks → silver.vehicle_emissions
│   └── 05_co2_class_average_T13                  raw CSVs → one CSV of average CO2 per vehicle class (cross-check of 06)
├── traffic/        BMA intersection counts
│   ├── 04_traffic_density_bronze_silver_T10      counts, coverage, the 50 district codes
│   └── 10_registered_vehicle_mix_check_T10       DLT registered vehicles (Bangkok) vs CCTV vehicle mix → gold.vehicle_mix_check
├── geo/            geography
│   └── 08_district_area_bronze_silver_T05        district area (km2)
└── gold/           analysis-ready tables, built from silver and other gold only
    ├── 06_gold_co2_by_vehicle_class_T13          emission factor per vehicle class
    ├── 09_gold_carbon_balance_tiers_T13          district x vehicle class emission, net carbon, tiers, planting need
    ├── 11_gold_dashboard_tables_T31              gold.dashboard_* and CSV copies in dashboard/data/ (earlier placeholder index; the app no longer reads them)
    └── 13_gold_priority_score                    priority score Pd (net CO2 per km2, green per person, offset) and urgency level 1-5
```

## Dependencies (run the left side first)

| Notebook | Needs |
|---|---|
| `setup/00` | nothing |
| `cctv/01`, `green_area/02`, `co2_emission/03`, `traffic/04`, `geo/08` | `setup/00` (and `traffic/04` for `silver.district`, which `geo/08` joins) |
| `co2_emission/05` | `co2_emission/03` (checks silver against raw) |
| `gold/06` | `co2_emission/03` |
| `cctv/07` | `cctv/01` (image manifest), `traffic/04` (districts, BMA counts), `predictions/yolo_vehicle_counts.csv` |
| `traffic/10` | `traffic/04` (district codes), `cctv/07` (CCTV counts), the DLT CSV from `scrape/Vehicle_Registration/` |
| `gold/11` | `traffic/04`, `green_area/02`, `cctv/01`, `cctv/07` (silver only) |
| `setup/12` | everything (read-only summary; runs last in `run_pipeline.py`) |
| `gold/09` | `gold/06`, `cctv/07`, `traffic/04`, `green_area/02`, `geo/08` |
| `gold/13` | `gold/09`, `green_area/02` |

## Run it all

`python run_pipeline.py` from `dsde/` runs every notebook in number order, with the summary (12) last (see the main README, section 3.0).

## Rules

* A new notebook goes in the folder of its **data domain**; a table built from several domains goes in `gold/`. Take the next free number and put the task id in the name.
* Every notebook finds the repo root by walking up from its own folder, so the folder depth does not matter. Run from `dsde/`:
  `.venv/Scripts/python -m jupyter nbconvert --to notebook --execute --inplace lakehouse_notebooks/<domain>/<file>.ipynb`
* Notebooks are saved **with outputs**, are idempotent and create no snapshot when nothing changed. Details: the main [`README.md`](../README.md) and [`docs/data_contract.md`](../docs/data_contract.md).
