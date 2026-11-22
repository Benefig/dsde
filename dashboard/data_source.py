"""Where the dashboard gets its data: the gold tables built by lakehouse_notebooks/gold/11_gold_dashboard_tables_T31.

Two ways to read the same three tables (column names are the gold names):

  DASHBOARD_SOURCE=snapshot   (default) CSV files in dashboard/data/, written by notebook 11 and kept in git.
                              Fast, works offline, no lake credentials needed.
  DASHBOARD_SOURCE=lake       query the lake directly (LAKE_MODE=local|cloud and the credentials from .env,
                              same variables as the notebooks). Always current; slower to start.

Refresh the snapshot with `python run_pipeline.py` (or run notebook 11 alone).
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
SNAP_DIR = APP_DIR / "data"
TABLES = ("dashboard_district", "dashboard_intersection", "dashboard_camera")


def source() -> str:
    s = os.environ.get("DASHBOARD_SOURCE", "snapshot").strip().lower()
    if s not in ("snapshot", "lake"):
        raise RuntimeError("DASHBOARD_SOURCE must be 'snapshot' or 'lake'")
    return s


def _read_snapshot() -> dict[str, pd.DataFrame]:
    out = {}
    for name in TABLES:
        f = SNAP_DIR / f"gold_{name}.csv"
        if not f.exists():
            raise FileNotFoundError(f"{f} is missing. Build it with `python run_pipeline.py --only 11` (needs the lake), "
                                    "or `git pull` if a teammate has already committed it.")
        out[name] = pd.read_csv(f, encoding="utf-8-sig", dtype={"district_id": str})
    return out


def _load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _read_lake() -> dict[str, pd.DataFrame]:
    """Same connection as the notebooks' setup cell (local file lake or the shared Supabase + R2 lake)."""
    import socket

    import duckdb
    from pyducklake import Catalog

    _load_env()
    mode = os.environ.get("LAKE_MODE", "local").strip().lower()
    if mode == "local":
        lake = ROOT / "lake"
        cat = Catalog("cctv", str(lake / "metadata.ducklake"), data_path=str(lake / "data"))
    else:
        need = ["PG_HOST", "PG_DATABASE", "PG_USER", "PG_PASSWORD", "S3_ENDPOINT", "S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise RuntimeError(f"missing in .env / environment: {missing} (see docs/cloud_lakehouse_setup.md)")
        duckdb.connect().execute("INSTALL postgres; INSTALL httpfs; INSTALL ducklake;")
        try:
            hostaddr = f" hostaddr={socket.gethostbyname(os.environ['PG_HOST'])}"
        except OSError:
            hostaddr = ""
        uri = (f"postgres:dbname={os.environ['PG_DATABASE']} host={os.environ['PG_HOST']} port={os.environ.get('PG_PORT', '5432')} "
               f"user={os.environ['PG_USER']} password={os.environ['PG_PASSWORD']} sslmode=require{hostaddr}")
        props = {
            "s3_endpoint": os.environ["S3_ENDPOINT"].replace("https://", "").replace("http://", "").rstrip("/"),
            "s3_access_key_id": os.environ["S3_ACCESS_KEY_ID"], "s3_secret_access_key": os.environ["S3_SECRET_ACCESS_KEY"],
            "s3_region": os.environ.get("S3_REGION", "auto"), "s3_url_style": "path",
        }
        cat = Catalog("cctv", uri, data_path=f"s3://{os.environ['S3_BUCKET']}/{os.environ.get('S3_PREFIX', 'cctv-lake').strip('/')}/", properties=props)
    cat.connection.execute("SET TimeZone = 'Asia/Bangkok'")
    return {name: cat.connection.sql(f"SELECT * FROM cctv.gold.{name}").df().astype({"district_id": str}) for name in TABLES}


def load_gold() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(district, intersection, camera) gold tables, sorted the same way whichever source is used."""
    tabs = _read_lake() if source() == "lake" else _read_snapshot()
    d = tabs["dashboard_district"].sort_values("district_id").reset_index(drop=True)
    i = tabs["dashboard_intersection"].reset_index(drop=True)
    c = tabs["dashboard_camera"].sort_values("camera_id").reset_index(drop=True)
    return d, i, c
