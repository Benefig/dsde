# Bangkok CCTV · Carbon-Green Balance — data pipeline

Course project for 2110403 DSDE. The pipeline turns the BMA CCTV image dataset (and later, green-area and emission data) into a DuckLake lakehouse (`bronze` → `silver` → `gold`), then into analysis and a dashboard.

All pipeline code is in **Jupyter notebooks**, so you can watch the data and the dataflow step by step. The pattern comes from `step0_pyducklake_primer.ipynb` and `tutorial.ipynb`.

| Notebook | Task | What it does |
|---|---|---|
| `lakehouse_notebooks/setup/00_lake_setup_T02.ipynb` | T02 | Creates the lake, the contract tables, and runs a pyducklake smoke test |
| `lakehouse_notebooks/cctv/01_bronze_silver_ingest_T03.ipynb` | T03 | Loads `cctv_info.csv` and ~61k images into bronze, transforms to silver, runs data-quality checks |
| `lakehouse_notebooks/green_area/02_green_area_bronze_silver_T05.ipynb` | T05 | Loads the three scraped park / green-area CSVs into bronze and transforms all three to silver (district green area, accessible parks, 15-minute parks; needs the CSVs from `scrape/Green_Area/Park_Green_Area/`) |
| `lakehouse_notebooks/co2_emission/03_COemit_bronze_silver_T23.ipynb` | T23 | Loads the three CO2 emission-factor CSVs (Eco Sticker, Carbon Independent bus/coach, TGO trucks) into bronze and combines them in `silver.vehicle_emissions` |
| `lakehouse_notebooks/traffic/04_traffic_density_bronze_silver_T10.ipynb` | T10 | Loads the BMA intersection counts and coverage into bronze; silver: cleaned counts (latest survey per intersection), district means, coverage per month, and the 50 official district codes (`silver.district`) |
| `lakehouse_notebooks/co2_emission/05_co2_class_average_T13.ipynb` | T13 | Turns the three CO2 raw CSVs into one CSV of average CO2 per vehicle class (car, van, truck, bus, motorbike, pickup) and checks that `silver.vehicle_emissions` has the same classes and numbers |
| `lakehouse_notebooks/gold/06_gold_co2_by_vehicle_class_T13.ipynb` | T13 | First gold table: `gold.co2_by_vehicle_class`, the average CO2 per km of car, van, truck, bus, motorbike and pickup, built from `silver.vehicle_emissions` and checked against an independent recomputation and the CSV of notebook 05 |
| `lakehouse_notebooks/cctv/07_cctv_vehicle_counts_motorcycle_estimate_T12.ipynb` | T12 | Loads the YOLO counts of `predictions/yolo_vehicle_counts.csv` (dummy data until the model owner uploads theirs) into bronze, silver per image, and gold `district_motorcycle_estimate` (motorcycles missing from the BMA counts, estimated per district) |
| `lakehouse_notebooks/traffic/10_registered_vehicle_mix_check_T10.ipynb` | T10 | Loads the scraped DLT registered-vehicle table (Bangkok) into bronze and silver and builds `gold.vehicle_mix_check`: motorcycles, vans + pickups, buses and trucks per car, DLT fleet vs the CCTV model (plausibility check of the predictions) |
| `lakehouse_notebooks/geo/08_district_area_bronze_silver_T05.ipynb` | T05 | Loads the scraped district areas (km²) into bronze and `silver.district_area` |
| `lakehouse_notebooks/gold/09_gold_carbon_balance_tiers_T13.ipynb` | T13 | Gold, district is the key: `district_vehicle_emission` (t CO2/yr per vehicle class), `district_carbon_balance` (emission, sequestration, net, intensity, Tier 1-4, Top 10, planting need) and `model_parameter` (assumptions and thresholds) |
| `lakehouse_notebooks/gold/13_gold_priority_score.ipynb` | - | Gold priority score from the shared chat "เกณฑ์ประเมิน Net Carbon": `district_priority_score` (Pd = 0.5 I\* + 0.3 G\* + 0.2 O\*, urgency level 1-5, rank) and `priority_score_parameter` (weights, green target, cut-offs). Reads `gold.district_carbon_balance` and `silver.green_area` |

Notebooks sit in a folder named after their **data domain** (see [`lakehouse_notebooks/README.md`](lakehouse_notebooks/README.md)); the number in the file name is the run order.

Table specs and keys: [`docs/data_contract.md`](docs/data_contract.md).

**Just want the green-area data as CSV?** Run `python scrape/Green_Area/Park_Green_Area/scrape_bkk_park.py` (standard library only, no setup). It writes three CSV files to `scrape/Green_Area/Park_Green_Area/raw_output/`. Add `--english` for English column names. Source: Rocket Media Lab "Bangkok parks 2025", CC BY 4.0.

**Shared cloud lake (optional):** by default each person has a private local lake. To share one lake across the team (Supabase Postgres + Cloudflare R2), follow [`docs/cloud_lakehouse_setup.md`](docs/cloud_lakehouse_setup.md) and set `LAKE_MODE=cloud` in `.env` (template: `.env.example`).

## 1. Requirements

| Item | Needed |
|---|---|
| Python | 3.13 (what the project was built and tested on; other 3.x versions are untested) |
| OS | Windows (tested). macOS / Linux should work but are untested |
| Disk | ~1.5 GB for the dataset, ~20 MB for the lake |
| RAM | 4 GB is enough |
| Dataset | The BMA CCTV folder from the course Drive link (see below) |
| Git | Any recent version |

Python packages are in [`requirements.txt`](requirements.txt). Two are **pinned**: `pyducklake==1.0.19` and `duckdb==1.5.6`, because the lake file format depends on the DuckDB version. Do not upgrade them separately.

## 2. Setup

### 2.1 Get the code

```bash
git clone https://github.com/namo89-bot/dsde.git
cd dsde
```

### 2.2 Create the environment

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m ipykernel install --user --name dsde --display-name "Python (dsde .venv)"
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m ipykernel install --user --name dsde --display-name "Python (dsde .venv)"
```

The last command registers the kernel **`dsde`**. Notebooks are saved with this kernel name, so register it with exactly this name.

### 2.3 Get the dataset

Download the CCTV folder from the Drive link in `2110403_Project_Summary_CCTV.pdf`. It must look like this:

```
data/
├── cctv_info.csv
└── cctv_images/
    ├── 11/   *.jpg
    ├── 18/   *.jpg
    └── ...   (100 camera folders, 61,319 images in total)
```

Put `data/` in **one** of these places (the notebooks check them in this order):

1. `CCTV_DATA_DIR` environment variable, if set (any path).
2. `dsde/data/` (inside the repo).
3. `../data/` (next to the repo folder).

`data/` is git-ignored. **Never commit images or the lake.**

Check it:

```bash
python -c "from pathlib import Path; p=Path('data'); print(len(list(p.glob('cctv_images/*/*.jpg'))), 'images')"   # expect 61319
```

## 3. Run

### 3.0 One command (recommended)

```bash
python run_pipeline.py
```

Runs raw data -> bronze -> silver -> gold end to end and prints a summary (rows per table, snapshots this run created, tiers, Top 10). Re-run it whenever data is new or edited: guards skip what is already loaded, changed data lands as a new batch (silver keeps the newest row per key), and a run with nothing new creates no snapshots.

| Command | Use |
|---|---|
| `python run_pipeline.py` | process whatever is new or changed |
| `python run_pipeline.py --scrape` | refresh the scraped CSVs first (slow, needs internet; a failed scraper falls back to its last CSV) |
| `python run_pipeline.py --from 07` / `--only 07,09` / `--skip 05` | part of the chain, by notebook number |
| `python run_pipeline.py --repredict --weights bestMax.pt` | redo the YOLO counts for all images with other weights |
| `python run_pipeline.py --dry-run` | show the plan, run nothing |

Stages: (1) scrape, only with `--scrape`; (2) predict: images with no row in `predictions/yolo_vehicle_counts.csv` are run through the weights (default `bestMax.pt`, GPU, resumable; `predictions/yolo_vehicle_counts.model.json` records which model made the file, and two models are never mixed in one file); (3) every notebook in `lakehouse_notebooks/` in number order (the summary, 12, last), with a retry when the cloud connection drops; (4) summary. A failed notebook stops the run, because the later ones depend on it. Executed copies and logs go to `logs/pipeline/<time>/` (git-ignored); `--inplace` saves outputs into the notebooks instead. Pipeline logic stays in the notebooks; `run_pipeline.py` only orders them.

New or edited data, by kind:

| What changed | What to do |
|---|---|
| new CCTV images in `data/` | `python run_pipeline.py` (predicts only the new images, then loads them) |
| teammate's predictions CSV | drop it over `predictions/yolo_vehicle_counts.csv`, run the command |
| edited scraped CSV or re-scraped source | run the command (or `--scrape`) |
| changed assumption in `gold.model_parameter` (notebook 09 `PARAMS`) | edit it, run the command; gold is rebuilt only if the result differs |

### 3.1 Interactively (to watch the data move)

```bash
jupyter lab
```

Open the notebooks in `lakehouse_notebooks/`, choose the kernel **Python (dsde .venv)**, and run **in number order: 00 to 11, then 13, then 12** (02–04 and 08 load the scraped CSVs under `scrape/`: 02 green area and parks, 03 CO2 emission factors, 04 BMA traffic counts and the 50 district codes, 08 district areas; 07 loads the model predictions; 06, 09, 11 and 13 are gold; 12 is the summary). Run each cell top to bottom.

- In 01, step 3 hashes ~61k images (about 1 minute) and shows a progress bar.
- `flow()` prints the row count of every table. Run it after any step to see the data move bronze → silver.

### 3.2 From the command line

```bash
python -m jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.kernel_name=dsde lakehouse_notebooks/setup/00_lake_setup_T02.ipynb
python -m jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.kernel_name=dsde --ExecutePreprocessor.timeout=1800 lakehouse_notebooks/cctv/01_bronze_silver_ingest_T03.ipynb
```

### 3.3 Dashboard

```bash
streamlit run dashboard/app.py
```

Reads the lake set in `.env`. It ranks **districts**; it does not recommend planting sites or places (not enough data). See [`dashboard/README.md`](dashboard/README.md).

### 3.4 Expected result

After notebook 01 the `flow()` table shows:

| layer | table | rows |
|---|---|---|
| bronze | camera_info | 100 |
| bronze | image_manifest | 61,319 |
| silver | camera_info | 100 |
| silver | image_manifest | 61,319 |
| silver | detections | 0 (filled later in T12) |

Also expected in notebook 01: every camera's image count matches the CSV (0 mismatches), and the replay step (5) creates no new snapshot.

## 4. How the lake works (short)

- Everything is in `lake/` (git-ignored): `metadata.ducklake` (catalog) and `data/` (Parquet files). Catalog name in SQL: `cctv`, for example `cctv.silver.image_manifest`.
- **Bronze** = raw values as text + `source_file`, `source_row_number`, `file_sha256`, `ingested_at`. **Silver** = typed and validated. **Gold** = analysis-ready.
- Re-running is safe. Guards skip files and keys already loaded, and a re-run creates no new snapshot.
- Start over: set `RESET = True` in the setup cell of notebook 00, run it, then set it back to `False`. Or delete the `lake/` folder.

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| `AssertionError: dataset not found` | `data/cctv_info.csv` is missing. See 2.3, or set `CCTV_DATA_DIR`. |
| `No such kernel: dsde` / wrong kernel | Run the `ipykernel install` command in 2.2 again. |
| `DATA_PATH parameter ... does not match existing data path in the catalog` | You moved or copied `lake/`. The catalog stores an absolute path. Delete `lake/` and re-run 00 then 01. |
| A stray file such as `CUCU_2...ducklake` appears in the repo | A relative or backslash path was passed to `Catalog(...)`. Use an absolute path, and delete the stray file. |
| `ModuleNotFoundError: pytz` | `pip install pytz` (it is in `requirements.txt`). |
| `pip install` hangs on a big wheel | Slow network. Retry, or use `pip install --default-timeout 100 -r requirements.txt`. |
| Notebook 01 fails with a missing table error | Run notebook 00 first: it creates the tables 01 loads into. |
| `append` puts values in the wrong columns | `append` matches columns **by position**. Build Arrow tables in schema order. |
| Windows long-path or Thai file-name errors | Run from a short path, for example `C:\dsde`, and keep the console in UTF-8 (`$env:PYTHONIOENCODING="utf-8"`). |

## 6. Team conventions

- New pipeline steps go in a **new numbered notebook** (next free number, task id in the name, e.g. `10_...ipynb`) inside the folder of its data domain (`cctv/`, `green_area/`, `co2_emission/`, `traffic/`, `geo/`, `gold/`; `setup/` for the lake itself). No standalone `.py` pipeline scripts.
- Exception: data prep that runs outside the lake (for example, adding districts to the camera list) can be a script in `dataprep/`, with a short README there. See [`dataprep/README.md`](dataprep/README.md).
- Follow the pattern: setup cell, numbered steps, `flow()` after each stage, idempotent re-runs, a summary cell.
- Save notebooks **with outputs** (execute before you commit). Keep tqdm progress bars out of long outputs where you can.
- Schema changes: edit `docs/data_contract.md` first, then notebook 00.
- Tick the task in the Gantt sheet (column "เสร็จ") when it is done.
- Commit with your own GitHub account. Do not commit `data/`, `lake/`, `.venv/` or image files (the `.gitignore` blocks them).

## 7. Repo layout

```
dsde/
├── README.md
├── requirements.txt
├── run_pipeline.py    (ONE COMMAND: predict new images, run every notebook raw -> bronze -> silver -> gold, print summary)
├── docs/data_contract.md
├── dashboard/         (Streamlit app: app.py, lake.py, check_data.ipynb)
├── lakehouse_notebooks/
│   ├── README.md                    (what is in each folder, run order, dependencies)
│   ├── setup/         00_lake_setup_T02, 12_run_summary_T14
│   ├── cctv/          01_bronze_silver_ingest_T03, 07_cctv_vehicle_counts_motorcycle_estimate_T12
│   ├── green_area/    02_green_area_bronze_silver_T05
│   ├── co2_emission/  03_COemit_bronze_silver_T23, 05_co2_class_average_T13
│   ├── traffic/       04_traffic_density_bronze_silver_T10, 10_registered_vehicle_mix_check_T10
│   ├── geo/           08_district_area_bronze_silver_T05
│   └── gold/          06_gold_co2_by_vehicle_class_T13, 09_gold_carbon_balance_tiers_T13, 11_gold_dashboard_tables_T31, 13_gold_priority_score
├── predictions/       (yolo_vehicle_counts.csv: drop-in slot for the model output, README = column contract)
├── scrape/Vehicle_Registration/DLT_Registered/ (scrape_dlt_registered.py + raw_output/dlt_registered_vehicles.csv; DLT registered vehicles by type, source for notebook 10)
├── scrape/Geo/District_Area/               (scrape_district_area.py + raw_output/district_area.csv, source for notebook 08)
├── scrape/Green_Area/Park_Green_Area/        (scrape_bkk_park.py + raw_output/ CSVs, source for notebook 02)
├── scrape/Traffic_Density/Dense/             (BMA intersection counts scraper + raw_output/t.csv, district_coverage.csv; clean/ = the team's silver reference files and fix lists, source for notebook 04)
├── scrape/CO2_Emission/TGO_Truck_EF/ (parse_tgo_truck_ef.py + raw_output/truck_emission_factors.csv; TGO truck emission factors, 188 items; reads a hand-downloaded PDF kept in git-ignored input/)
├── scrape/CO2_Emission/Carbon_Independent_Bus/ (scrape_carbon_independent_bus.py + raw_output/ CSVs; UK per-passenger bus and coach CO2 factors from carbonindependent.org, cached page in git-ignored cache/)
├── dataprep/
│   ├── README.md
│   ├── assign_district.py          (camera → Bangkok district, cleans English location)
│   ├── cctv_info_with_district.csv
│   ├── cctv_by_district.csv
│   └── geo/     (git-ignored, 266 MB district boundary file)
├── data/        (git-ignored, dataset)
└── lake/        (git-ignored, generated DuckLake)
```
