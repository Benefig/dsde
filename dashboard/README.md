# dashboard

Streamlit app comparing traffic counts and green area for the 50 Bangkok districts. Maps use pydeck.

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Run it from the repo root so `.streamlit/config.toml` is picked up.

Check that the app shows the lake data correctly: open `dashboard/check_data.ipynb` (kernel **Python (dsde .venv)**,
same `.env`) and run all cells, or run it from the repo root:

```bash
python -m jupyter nbconvert --to notebook --execute --inplace dashboard/check_data.ipynb
```

It compares the app's loaded data with its own SQL on the lake, checks the gold rules the dashboard relies on
(net = emission - sequestration, tier conditions, ...), compares the CSV snapshots in `dashboard/data/`,
shows when `gold.district_priority` was last rebuilt, and the last cell fails if any check fails.

Data comes from the lakehouse (gold + silver tables) through `dashboard/lake.py`, using the same `.env` as the
notebooks (`LAKE_MODE=cloud` for the shared Supabase/R2 lake, see `docs/cloud_lakehouse_setup.md`).
`LAKE_SNAPSHOT_DIR=<folder>` reads Parquet copies instead; make one with `python dashboard/lake.py <folder>`.

Older CSV inputs (no longer read by the app):
- `scrape/Traffic_Density/Dense/clean/district_mean.csv`, `t_clean.csv`
- `scrape/Green_Area/Park_Green_Area/output/green_area_by_district.csv`
- `dataprep/cctv_by_district.csv`, `cctv_info_with_district.csv`
- `dashboard/assets/bkk_districts.json`: district outlines, merged from the BMA subdistrict boundaries and simplified

The index in the app is a placeholder until the team settles the emission formula. See the "ที่มาข้อมูล" tab.
- `dashboard/deck_map/index.html`: small Streamlit component that renders the pydeck map, so clicking a district updates the app without a page reload
- `dashboard/pick_table/index.html`: the district table component (severity-coloured bars, sortable, click a row to pick a district)

Also in this folder (from the `gold/11_gold_dashboard_tables_T31` notebook, not read by `app.py` yet):
`dashboard/data/gold_dashboard_*.csv` snapshots and `dashboard/data_source.py`
(`DASHBOARD_SOURCE=snapshot|lake`). They hold the earlier placeholder index; the app now uses the
gold Tier from `gold.district_priority` through `dashboard/lake.py`.
