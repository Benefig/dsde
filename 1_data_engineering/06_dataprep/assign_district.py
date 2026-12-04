"""Assign each BMA CCTV camera to its Bangkok district (khet) and clean the English location text.

Input : cctv_info.csv (100 cameras, Thai + English location text, lat/long)
Output: 1_data_engineering/06_dataprep/cctv_info_with_district.csv   one row per camera + district columns
        1_data_engineering/06_dataprep/cctv_by_district.csv          one row per district (all 50)

Method
  1. Point-in-polygon: camera lat/long vs. the 50 Bangkok district polygons from
     geoBoundaries THA ADM2 (source: Royal Thai Survey Department / OCHA, CC BY 3.0 IGO).
  2. near_border = camera is < NEAR_BORDER_M metres from its district edge
     (cameras sit on roads, and many district borders follow roads).
  3. English location text is rewritten where it disagrees with the Thai text,
     which matches the coordinates (see FIX). Thai text in the source is truncated,
     so English rows that already agree with it are kept.

Run (from the repo root):
  python 1_data_engineering/06_dataprep/assign_district.py --download          # first run: fetches the 266 MB boundary file
  python 1_data_engineering/06_dataprep/assign_district.py --input path/to/cctv_info.csv
"""
from __future__ import annotations

import argparse
import os
import sys
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

BOUNDARY_URL = ("https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/"
                "gbOpen/THA/ADM2/geoBoundaries-THA-ADM2.geojson")
BOUNDARY_PATH = HERE / "geo" / "geoBoundaries-THA-ADM2.geojson"   # git-ignored (266 MB)
BOUNDARY_SIZE = 265_765_263
NEAR_BORDER_M = 30
UTM47N = 32647  # metric CRS for distances in Bangkok

# The 50 Bangkok districts, spelled as in geoBoundaries
BANGKOK_DISTRICTS = [
    "Bang Bon", "Bang Kapi", "Bang Khae", "Bang Khen", "Bang Kho Laem", "Bang Khun Thian",
    "Bang Na", "Bang Phlat", "Bang Rak", "Bang Sue", "Bangkok Noi", "Bangkok Yai",
    "Bueng Kum", "Chatuchak", "Chom Thong", "Din Daeng", "Don Mueang", "Dusit",
    "Huai Khwang", "Khan Na Yao", "Khlong Sam Wa", "Khlong San", "Khlong Toei", "Lak Si",
    "Lat Krabang", "Lat Phrao", "Min Buri", "Nong Chok", "Nong Khaem", "Pathum Wan",
    "Phasi Charoen", "Phaya Thai", "Phra Khanong", "Phra Nakhon", "Pom Prap Sattru Phai",
    "Prawet", "Rat Burana", "Ratchathewi", "Sai Mai", "Samphanthawong", "Saphan Sung",
    "Sathon", "Suan Luang", "Taling Chan", "Thawi Watthana", "Thon Buri", "Thung Khru",
    "Vadhana", "Wang Thonglang", "Yan Nawa",
]

# English fixes, checked by hand against the Thai `location` / `location_detail`.
# camera_id: (location_en, location_detail_en); None = keep the source value.
FIX = {
    # placeholders "connect BMAcctv"
    915: ("Wongwian Yai Roundabout", "Wongwian Yai Roundabout"),
    939: ("Mahatthai Intersection", "Mahatthai Intersection"),
    913: ("S.A.B. Intersection", "S.A.B. Intersection"),
    938: ("Ramkhamhaeng-Rama 9 Intersection", "Ramkhamhaeng-Rama 9"),
    # null in the source
    1589: ("Maen Si Intersection", "Maen Si Intersection"),
    # English disagrees with Thai
    542: ("Lang Suan Intersection", "Lang Suan Intersection"),
    1103: ("Ratchada-Ratchaphruek Intersection (Ratchadaphisek Road side)", "From Tha Phra Intersection"),
    32: ("Bang Yi Ruea Intersection (Thoet Thai Road side)", "From Talat Phlu Intersection"),
    26: ("Bukkhalo Intersection (Charoen Nakhon Road side)", "From Charoen Nakhon Intersection"),
    126: ("Footbridge near Soi Ratchadaphisek 30 on Ratchadaphisek Road", None),
    127: ("Footbridge near Soi Ratchadaphisek 30 on Ratchadaphisek Road", None),
    158: (None, "Charoen Nakhon Road (Inbound)"),
    1195: ("Bukkhalo Intersection (Mahai Sawan Road, Inbound)", None),
    70: ("In front of the Bank of Thailand on Sam Sen Road", None),
    1408: ("Thiam Ruam Mit Intersection", "Towards Thiam Ruam Mit Road"),
    603: (None, "Silom-Naradhiwas Intersection"),
    124: ("Ratchada-Lat Phrao Intersection (Lat Phrao Road side)", "From Chok Chai 4 Intersection"),
    125: ("Ratchada-Lat Phrao Intersection (Lat Phrao Road side)", "From Ratchayothin Intersection"),
    123: ("Ratchada-Lat Phrao Intersection (Ratchadaphisek Road side)", "From Ratchada-Sutthisan Intersection"),
    595: ("Ban Khaek Intersection", "Ban Khaek Intersection"),
    1132: ("Footbridge in front of Wat Suwan", "From Charoen Nakhon Tai Intersection"),
    1078: ("Footbridge in front of Wat Suwan", "From Khlong San Intersection"),
    1112: ("Sutthisan Intersection (Vibhavadi Rangsit Road)", "From Ratchada-Sutthisan Intersection"),
    572: ("Borommaratchachonnani Elevated Parallel Road", "Taling Chan on-ramp section"),
    112: ("Thiam Ruam Mit Intersection (Thiam Ruam Mit Road)", "Towards Huai Khwang Intersection"),
    556: (None, "Vajira Intersection"),
    363: ("Khet Dusit Intersection", "Khet Dusit Intersection"),
    75: ("Ratchada-Naradhiwas Intersection (Naradhiwas Road side)", "From Sathu Pradit Expressway Intersection"),
    529: ("Phutthamonthon Sai 2 Road Junction (Inbound side)", "Phutthamonthon Sai 2 Road (Inbound)"),
    1188: ("Phutthamonthon Sai 2 Road Junction", "Phutthamonthon Sai 2 Road Junction"),
    604: (None, "Rear view of traffic heading to Sala Daeng Intersection"),
    432: ("Sam Yan Intersection", "Sam Yan Intersection"),
    619: ("Henri Dunant Intersection", "Henri Dunant Intersection"),
    371: (None, "Krung Kasem Road, left-side traffic towards Makkhawan Intersection"),
    370: (None, "Thewet Intersection, left-side traffic towards Pracha Kasem Intersection"),
    1039: ("Near Narit Damrat Bridge, Khlong Maha Nak", "Towards Lan Luang Intersection"),
    630: (None, "Gesagomon Intersection (Amnuai Songkhram Road side)"),
    82: (None, "From Mo Leng Intersection"),
    88: ("Chan-Sathu Pradit Intersection", None),
    1804: ("Entrance to Soi On Nut 33 on On Nut Road", "Rear view of traffic heading to Suan Luang Intersection"),
    500: ("Mit Samphan Intersection", None),
    1060: (None, "Towards Rama 1 Road"),
    277: ("Victory Monument Intersection", "Towards Phaya Thai Intersection"),
    1071: ("Kamphaeng Phet Intersection (Phahon Yothin Road side)", "From Lat Phrao Intersection"),
    1028: ("Saphan Daeng Intersection", "Saphan Daeng Intersection"),
    68: ("In front of Bangkok Bank, Worachak Branch, on Worachak Road", "From Maen Si Intersection"),
    1362: ("Sam Sen Intersection", "Sam Sen Intersection"),
    36: ("Ratchada-Ratchaphruek Intersection (Ratchaphruek Road side)", "From Taksin Intersection"),
    599: (None, "Surasak Intersection"),
    141: (None, "From Lat Phrao Five-way Intersection (Outbound)"),
    1815: (None, "Front view of traffic from Phang Mueang Intersection"),
    # detail was "0" in the source
    576: (None, "Bang Lamphu Intersection"),
    1368: ("Phanitchayakan Intersection", "Phanitchayakan Intersection"),
    546: ("Phanitchayakan Intersection", "Phanitchayakan Intersection (Phitsanulok Road side)"),
}


def find_input(arg: str | None) -> Path:
    """Same lookup order as the notebooks: --input, CCTV_DATA_DIR, dsde/data, ../data."""
    if arg:
        cands = [Path(arg)]
    else:
        cands = [Path(os.environ["CCTV_DATA_DIR"]) / "cctv_info.csv"] if os.environ.get("CCTV_DATA_DIR") else []
        cands += [ROOT / "data" / "cctv_info.csv", ROOT.parent / "data" / "cctv_info.csv"]
    for p in cands:
        if p.exists():
            return p
    sys.exit(f"cctv_info.csv not found; tried: {[str(p) for p in cands]}. Use --input.")


def get_boundaries(path: Path, download: bool) -> gpd.GeoDataFrame:
    if not path.exists():
        if not download:
            sys.exit(f"Boundary file missing: {path}\nRe-run with --download (266 MB) or pass --boundary.")
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {BOUNDARY_URL} -> {path} ...")
        urllib.request.urlretrieve(BOUNDARY_URL, path)
        if path.stat().st_size != BOUNDARY_SIZE:
            print(f"WARNING: size {path.stat().st_size:,} != expected {BOUNDARY_SIZE:,}")
    g = gpd.read_file(path).cx[100.3:101.0, 13.45:14.0]  # Bangkok area only
    bkk = g[g.shapeName.isin(BANGKOK_DISTRICTS)].rename(columns={"shapeName": "district_en"})
    assert len(bkk) == 50 and bkk.district_en.is_unique, f"expected 50 districts, got {len(bkk)}"
    return bkk[["district_en", "geometry"]].reset_index(drop=True)


def assign_districts(df: pd.DataFrame, bkk: gpd.GeoDataFrame) -> pd.DataFrame:
    pts = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.longitude, df.latitude), crs="EPSG:4326")
    j = gpd.sjoin(pts, bkk, how="left", predicate="within").drop(columns="index_right")
    assert len(j) == len(df), "a camera matched more than one district"

    pm, bm = j.to_crs(UTM47N), bkk.to_crs(UTM47N)
    dist, other = [], []
    for geom, d in zip(pm.geometry, pm.district_en):
        to_all = bm.distance(geom)
        own = bm.district_en == d
        edge = bm[own].boundary.distance(geom).min() if own.any() else to_all.min()
        dist.append(round(float(edge), 1))
        other.append(bm.loc[to_all[~own].idxmin(), "district_en"])
    j["dist_to_border_m"] = dist
    j["nearest_other_district_en"] = other
    j["near_border"] = j.dist_to_border_m < NEAR_BORDER_M
    return pd.DataFrame(j.drop(columns="geometry"))


def clean_english(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for cid, (loc, det) in FIX.items():
        m = df.camera_id == cid
        assert m.sum() == 1, f"camera_id {cid} not found exactly once"
        if loc is not None:
            df.loc[m, "location_en"] = loc
        if det is not None:
            df.loc[m, "location_detail_en"] = det
    for c in ("location_en", "location_detail_en"):
        df[c] = df[c].str.split().str.join(" ")  # collapse double spaces
    return df


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    s = df.groupby("district_en").agg(
        cameras=("camera_id", "count"),
        images=("image_count", "sum"),
        near_border_cameras=("near_border", "sum"),
        camera_ids=("camera_id", lambda x: " ".join(map(str, sorted(x)))),
    )
    s = s.reindex(BANGKOK_DISTRICTS)  # keep districts with no camera
    cols = ["cameras", "images", "near_border_cameras"]
    s[cols] = s[cols].fillna(0).astype(int)
    s["camera_ids"] = s["camera_ids"].fillna("")
    s = s.rename_axis("district_en").reset_index()
    return s.sort_values(["cameras", "district_en"], ascending=[False, True])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", help="path to cctv_info.csv")
    ap.add_argument("--boundary", default=str(BOUNDARY_PATH), help="geoBoundaries THA ADM2 GeoJSON")
    ap.add_argument("--download", action="store_true", help="download the boundary file if missing")
    ap.add_argument("--outdir", default=str(HERE))
    args = ap.parse_args()

    src = find_input(args.input)
    df = pd.read_csv(src)
    bkk = get_boundaries(Path(args.boundary), args.download)

    out = clean_english(assign_districts(df, bkk))
    summary = summarize(out)

    # checks
    assert out.district_en.notna().all(), f"cameras outside Bangkok: {out[out.district_en.isna()].camera_id.tolist()}"
    en = out[["location_en", "location_detail_en"]]
    assert en.notna().all().all(), "null English location left"
    assert not (en.astype(str) == "0").any().any(), "'0' placeholder left"
    assert not en.apply(lambda s: s.str.contains("connect BMAcctv")).any().any(), "'connect BMAcctv' left"
    assert summary.cameras.sum() == len(df) and summary.images.sum() == df.image_count.sum()

    outdir = Path(args.outdir)
    out.to_csv(outdir / "cctv_info_with_district.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(outdir / "cctv_by_district.csv", index=False, encoding="utf-8-sig")

    print(f"input        : {src}")
    print(f"cameras      : {len(out)} in {int((summary.cameras > 0).sum())} of 50 districts")
    print(f"near border  : {int(out.near_border.sum())} (< {NEAR_BORDER_M} m)")
    print(f"english fixed: {len(FIX)} cameras")
    print(f"written      : {outdir / 'cctv_info_with_district.csv'}")
    print(f"               {outdir / 'cctv_by_district.csv'}")


if __name__ == "__main__":
    main()
