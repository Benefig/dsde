# dashboard

Streamlit app on the lakehouse gold tables: urgency level, CO2 from vehicles and green area for the 50 Bangkok
districts. Maps use pydeck, charts use Altair.

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Run it from the repo root so `.streamlit/config.toml` is picked up.

## Tabs

| Tab | Shows |
|---|---|
| แผนที่ | district map in four views (urgency level, CO2 per person, main-road traffic, green area per person), district panel, 50-district table |
| เปรียบเทียบ | CO2 not absorbed per km2 against tree cover, split at the medians |
| รายเขต | one district: key numbers, intersections and cameras on a map, CO2 by vehicle class, traffic by time band |
| ที่มาข้อมูล | sources, formulas, limits, parameter table, CSV download |

The analysis stops at **district** level. The dashboard does not recommend planting sites or places: the project has
no data on vacant land, land ownership or field surveys. The map points on the district tab are surveyed
intersections and CCTV cameras only.

## Data

`dashboard/lake.py` reads the lake with the same `.env` as the notebooks (`LAKE_MODE=cloud` for the shared
Supabase/R2 lake, see `docs/cloud_lakehouse_setup.md`; `LAKE_MODE=local` for `./lake`).

| Table | Built by |
|---|---|
| `gold.district_priority_score`, `gold.priority_score_parameter` | notebook 13 (urgency level 1-5, rank, action text) |
| `gold.district_priority`, `gold.district_carbon_balance`, `gold.district_vehicle_emission`, `gold.model_parameter` | notebook 09 |
| `silver.district_traffic_mean`, `silver.traffic_count` | notebook 04 |
| `silver.camera_info`, `silver.cctv_vehicle_count` | notebooks 01 and 07 |

`dashboard/assets/bkk_districts.json` holds the district outlines (merged from the BMA subdistrict boundaries and
simplified).

**No lake connection?** Either build a local lake (`python run_pipeline.py` with `LAKE_MODE=local`, needs the image
dataset), or point `LAKE_SNAPSHOT_DIR` at Parquet copies made earlier with `python dashboard/lake.py <folder>` on a
machine that can reach the lake.

## Check the numbers

Open `dashboard/check_data.ipynb` (kernel **Python (dsde .venv)**, same `.env`) and run all cells, or from the repo
root:

```bash
python -m jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.kernel_name=dsde dashboard/check_data.ipynb
```

It compares the app's loaded data with its own SQL on the lake, checks the gold rules the dashboard relies on, and
the last cell fails if any check fails.

## Components

- `dashboard/deck_map/index.html`: renders the pydeck map, so clicking a district updates the app without a page reload
- `dashboard/pick_table/index.html`: the district table (severity-coloured bars, sortable, click a row to pick a district)

## Not used by the app

Notebook `gold/11` still builds `gold.dashboard_*` and the CSV copies `dashboard/data/gold_dashboard_*.csv`, read
through `dashboard/data_source.py`. They hold an earlier placeholder index. `app.py` does not read them; only
`check_data.ipynb` compares the CSV copies with the lake.
