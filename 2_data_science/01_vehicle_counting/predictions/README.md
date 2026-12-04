# predictions · model output drop-in

`yolo_vehicle_counts.csv` is the **hand-over slot** between the computer-vision work (YOLO weights) and the lake. Notebook `1_data_engineering/01_cctv/cctv_vehicle_counts_motorcycle_estimate.ipynb` reads it; nothing else needs to change when the file is replaced.

**Now in the repo:** the output of `bestMax.pt` ("nightvision", YOLO11s-size, conf 0.25, imgsz 640) on all 61,319 images. The teammate who owns the model pushes their own file over it.

## How to upload your own predictions

1. Produce a CSV with **exactly** these columns, in this order, UTF-8 (BOM is fine), one row per image:

| Column | Type | Rule |
|---|---|---|
| `camera_id` | int | equals the camera in the file name (`silver.image_manifest`) |
| `timestamp` | `YYYY-MM-DD HH:MM:SS` | Bangkok local time, equals the time in the file name |
| `motorcycle`, `car`, `pickup`, `van`, `bus`, `truck` | int >= 0 | detections per class |
| `total` | int | sum of the six classes |
| `filename` | text | exact image file name, **unique** |

2. Save it as `2_data_science/01_vehicle_counting/predictions/yolo_vehicle_counts.csv` (or set env var `YOLO_COUNTS_CSV` to another path).
3. Run notebook `cctv_vehicle_counts_motorcycle_estimate` from `dsde/`:
   `.venv/Scripts/python -m nbconvert --to notebook --execute --inplace 1_data_engineering/01_cctv/cctv_vehicle_counts_motorcycle_estimate.ipynb`

The notebook checks the columns first and stops with a clear message if they are wrong. A new file has a new SHA-256, so it is ingested into bronze as a new batch; silver keeps the **newest** row per `filename`, so images re-predicted by a better model replace the old counts. Rows that disagree with the real images (wrong camera, wrong timestamp, total not equal to the sum) are rejected from silver and make the check cell fail. A file that covers only part of the images is fine; coverage is printed.

To produce the file yourself: `python 2_data_science/01_vehicle_counting/predict_vehicle_counts.py --weights path/to/best.pt` (GPU, resumable).
