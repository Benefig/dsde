# dashboard

Streamlit app comparing traffic counts and green area for the 50 Bangkok districts. Maps use pydeck.

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Run it from the repo root so `.streamlit/config.toml` is picked up.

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
