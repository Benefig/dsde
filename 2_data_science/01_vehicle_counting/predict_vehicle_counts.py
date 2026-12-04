"""Count vehicles per CCTV image with the fine-tuned YOLOv8n weights (best.pt) on the GPU.

Input : <data>/cctv_images/<camera_id>/*.jpg  and  best.pt
Output: 2_data_science/01_vehicle_counting/predictions/yolo_vehicle_counts.csv   one row per image, resumable (images already in the file are skipped)
        columns: camera_id, timestamp, motorcycle, car, pickup, van, bus, truck, total, filename

This is model inference outside the lake pipeline, so it is a script and not a numbered notebook
(same reason as assign_district.py). Notebook cctv_vehicle_counts_motorcycle_estimate loads the CSV into bronze.
The file may also be produced elsewhere (a teammate's machine): see 2_data_science/01_vehicle_counting/predictions/README.md.

Run (from the repo root, with the .venv active):
  python 2_data_science/01_vehicle_counting/predict_vehicle_counts.py --weights ../best.pt
"""
from __future__ import annotations

import argparse
import csv
import os
import re
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[2]
PAT = re.compile(r"^(\d+)_.*_(\d{8})_(\d{6})\.jpg$", re.I)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get("CCTV_DATA_DIR") or next(
        (str(p) for p in (ROOT / "data", ROOT.parent / "data") if (p / "cctv_info.csv").exists()), str(ROOT / "data")))
    ap.add_argument("--out", default=str(ROOT / "2_data_science" / "01_vehicle_counting" / "predictions" / "yolo_vehicle_counts.csv"))
    ap.add_argument("--weights", default=str(ROOT.parent / "best.pt"))
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--device", default="0", help="GPU index, or 'cpu'")
    a = ap.parse_args()

    data = Path(a.data)
    out = Path(a.out)
    model = YOLO(a.weights)
    # fixed column order (what notebook cctv_vehicle_counts_motorcycle_estimate expects); classes are matched by NAME, so a model with another class order works
    names = ["motorcycle", "car", "pickup", "van", "bus", "truck"]
    by_name = {v.lower(): k for k, v in model.names.items()}
    assert sorted(by_name) == sorted(names), f"model classes {sorted(by_name)} are not {sorted(names)}"
    col = {by_name[n]: i for i, n in enumerate(names)}          # model class index -> column
    files = sorted((data / "cctv_images").rglob("*.jpg"))
    done: set[str] = set()
    if out.exists():
        with open(out, encoding="utf-8-sig") as f:
            done = {r["filename"] for r in csv.DictReader(f)}
    todo = [p for p in files if p.name not in done]
    print(f"images {len(files)}, already done {len(done)}, to do {len(todo)}", flush=True)

    new = not out.exists()
    with open(out, "a", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["camera_id", "timestamp", *names, "total", "filename"])
        for i in range(0, len(todo), a.batch):
            batch = todo[i:i + a.batch]
            res = model.predict([str(p) for p in batch], device=a.device, half=a.device != "cpu",
                                imgsz=a.imgsz, conf=a.conf, verbose=False)
            for p, r in zip(batch, res):
                m = PAT.match(p.name)
                cam = m.group(1) if m else p.parent.name
                d, t = (m.group(2), m.group(3)) if m else ("", "")
                ts = f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}:{t[4:]}" if m else ""
                cnt = [0] * len(names)
                for c in r.boxes.cls.int().tolist():
                    cnt[col[c]] += 1
                w.writerow([cam, ts, *cnt, sum(cnt), p.name])
            fh.flush()
            if (i // a.batch) % 50 == 0:
                print(f"{i + len(batch)}/{len(todo)}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
