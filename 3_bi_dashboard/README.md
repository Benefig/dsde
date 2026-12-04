# dashboard

Streamlit app on the lakehouse gold tables: urgency level, CO2 from vehicles and green area for the 50 Bangkok
districts. Maps use pydeck, charts use Altair.

```bash
pip install -r requirements.txt
streamlit run 3_bi_dashboard/app.py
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

`3_bi_dashboard/lake.py` reads the lake with the same `.env` as the notebooks (`LAKE_MODE=cloud` for the shared
Supabase/R2 lake, see `docs/cloud_lakehouse_setup.md`; `LAKE_MODE=local` for `./lake`).

| Table | Built by |
|---|---|
| `gold.district_priority_score`, `gold.priority_score_parameter` | notebook `gold_priority_score` (urgency level 1-5, rank, action text) |
| `gold.district_priority`, `gold.district_carbon_balance`, `gold.district_vehicle_emission`, `gold.model_parameter` | notebook `gold_carbon_balance_tiers` |
| `silver.district_traffic_mean`, `silver.traffic_count` | notebook `traffic_density_bronze_silver` |
| `silver.camera_info`, `silver.cctv_vehicle_count` | notebooks `bronze_silver_ingest` and `cctv_vehicle_counts_motorcycle_estimate` |

`3_bi_dashboard/assets/bkk_districts.json` holds the district outlines (merged from the BMA subdistrict boundaries and
simplified).

**No lake connection?** Either build a local lake (`python run_pipeline.py` with `LAKE_MODE=local`, needs the image
dataset), or point `LAKE_SNAPSHOT_DIR` at Parquet copies made earlier with `python 3_bi_dashboard/lake.py <folder>` on a
machine that can reach the lake.

## Check the numbers

Open `3_bi_dashboard/check_data.ipynb`, choose the repo's `.venv` as the kernel (same `.env`) and run all cells. No named
kernel needs to be registered.

It compares the app's loaded data with its own SQL on the lake, checks the gold rules the dashboard relies on, and
the last cell fails if any check fails.

## Components

- `3_bi_dashboard/deck_map/index.html`: renders the pydeck map, so clicking a district updates the app without a page reload
- `3_bi_dashboard/pick_table/index.html`: the district table (severity-coloured bars, sortable, click a row to pick a district)
