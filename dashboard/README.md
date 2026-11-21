# dashboard

Streamlit app comparing traffic counts and green area for the 50 Bangkok districts. Maps use pydeck.

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

Run it from the repo root so `.streamlit/config.toml` is picked up.

Data: the app reads the **gold** tables `gold.dashboard_district`, `gold.dashboard_intersection` and `gold.dashboard_camera`, built from silver by `lakehouse_notebooks/gold/11_gold_dashboard_tables_T31.ipynb` (part of `python run_pipeline.py`). `dashboard/data_source.py` reads them in one of two ways:

| `DASHBOARD_SOURCE` | Reads | Use |
|---|---|---|
| `snapshot` (default) | `dashboard/data/gold_*.csv`, written by notebook 11 and kept in git | demo, teammates, no lake credentials needed |
| `lake` | the gold tables in the lake (`LAKE_MODE` and credentials from `.env`, like the notebooks) | always current |

```bash
DASHBOARD_SOURCE=lake streamlit run dashboard/app.py     # PowerShell: $env:DASHBOARD_SOURCE="lake"
```

To refresh the snapshot after new data: `python run_pipeline.py` (or `--only 11`), then commit `dashboard/data/`.

Other files:
- `dashboard/assets/bkk_districts.json`: district outlines, merged from the BMA subdistrict boundaries and simplified (geometry is not in the lake)
- `dashboard/deck_map/index.html`: small Streamlit component that renders the pydeck map, so clicking a district updates the app without a page reload

The index in the app is a placeholder until the team settles the emission formula. See the "ที่มาข้อมูล" tab.
