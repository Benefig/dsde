# predictions · model output drop-in

`yolo_vehicle_counts.csv` is the **hand-over slot** between the computer-vision work (YOLOv8n `best.pt`) and the lake. Notebook `lakehouse_notebooks/cctv/07_cctv_vehicle_counts_motorcycle_estimate_T12.ipynb` reads it; nothing else needs to change when the file is replaced.

**Now in the repo:** the output of `bestCCTV_yolo11s.pt` (YOLO11s, conf 0.25, imgsz 640) on all 61,319 images (conf 0.25, imgsz 640). The teammate who owns the model pushes their own file over it.

## How to upload your own predictions

1. Produce a CSV with **exactly** these columns, in this order, UTF-8 (BOM is fine), one row per image:

| Column | Type | Rule |
|---|---|---|
| `camera_id` | int | equals the camera in the file name (`silver.image_manifest`) |
| `timestamp` | `YYYY-MM-DD HH:MM:SS` | Bangkok local time, equals the time in the file name |
| `motorcycle`, `car`, `pickup`, `van`, `bus`, `truck` | int >= 0 | detections per class |
| `total` | int | sum of the six classes |
| `filename` | text | exact image file name, **unique** |

2. Save it as `predictions/yolo_vehicle_counts.csv` (or set env var `YOLO_COUNTS_CSV` to another path).
3. Run notebook 07 from `dsde/`:
   `.venv/Scripts/python -m jupyter nbconvert --to notebook --execute --inplace lakehouse_notebooks/cctv/07_cctv_vehicle_counts_motorcycle_estimate_T12.ipynb`

The notebook checks the columns first and stops with a clear message if they are wrong. A new file has a new SHA-256, so it is ingested into bronze as a new batch; silver keeps the **newest** row per `filename`, so images re-predicted by a better model replace the old counts. Rows that disagree with the real images (wrong camera, wrong timestamp, total not equal to the sum) are rejected from silver and make the check cell fail. A file that covers only part of the images is fine; coverage is printed.

To produce the file yourself: `python dataprep/predict_vehicle_counts.py --weights path/to/best.pt` (GPU, resumable).
