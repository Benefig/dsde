# dashboard

Streamlit app comparing traffic counts and green area for the 50 Bangkok districts. Maps use pydeck.

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Run it from the repo root so `.streamlit/config.toml` is picked up.

Inputs (all already in the repo):
- `scrape/Traffic_Density/Dense/clean/district_mean.csv`, `t_clean.csv`
- `scrape/Green_Area/Park_Green_Area/raw_output/green_area_by_district.csv`
- `dataprep/cctv_by_district.csv`, `cctv_info_with_district.csv`
- `dashboard/assets/bkk_districts.json`: district outlines, merged from the BMA subdistrict boundaries and simplified

The index in the app is a placeholder until the team settles the emission formula. See the "ที่มาข้อมูล" tab.
- `dashboard/deck_map/index.html`: small Streamlit component that renders the pydeck map, so clicking a district updates the app without a page reload
