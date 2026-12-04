# 4_web_scraping

| Folder | Source for notebook | What is inside |
|---|---|---|
| `Green_Area/Park_Green_Area/` | 02 | parks and green area by district |
| `CO2_Emission/` | 03, 05, 06 | emission factors: Eco Sticker, bus and coach, TGO trucks |
| `Traffic_Density/Dense/` | 04 | BMA intersection counts; `clean/` holds the team's reference files and fix lists |
| `Geo/District_Area/` | 08 | district areas |
| `Vehicle_Registration/DLT_Registered/` | 10 | registered vehicles by type |

Refresh with `python run_pipeline.py --scrape` (run from the repo root). The TGO truck parser reads a hand-downloaded PDF
and is run by hand.
