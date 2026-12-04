"""Read the dashboard's tables from the DuckLake lakehouse (gold + a few silver tables).

Connection is the same as the notebooks' setup cell: `.env` in the repo root,
LAKE_MODE=local (./lake) or LAKE_MODE=cloud (Supabase Postgres catalog + R2 bucket).

LAKE_SNAPSHOT_DIR=<folder> reads the same tables from Parquet files named
<schema>.<table>.parquet instead (offline copy, or for testing). `export_snapshot()` writes one.
"""
from __future__ import annotations

import os
import re
import socket
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CATALOG_NAME = "cctv"

# key -> query. Keys are also the snapshot file names (<key>.parquet).
TABLES = {
    "gold.district_priority": "SELECT * FROM cctv.gold.district_priority",
    "gold.district_carbon_balance": "SELECT * FROM cctv.gold.district_carbon_balance",
    "gold.district_vehicle_emission": "SELECT * FROM cctv.gold.district_vehicle_emission",
    "gold.model_parameter": "SELECT * FROM cctv.gold.model_parameter",
    "gold.district_priority_score": "SELECT * FROM cctv.gold.district_priority_score",   # notebook gold_priority_score: score Pd, level 1-5
    "gold.priority_score_parameter": "SELECT * FROM cctv.gold.priority_score_parameter",
    "silver.district_traffic_mean": "SELECT * FROM cctv.silver.district_traffic_mean",
    "silver.traffic_count": "SELECT * FROM cctv.silver.traffic_count",
    "silver.camera_info": "SELECT * FROM cctv.silver.camera_info",
    # district of each camera (camera_info has none): from the per-image prediction table
    "camera_district": """SELECT camera_id, any_value(district_id) AS district_id, count(*) AS n_images
                          FROM cctv.silver.cctv_vehicle_count WHERE district_id IS NOT NULL GROUP BY camera_id""",
}
SECRETS = ("PG_PASSWORD", "S3_SECRET_ACCESS_KEY", "S3_ACCESS_KEY_ID")


class LakeError(RuntimeError):
    pass


def _load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _mask(msg: str) -> str:
    for name in SECRETS:
        if os.environ.get(name):
            msg = msg.replace(os.environ[name], "****")
    return msg


def _open_catalog(Catalog, uri: str, data_path: str, props: dict | None):
    """Open the catalog. DuckLake compares DATA_PATH with the stored one as text, so "C:/..." and "c:/..." differ:
    when it is the same local folder, open with the stored spelling (same rule as the notebooks' setup cell)."""
    try:
        return Catalog(CATALOG_NAME, uri, data_path=data_path, properties=props)
    except Exception as e:
        m = re.search(r'existing data path in the catalog "(.+?)"', str(e))
        same = lambda p: os.path.normcase(os.path.normpath(p))
        if props is None and m and same(m[1]) == same(data_path):   # props is None: local mode
            return Catalog(CATALOG_NAME, uri, data_path=m[1], properties=props)
        raise


def _connect():
    """Open the catalog read-style (we only run SELECTs) and return the DuckDB connection."""
    import duckdb
    from pyducklake import Catalog

    mode = os.environ.get("LAKE_MODE", "local").strip().lower()
    if mode == "local":
        lake = ROOT / "lake"
        if not (lake / "metadata.ducklake").exists():
            raise LakeError("ไม่พบ lake ในเครื่อง (lake/metadata.ducklake) และ .env ไม่ได้ตั้ง LAKE_MODE=cloud")
        uri, data_path, props = str(lake / "metadata.ducklake"), str(lake / "data"), None
    elif mode == "cloud":
        need = ["PG_HOST", "PG_DATABASE", "PG_USER", "PG_PASSWORD", "S3_ENDPOINT", "S3_BUCKET",
                "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            raise LakeError(f"ค่าใน .env ยังไม่ครบ: {', '.join(missing)}")
        duckdb.connect().execute("INSTALL postgres; INSTALL httpfs; INSTALL ducklake;")
        try:
            hostaddr = f" hostaddr={socket.gethostbyname(os.environ['PG_HOST'])}"
        except OSError:
            hostaddr = ""
        uri = (f"postgres:dbname={os.environ['PG_DATABASE']} host={os.environ['PG_HOST']} "
               f"port={os.environ.get('PG_PORT', '5432')} user={os.environ['PG_USER']} "
               f"password={os.environ['PG_PASSWORD']} sslmode=require{hostaddr}")
        data_path = f"s3://{os.environ['S3_BUCKET']}/{os.environ.get('S3_PREFIX', 'cctv-lake').strip('/')}/"
        props = {
            "s3_endpoint": os.environ["S3_ENDPOINT"].replace("https://", "").replace("http://", "").rstrip("/"),
            "s3_access_key_id": os.environ["S3_ACCESS_KEY_ID"],
            "s3_secret_access_key": os.environ["S3_SECRET_ACCESS_KEY"],
            "s3_region": os.environ.get("S3_REGION", "auto"),
            "s3_url_style": "path",
        }
    else:
        raise LakeError("LAKE_MODE ต้องเป็น local หรือ cloud")
    try:
        catalog = _open_catalog(Catalog, uri, data_path, props)
    except Exception as e:  # never show passwords or keys
        raise LakeError(f"เชื่อมต่อ lake ไม่ได้: {type(e).__name__}: {_mask(str(e))}") from None
    return catalog.connection


def load_tables() -> dict[str, pd.DataFrame]:
    """{'gold.district_priority': DataFrame, ...} for every name in TABLES."""
    _load_env()
    snap = os.environ.get("LAKE_SNAPSHOT_DIR")
    if snap:
        d = Path(snap)
        missing = [t for t in TABLES if not (d / f"{t}.parquet").exists()]
        if missing:
            raise LakeError(f"ไม่พบไฟล์ใน {d}: {', '.join(missing)}")
        return {t: pd.read_parquet(d / f"{t}.parquet") for t in TABLES}
    con = _connect()
    out = {}
    try:
        for t, q in TABLES.items():
            out[t] = con.sql(q).df()
    except Exception as e:
        raise LakeError(f"อ่านตารางไม่ได้: {type(e).__name__}: {_mask(str(e))}") from None
    return out


def export_snapshot(folder: str | Path) -> None:
    """Write every table in TABLES to <folder>/<schema>.<table>.parquet (run where the lake is reachable)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    os.environ.pop("LAKE_SNAPSHOT_DIR", None)
    for name, frame in load_tables().items():
        frame.to_parquet(folder / f"{name}.parquet", index=False)
        print(f"{name}: {len(frame)} rows")


if __name__ == "__main__":   # python 3_bi_dashboard/lake.py <folder>
    import sys
    export_snapshot(sys.argv[1] if len(sys.argv) > 1 else ROOT / "3_bi_dashboard" / "snapshot")
