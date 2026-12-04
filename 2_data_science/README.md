# 2_data_science

| Folder | What is inside |
|---|---|
| `01_vehicle_counting/` | `predict_vehicle_counts.py` (YOLO counts per CCTV image), `models/` weights, `predictions/` output read by notebook `cctv_vehicle_counts_motorcycle_estimate` |
| `02_carbon_balance/` | notebook `gold_carbon_balance_tiers` (district carbon balance, Tier 1-4) and notebook `gold_priority_score` (priority score, urgency level 1-5) |

Notebooks run as part of `python run_pipeline.py`. Predicting new images needs `ultralytics` (see `requirements.txt`).

Ranking stops at district level. No planting sites or places are recommended: there is not enough data.
