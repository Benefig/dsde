"""One command: raw data -> bronze -> silver -> gold.

    python run_pipeline.py                 # process whatever is new or changed, end to end
    python run_pipeline.py --scrape        # also refresh the scraped sources first
    python run_pipeline.py --only 07,09    # just some notebooks (numbers of the files)
    python run_pipeline.py --from 07       # notebook 07 and everything after it
    python run_pipeline.py --dry-run       # show the plan, run nothing

What it does, in order (each stage is skipped when there is nothing to do):
  1. scrape   (only with --scrape) refresh the raw CSVs under scrape/. A failed scraper is a warning: the CSV from the last run is used.
  2. predict  new CCTV images with no row in predictions/yolo_vehicle_counts.csv are run through the YOLO weights (GPU, resumable).
              Another model's file is never mixed in silently: change the weights with --repredict.
  3. lake     every notebook in lakehouse_notebooks/ runs in number order, the summary (12) last (setup -> bronze/silver -> gold -> summary).
              The notebooks are idempotent: file and row guards skip what is already loaded, changed data lands as a new
              batch (silver keeps the newest row per key), gold is rebuilt only if its result differs.
  4. summary  rows per table, the snapshots this run created, tiers and the Top 10.

Pipeline logic stays in the notebooks; this file only orders and retries them (task T14).
Executed copies and logs go to logs/pipeline/<time>/ (git-ignored); --inplace saves the outputs into the notebooks instead.
Reads .env (LAKE_MODE=local|cloud) through the notebooks' setup cell. Exit code is 0 only when every step passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRED_CSV = ROOT / "predictions" / "yolo_vehicle_counts.csv"
PRED_META = ROOT / "predictions" / "yolo_vehicle_counts.model.json"
IMG_PAT = re.compile(r"^(\d+)_.*_(\d{8})_(\d{6})\.jpg$", re.I)
TRANSIENT = ("server closed the connection", "connection reset", "connection refused", "could not connect",
             "ssl syscall", "ssl connect error", "error for http get", "timeout expired", "temporary failure", "bad gateway", "service unavailable")

# scrapers that run without arguments and write raw_output/ (cached, rate-limited, robots.txt checked inside each)
SCRAPERS = [
    "scrape/Geo/District_Area/scrape_district_area.py",
    "scrape/Vehicle_Registration/DLT_Registered/scrape_dlt_registered.py",
    "scrape/CO2_Emission/Carbon_Independent_Bus/scrape_carbon_independent_bus.py",
    "scrape/CO2_Emission/COemit/scrape_ecosticker.py --output scrape/CO2_Emission/COemit/raw_output/ecosticker_vehicles.csv",
    "scrape/Green_Area/Park_Green_Area/scrape_bkk_park.py",
    "scrape/Traffic_Density/Dense/scrape_bangkok_vehicle_counts.py",
]


def say(msg: str = "") -> None:
    print(msg, flush=True)


def use_venv() -> None:
    """Re-run with the project's .venv Python so `python run_pipeline.py` works from any shell."""
    cand = [ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"]
    venv_py = next((p for p in cand if p.exists()), None)
    if venv_py and Path(sys.prefix).resolve() != (venv_py.parent.parent).resolve():
        raise SystemExit(subprocess.call([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]]))


def data_dir() -> Path:
    if os.environ.get("CCTV_DATA_DIR"):
        return Path(os.environ["CCTV_DATA_DIR"])
    return next((p for p in (ROOT / "data", ROOT.parent / "data") if (p / "cctv_info.csv").exists()), ROOT / "data")


def load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def notebooks() -> list[tuple[int, Path]]:
    found = []
    for p in (ROOT / "lakehouse_notebooks").glob("*/*.ipynb"):
        m = re.match(r"^(\d+)_", p.name)
        if m:
            found.append((int(m.group(1)), p))
    # number order, except the read-only run summary (12) which goes after every table has been built
    return sorted(found, key=lambda f: (f[1].name.startswith("12_"), f[0]))


def numbers(text: str | None) -> set[int]:
    return {int(x) for x in text.split(",") if x.strip()} if text else set()


# ---------------------------------------------------------------- stage 1: scrape
def stage_scrape(py: str, dry: bool) -> None:
    say("== 1. scrape: refresh raw sources ==")
    for entry in SCRAPERS:
        rel, *extra = entry.split()          # "<script> [args]": a scraper whose default output is not its raw_output/ folder
        script = ROOT / rel
        if not script.exists():
            say(f"   skip   {rel} (missing)")
            continue
        if dry:
            say(f"   would run {rel}")
            continue
        t = time.time()
        r = subprocess.run([py, str(script), *extra], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONUTF8": "1"})
        status = "ok" if r.returncode == 0 else "FAILED (using the CSV from the last run)"
        say(f"   {status:<9} {rel}  {time.time() - t:.0f}s")
        if r.returncode:
            say("            " + "\n            ".join((r.stderr or r.stdout).strip().splitlines()[-4:]))


# ---------------------------------------------------------------- stage 2: predict
def done_files() -> set[str]:
    if not PRED_CSV.exists():
        return set()
    with open(PRED_CSV, encoding="utf-8-sig", newline="") as f:
        return {r["filename"] for r in csv.DictReader(f)}


def stage_predict(py: str, a: argparse.Namespace) -> None:
    say("== 2. predict: vehicle counts for new images ==")
    images = [p.name for p in (data_dir() / "cctv_images").rglob("*.jpg")] if (data_dir() / "cctv_images").exists() else []
    if not images:
        say("   no images found: using predictions/ as it is")
        return
    weights = Path(a.weights)
    if not weights.is_absolute():
        weights = ROOT / weights
    meta = json.loads(PRED_META.read_text(encoding="utf-8")) if PRED_META.exists() else {}
    done = done_files()
    todo = [n for n in images if n not in done]
    say(f"   images {len(images)}, already predicted {len(done & set(images))}, new {len(todo)}; weights {weights.name}"
        + (f" (file made by {meta['weights']})" if meta.get("weights") else ""))
    changed = meta.get("weights") and meta["weights"] != weights.name
    if a.repredict:
        if PRED_CSV.exists() and not a.dry_run:
            bak = PRED_CSV.with_name(f"yolo_vehicle_counts.bak-{datetime.now():%Y%m%d-%H%M%S}.csv")
            PRED_CSV.rename(bak)
            say(f"   --repredict: old file kept as {bak.name}")
        todo = images
    elif changed and todo:
        raise SystemExit(f"   STOP: predictions were made by {meta['weights']} but --weights is {weights.name}; "
                         "mixing two models in one file would make the counts incomparable. Use --repredict to redo all images.")
    elif changed:
        say(f"   note: --weights {weights.name} differs from the file's model; nothing new to predict, file kept")
    if not todo or a.no_predict:
        say("   nothing to predict" if not todo else "   --no-predict: skipped")
        return
    if a.dry_run:
        say(f"   would predict {len(todo)} images")
        return
    if not weights.exists():
        raise SystemExit(f"   STOP: weights not found: {weights}")
    cmd = [py, str(ROOT / "dataprep" / "predict_vehicle_counts.py"), "--weights", str(weights), "--out", str(PRED_CSV)]
    t = time.time()
    r = subprocess.run(cmd, cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"})
    if r.returncode:
        raise SystemExit("   STOP: prediction failed (it is resumable: run again to continue)")
    n = len(done_files())
    PRED_META.write_text(json.dumps({"weights": weights.name, "conf": 0.25, "imgsz": 640, "rows": n,
                                     "updated": datetime.now().isoformat(timespec="seconds")}, indent=1) + "\n", encoding="utf-8")
    say(f"   predicted {len(todo)} images in {time.time() - t:.0f}s, file now {n} rows")


# ---------------------------------------------------------------- stage 3: notebooks
def run_notebook(py: str, nb: Path, out_dir: Path, a: argparse.Namespace, env: dict) -> tuple[bool, str]:
    log = out_dir / (nb.stem + ".log")
    cmd = [py, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute",
           "--ExecutePreprocessor.kernel_name=dsde", "--ExecutePreprocessor.timeout=3600", str(nb)]
    cmd += ["--inplace"] if a.inplace else ["--output-dir", str(out_dir)]
    text = ""
    for attempt in range(1, a.retries + 2):
        with open(log, "w", encoding="utf-8") as fh:
            rc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
        text = log.read_text(encoding="utf-8", errors="replace")
        if rc == 0:
            return True, text
        if attempt <= a.retries and any(k in text.lower() for k in TRANSIENT):
            say(f"      connection problem, retry {attempt}/{a.retries} in 20 s")
            time.sleep(20)
            continue
        break
    return False, text


def stage_notebooks(py: str, a: argparse.Namespace, out_dir: Path) -> tuple[bool, Path | None]:
    say("== 3. lake: bronze -> silver -> gold (notebooks, in number order) ==")
    only, skip = numbers(a.only), numbers(a.skip)
    plan = [(n, p) for n, p in notebooks() if n >= (int(a.from_) if a.from_ else 0) and (not only or n in only) and n not in skip]
    if not plan:
        say("   nothing selected")
        return True, None
    env = {**os.environ, "PYTHONUTF8": "1", "PIPELINE_RUN_START": datetime.now(timezone.utc).isoformat()}
    ok_all, summary_nb, results = True, None, []
    for i, (n, p) in enumerate(plan):
        rel = p.relative_to(ROOT / "lakehouse_notebooks").as_posix()
        if a.dry_run:
            say(f"   would run {rel}")
            continue
        say(f"   [{n:02d}] {rel} ...")
        t = time.time()
        ok, text = run_notebook(py, p, out_dir, a, env)
        results.append((rel, ok, time.time() - t))
        say(f"        {'ok' if ok else 'FAILED'}  {time.time() - t:.0f}s")
        if not ok:
            say("        " + "\n        ".join(text.strip().splitlines()[-18:]))
            say(f"        full log: {out_dir / (p.stem + '.log')}")
            skipped = [q.name for _, q in plan[i + 1:]]
            if skipped:
                say(f"   stopped: later notebooks depend on this one, not run: {', '.join(skipped)}")
            ok_all = False
            break
        if p.name.startswith("12_"):
            summary_nb = p if a.inplace else out_dir / p.name
    return ok_all, summary_nb


# ---------------------------------------------------------------- stage 4: summary
def print_summary(nb_path: Path | None) -> None:
    say("== 4. summary ==")
    if not nb_path or not nb_path.exists():
        say("   (summary notebook 12 did not run)")
        return
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    for c in nb["cells"]:
        if "summary" in c.get("metadata", {}).get("tags", []):
            for o in c.get("outputs", []):
                if o.get("output_type") == "stream":
                    say("".join(o["text"]))


def main() -> int:
    use_venv()
    ap = argparse.ArgumentParser(description="raw data -> bronze -> silver -> gold, one command", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("What it does")[0])
    ap.add_argument("--scrape", action="store_true", help="refresh the scraped raw CSVs first (slow, polite, needs internet)")
    ap.add_argument("--weights", default="bestMax.pt", help="YOLO weights for new images (default: bestMax.pt)")
    ap.add_argument("--repredict", action="store_true", help="redo ALL images with --weights (old file is kept as .bak)")
    ap.add_argument("--no-predict", action="store_true", help="skip the prediction stage")
    ap.add_argument("--only", help="comma list of notebook numbers, e.g. 07,09")
    ap.add_argument("--from", dest="from_", help="start at this notebook number")
    ap.add_argument("--skip", help="comma list of notebook numbers to skip")
    ap.add_argument("--inplace", action="store_true", help="save outputs into the notebooks (default: executed copies in logs/)")
    ap.add_argument("--retries", type=int, default=2, help="retries per notebook on a dropped connection (default 2)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    load_env()
    py = sys.executable
    out_dir = ROOT / "logs" / "pipeline" / datetime.now().strftime("%Y%m%d-%H%M%S")
    if not a.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
    say(f"pipeline  mode={os.environ.get('LAKE_MODE', 'local')}  data={data_dir()}  logs={out_dir if not a.dry_run else '-'}")
    t0 = time.time()
    if a.scrape:
        stage_scrape(py, a.dry_run)
    stage_predict(py, a)
    ok, summary_nb = stage_notebooks(py, a, out_dir)
    if ok and not a.dry_run:
        print_summary(summary_nb)
    say(f"\n{'DONE' if ok else 'FAILED'} in {time.time() - t0:.0f}s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
