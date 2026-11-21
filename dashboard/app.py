"""Bangkok traffic and green area dashboard (50 districts).

Run from the repo root:
    streamlit run dashboard/app.py
"""
import json
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent.parent
TRAFFIC = ROOT / "scrape/Traffic_Density/Dense/clean"
GREEN = ROOT / "scrape/Green_Area/Park_Green_Area/raw_output/green_area_by_district.csv"
CCTV = ROOT / "dataprep"
BOUNDARY = Path(__file__).resolve().parent / "assets/bkk_districts.json"

WHO_GREEN = 9  # ตร.ม./คน
TIERS = ["ดี", "พอใช้", "เฝ้าระวัง", "วิกฤต"]
TIER_RANGE = {"ดี": "ต่ำกว่า 25", "พอใช้": "25-49", "เฝ้าระวัง": "50-74", "วิกฤต": "75 ขึ้นไป"}
VIEWS = ["ดัชนีรวม", "รถบนถนนหลัก", "พื้นที่สีเขียวต่อคน"]
ALL = "ทั้งหมด 50 เขต"

# Legend classes per map view, worst first. Each: (key, label, test on a district row).
# Index uses the index tiers; traffic and green use fixed cut points so the legend reads in plain numbers.
CLASSES = {
    "ดัชนีรวม": [(t_, f"{t_} ({TIER_RANGE[t_]})", lambda r, t_=t_: r["tier"] == t_) for t_ in reversed(TIERS)],
    "รถบนถนนหลัก": [
        ("t4", "40,000 ขึ้นไป", lambda r: r["count_vehicles_main_road"] >= 40000),
        ("t3", "30,000-39,999", lambda r: 30000 <= r["count_vehicles_main_road"] < 40000),
        ("t2", "20,000-29,999", lambda r: 20000 <= r["count_vehicles_main_road"] < 30000),
        ("t1", "ต่ำกว่า 20,000", lambda r: r["count_vehicles_main_road"] < 20000),
    ],
    "พื้นที่สีเขียวต่อคน": [
        ("g1", "ต่ำกว่า 3", lambda r: r["green_pp"] < 3),
        ("g2", "3-5.9", lambda r: 3 <= r["green_pp"] < 6),
        ("g3", "6-8.9", lambda r: 6 <= r["green_pp"] < 9),
        ("g4", "9 ขึ้นไป (ผ่านเกณฑ์ WHO)", lambda r: r["green_pp"] >= 9),
    ],
}
VIEW_KEY = {"ดัชนีรวม": "hl_index", "รถบนถนนหลัก": "hl_traffic", "พื้นที่สีเขียวต่อคน": "hl_green"}
VIEW_TITLE = {"ดัชนีรวม": "ดัชนีรวม", "รถบนถนนหลัก": "รถบนถนนหลัก (คัน/แยก/วัน)",
              "พื้นที่สีเขียวต่อคน": "พื้นที่สีเขียว (ตร.ม./คน)"}

# Two colour sets. The second avoids red-green pairs (blue/orange, yellow/purple, light/dark blue).
PALETTES = {
    "ปกติ": {
        "tier": {"ดี": "#D3EAD9", "พอใช้": "#F2E2A0", "เฝ้าระวัง": "#EC9A57", "วิกฤต": "#A8322A"},
        "traffic": ("#FDF0E1", "#A8322A"),
        "green": ("#EDF6F0", "#1F5C43"),
    },
    "ตาบอดสี": {
        "tier": {"ดี": "#92C5DE", "พอใช้": "#E8EEF2", "เฝ้าระวัง": "#F4A582", "วิกฤต": "#B2182B"},
        "traffic": ("#FCF0C8", "#3B0F70"),
        "green": ("#EFF3FF", "#08519C"),
    },
}
VEHICLES = {
    "passenger_cars": "รถยนต์นั่ง",
    "vans_pickups": "รถตู้/กระบะ",
    "large_buses": "รถเมล์ใหญ่",
    "small_buses": "รถเมล์เล็ก",
    "trucks": "รถบรรทุก",
    "three_wheelers": "สามล้อ",
}
BANDS = {"morning": "เช้า 7-9 น.", "off_peak": "กลางวัน 9-17 น.", "evening": "เย็น 17-19 น."}

st.set_page_config(page_title="รถกับพื้นที่สีเขียว 50 เขต", layout="wide")
st.markdown(
    """
<style>
.block-container { padding-top: 3.8rem; }
.page-title { font-size: 1.6rem; font-weight: 700; line-height: 1.4; margin: 0 0 .3rem;
  font-family: "Sukhumvit Set", Thonburi, "Noto Sans Thai", "Leelawadee UI", "Source Sans", sans-serif; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin: .4rem 0 1rem; }
.kpi { background: #FFFFFF; border: 1px solid #E3E1DA; border-radius: 10px; padding: 10px 14px; }
.kpi .lb { font-size: .82rem; color: #5E5C55; line-height: 1.35; }
.kpi .lb abbr { text-decoration: none; cursor: help; margin-left: 4px; color: #1F5C43; }
.kpi .v { font-size: 1.55rem; font-weight: 700; line-height: 1.25; margin-top: 2px; }
.kpi .u { font-size: .78rem; color: #5E5C55; }
.legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; font-size: .82rem; color: #45443F; margin: 6px 0 2px; }
.legend .sw { display: inline-block; width: 14px; height: 14px; border-radius: 3px; margin-right: 5px; vertical-align: -2px; border: 1px solid rgba(0,0,0,.12); }
</style>
""",
    unsafe_allow_html=True,
)


# ---------- data ----------
@st.cache_data
def load():
    geo = json.loads(BOUNDARY.read_text(encoding="utf-8"))
    names = pd.DataFrame([f["properties"] for f in geo["features"]])

    dm = pd.read_csv(TRAFFIC / "district_mean.csv", encoding="utf-8-sig")
    green = pd.read_csv(GREEN, encoding="utf-8-sig", thousands=",").rename(columns={
        "เขต": "district",
        "จำนวนประชากร (คน)": "pop",
        "ขนาดพื้นที่สีเขียว (ตร.ม.)": "green_sqm",
        "อัตราพื้นที่สีเขียวต่อประชากร (ตร.ม./คน)": "green_pp",
        "อัตราพื้นที่สวนฯ ที่เข้าถึงได้ต่อประชากร (ตร.ม./คน)": "park_pp",
    })
    cams = pd.read_csv(CCTV / "cctv_by_district.csv", encoding="utf-8-sig")[["district_en", "cameras"]]

    df = (dm.merge(names[["district_code", "district_en"]], on="district_code")
            .merge(green[["district", "pop", "green_sqm", "green_pp", "park_pp"]], on="district", how="left")
            .merge(cams, on="district_en", how="left"))
    df["cameras"] = df["cameras"].fillna(0).astype(int)

    # ดัชนีชั่วคราว: เฉลี่ยเปอร์เซ็นไทล์ของรถถนนหลัก (มาก = แย่) กับพื้นที่สีเขียวต่อคน (น้อย = แย่)
    df["traffic_pct"] = df["count_vehicles_main_road"].rank(pct=True)
    df["green_pct"] = df["green_pp"].rank(pct=True, ascending=False)
    raw = (df["traffic_pct"] + df["green_pct"]) / 2 * 100
    df["index"] = raw.round()
    df["tier"] = pd.cut(raw, [-1, 25, 50, 75, 101], labels=TIERS, right=False).astype(str)
    df["rank"] = df["index"].rank(ascending=False, method="min").astype(int)
    df["few_points"] = df["n_intersections"] < 3

    # rough label position: mean of the largest outer ring
    centre = {}
    for f in geo["features"]:
        g = f["geometry"]
        rings = [p[0] for p in g["coordinates"]] if g["type"] == "MultiPolygon" else [g["coordinates"][0]]
        ring = np.array(max(rings, key=len))
        centre[f["properties"]["district_code"]] = ring.mean(axis=0)
    df["lon"] = df["district_code"].map(lambda c: centre[c][0])
    df["lat"] = df["district_code"].map(lambda c: centre[c][1])

    t = pd.read_csv(TRAFFIC / "t_clean.csv", encoding="utf-8-sig")
    return geo, df, t


def polygons(geo, df):
    """District outlines as a GeoJSON dict, with df's columns copied into each feature's properties.

    Used as GeoJsonLayer data so the tooltip can read the district's numbers.
    """
    attrs = json.loads(df.set_index("district_code").to_json(orient="index", force_ascii=False))
    feats = []
    for f in geo["features"]:
        code = str(f["properties"]["district_code"])
        if code in attrs:
            feats.append({"type": "Feature", "geometry": f["geometry"], "properties": attrs[code]})
    return {"type": "FeatureCollection", "features": feats}


def hex_rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def ramp(values, lo_hex, hi_hex):
    v = (values - values.min()) / (values.max() - values.min())
    lo, hi = np.array(hex_rgb(lo_hex)), np.array(hex_rgb(hi_hex))
    return [[int(c) for c in lo + (hi - lo) * x] for x in v.fillna(0)]


def class_colors(metric, pal):
    """Hex colour per legend class, in CLASSES order."""
    if metric == "ดัชนีรวม":
        return {k: pal["tier"][k] for k, _, _ in CLASSES[metric]}
    lo, hi = pal["traffic"] if metric == "รถบนถนนหลัก" else pal["green"]
    lo, hi = np.array(hex_rgb(lo)), np.array(hex_rgb(hi))
    keys = [k for k, _, _ in CLASSES[metric]]
    if metric == "รถบนถนนหลัก":   # many cars = dark
        steps = [1.0, 0.68, 0.4, 0.15]
    else:                          # much green = dark
        steps = [0.12, 0.38, 0.65, 1.0]
    return {k: "#%02x%02x%02x" % tuple(int(c) for c in lo + (hi - lo) * f) for k, f in zip(keys, steps)}


# ---------- map component ----------
# dashboard/deck_map/index.html: a pydeck map that stays mounted between reruns.
# Clicking a district sends it back to Python (no page reload); see that file for the
# scroll / pinch handling, zoom buttons and labels.
_deck_map = components.declare_component("deck_map", path=str(Path(__file__).resolve().parent / "deck_map"))


def show_deck(deck, height, tooltip, key, labels=(), clickable=False, selected=None,
              min_zoom=8, view_id="", on_change=None):
    for layer in deck.layers:
        if isinstance(layer.data, pd.DataFrame):  # pydeck can't serialise pandas 3 frames
            layer.data = json.loads(layer.data.to_json(orient="records", force_ascii=False))
    return _deck_map(
        spec=deck.to_json(), tooltip=tooltip, height=height, labels=list(labels),
        clickable=clickable, selected=selected, min_zoom=min_zoom, view_id=view_id,
        key=key, on_change=on_change, default=None,
    )


def pick_from_map():
    """Callback: a district was clicked on the main map."""
    v = st.session_state.get("main_map")
    if v and v.get("district") in names:
        st.session_state["district"] = v["district"]


def kpis(items):
    """items: (label, value, unit, help) -> a row of cards whose labels can wrap."""
    cards = []
    for label, value, unit, help_ in items:
        info = f'<abbr title="{help_}">ⓘ</abbr>' if help_ else ""
        cards.append(
            f'<div class="kpi"><div class="lb">{label}{info}</div>'
            f'<div class="v">{value}</div><div class="u">{unit}</div></div>'
        )
    st.markdown(f'<div class="kpis">{"".join(cards)}</div>', unsafe_allow_html=True)


def map_view():
    """Map controller without wheel zoom: deck_map/index.html handles the wheel."""
    return [pdk.View("MapView", controller={"scrollZoom": False, "doubleClickZoom": True})]


geo, df, t = load()
months = t["report_month"].dropna()
names = sorted(df["district"])

# selected district: used by the map tab (outline + label), the compare tab (label) and the district tab,
# so it stays in the sidebar; "ทั้งหมด 50 เขต" means nothing is picked. Kept in the URL for sharing.
if "district" not in st.session_state:
    qp = st.query_params.get("district")
    st.session_state["district"] = qp if qp in names else ALL

# ---------- sidebar ----------
st.sidebar.header("ตัวกรอง")
district = st.sidebar.selectbox(
    "เขต", [ALL] + names, key="district",
    help="เลือกเขตเพื่อดูรายละเอียดในแท็บ 'รายเขต' และเน้นเขตนั้นบนแผนที่ หรือคลิกเขตบนแผนที่ก็ได้",
)
picked = district if district != ALL else None
if picked:
    st.query_params["district"] = picked
elif "district" in st.query_params:
    del st.query_params["district"]
st.sidebar.caption(
    f"ข้อมูลนับรถ {months.min()} ถึง {months.max()} · {df['n_intersections'].sum()} ทางแยก"
)

st.markdown('<div class="page-title" role="heading" aria-level="1">ปริมาณรถกับพื้นที่สีเขียว 50 เขตกรุงเทพฯ</div>', unsafe_allow_html=True)

tab_map, tab_cmp, tab_dist, tab_src = st.tabs(["แผนที่", "เปรียบเทียบ", "รายเขต", "ที่มาข้อมูล"])

n_crit = int((df["tier"] == "วิกฤต").sum())

# ---------- tab 1: map ----------
with tab_map:
    kpis([
        ("เขตที่พื้นที่สีเขียวต่ำกว่าเกณฑ์ WHO", f"{(df['green_pp'] < WHO_GREEN).sum()} / 50", "เกณฑ์ 9 ตร.ม./คน", ""),
        ("พื้นที่สีเขียวต่อคน (มัธยฐาน 50 เขต)", f"{df['green_pp'].median():.1f}", "ตร.ม./คน", ""),
        ("รถบนถนนหลัก (มัธยฐาน 50 เขต)", f"{df['count_vehicles_main_road'].median():,.0f}", "คัน/แยก/วัน", ""),
        ("เขตระดับวิกฤต", f"{n_crit}", "เขต",
         "ดัชนีรวม 75 ขึ้นไป: รถบนถนนหลักมากและพื้นที่สีเขียวต่อคนน้อยเมื่อเทียบกับเขตอื่น "
         "คลิก 'วิกฤต' ในคำอธิบายสีเหนือแผนที่เพื่อดูว่าเป็นเขตไหน"),
    ])

    if hasattr(st, "segmented_control"):
        metric = st.segmented_control("แสดงบนแผนที่", VIEWS, default="ดัชนีรวม", key="view") or "ดัชนีรวม"
    else:
        metric = st.radio("แสดงบนแผนที่", VIEWS, horizontal=True, key="view")
    cvd = st.toggle("สีสำหรับคนตาบอดสี", key="cvd")
    pal = PALETTES["ตาบอดสี" if cvd else "ปกติ"]

    # which legend class each district falls in, for this view
    classes = CLASSES[metric]
    style = df.copy()
    style["cls"] = None
    for k, _, test in classes:
        style.loc[style.apply(test, axis=1), "cls"] = k
    colors = class_colors(metric, pal)
    counts = style["cls"].value_counts()

    # clickable legend: one pill per class; selection kept per view in st.session_state
    hl_key = VIEW_KEY[metric]
    opts = [k for k, _, _ in classes]
    lab = {k: f"{label} · {counts.get(k, 0)} เขต" for k, label, _ in classes}
    # Streamlit drops a widget's state while it is not shown, so keep each view's choice in a store
    store = st.session_state.setdefault("hl_store", {})
    if hl_key not in st.session_state:
        st.session_state[hl_key] = store.get(hl_key, [])
    hl = st.pills(VIEW_TITLE[metric], opts, selection_mode="multi", format_func=lab.get, key=hl_key) or []
    store[hl_key] = list(hl)
    st.caption("คลิกเพื่อเน้นเขตในระดับนั้น คลิกซ้ำเพื่อยกเลิก เลือกได้หลายระดับ")

    # colour dots on the pills, faded pills when something else is selected
    css = "".join(
        f'.st-key-{hl_key} button:nth-of-type({i + 1})::before {{ content: ""; display: inline-block; width: 12px; '
        f'height: 12px; border-radius: 3px; margin-right: 7px; background: {colors[k]}; '
        f'border: 1px solid rgba(0,0,0,.25); flex: none; }}'
        for i, k in enumerate(opts)
    )
    css += (
        f'.st-key-{hl_key} button[aria-pressed="true"] {{ border: 2px solid #1C1C1A !important; '
        f'background: #E6E3DA !important; font-weight: 600; color: #1C1C1A !important; }}'
        f'.st-key-{hl_key}:has(button[aria-pressed="true"]) button[aria-pressed="false"] {{ opacity: .45; }}'
    )
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    on = style["cls"].isin(hl) if hl else pd.Series(True, index=style.index)
    style["fill_rgb"] = [hex_rgb(colors[c]) + ([235] if hl and o else [215] if not hl else [45])
                         for c, o in zip(style["cls"], on)]
    style["line_rgb"] = [[255, 255, 255, 220] if o else [255, 255, 255, 80] for o in on]
    style["main_road_txt"] = style["count_vehicles_main_road"].map("{:,.0f}".format)

    # note: pydeck turns plain strings into JS expressions, so "pixels" units break;
    # use *_min_pixels for widths instead
    layers = [
        pdk.Layer(
            "GeoJsonLayer",
            polygons(geo, style),
            get_fill_color="properties.fill_rgb",
            get_line_color="properties.line_rgb",
            get_line_width=0,
            line_width_min_pixels=1,
            pickable=True,
            auto_highlight=True,
            highlight_color=[0, 0, 0, 40],
        )
    ]
    if hl:
        layers.append(pdk.Layer(
            "GeoJsonLayer", polygons(geo, style[on]), filled=False,
            get_line_color=[40, 40, 40, 255], get_line_width=0, line_width_min_pixels=2,
        ))
    labels = []
    if picked:
        layers.append(pdk.Layer(
            "GeoJsonLayer", polygons(geo, style[style["district"] == picked]), filled=False,
            get_line_color=[20, 20, 20, 255], get_line_width=0, line_width_min_pixels=3,
        ))
        labels.append({"text": picked, "main": True,
                       **df.loc[df["district"] == picked, ["lon", "lat"]].iloc[0].to_dict()})
    if hl and on.sum() <= 15:  # name the highlighted districts unless there are too many
        labels += [{"text": r.district, "lon": r.lon, "lat": r.lat}
                   for r in style[on & (style["district"] != picked)].itertuples()]

    TOOLTIP = {
        "ดัชนีรวม": "<b>{district}</b><br/>ดัชนี {index} ({tier})<br/>"
                    "รถถนนหลัก {main_road_txt} คัน/แยก<br/>สีเขียว {green_pp} ตร.ม./คน",
        "รถบนถนนหลัก": "<b>{district}</b><br/>รถถนนหลัก {main_road_txt} คัน/แยก/วัน<br/>"
                       "สำรวจ {n_intersections} แยก",
        "พื้นที่สีเขียวต่อคน": "<b>{district}</b><br/>สีเขียว {green_pp} ตร.ม./คน<br/>"
                              "สวนที่เข้าถึงได้ {park_pp} ตร.ม./คน",
    }

    show_deck(
        pdk.Deck(
            layers=layers,
            views=map_view(),
            initial_view_state=pdk.ViewState(latitude=13.74, longitude=100.6, zoom=9.6),
            map_style="light",
        ),
        height=600,
        tooltip=TOOLTIP[metric],
        key="main_map",
        labels=labels,
        clickable=True,
        selected=picked,
        on_change=pick_from_map,
    )

    if metric == "ดัชนีรวม":
        st.subheader("เรียงตามดัชนี")
        table = df.sort_values("index", ascending=False)[
            ["rank", "district", "index", "tier", "count_vehicles_main_road", "green_pp", "n_intersections"]
        ].assign(count_vehicles_main_road=lambda d: d["count_vehicles_main_road"].round().astype(int))
        cols = {
            "rank": st.column_config.NumberColumn("#", width="small"),
            "district": st.column_config.TextColumn("เขต", pinned=True),
            "index": st.column_config.ProgressColumn("ดัชนี", min_value=0, max_value=100, format="%d", color=pal["tier"]["วิกฤต"]),
            "tier": "ระดับ",
            "count_vehicles_main_road": st.column_config.NumberColumn("รถถนนหลัก (คัน/แยก/วัน)", format="localized"),
            "green_pp": st.column_config.NumberColumn("สีเขียว (ตร.ม./คน)", format="%.1f"),
            "n_intersections": st.column_config.NumberColumn("จำนวนแยกที่สำรวจ"),
        }
    elif metric == "รถบนถนนหลัก":
        st.subheader("เรียงตามรถบนถนนหลัก")
        table = df.sort_values("count_vehicles_main_road", ascending=False).assign(
            order=lambda d: range(1, len(d) + 1),
            note=lambda d: np.where(d["few_points"], "สำรวจน้อยกว่า 3 แยก", ""),
            count_vehicles_main_road=lambda d: d["count_vehicles_main_road"].round().astype(int),
            count_vehicles_per_road=lambda d: d["count_vehicles_per_road"].round().astype(int),
        )[["order", "district", "count_vehicles_main_road", "count_vehicles_per_road",
           "n_intersections", "n_roads", "note"]]
        cols = {
            "order": st.column_config.NumberColumn("#", width="small"),
            "district": st.column_config.TextColumn("เขต", pinned=True),
            "count_vehicles_main_road": st.column_config.ProgressColumn(
                "รถถนนหลัก (คัน/แยก/วัน)", min_value=0,
                max_value=float(df["count_vehicles_main_road"].max()), format="localized",
                color=pal["traffic"][1]),
            "count_vehicles_per_road": st.column_config.NumberColumn("รถต่อถนน (คัน/วัน)", format="localized"),
            "n_intersections": st.column_config.NumberColumn("จำนวนแยก"),
            "n_roads": st.column_config.NumberColumn("จำนวนถนน"),
            "note": "หมายเหตุ",
        }
    else:
        st.subheader("เรียงตามพื้นที่สีเขียวต่อคน (น้อยไปมาก)")
        table = df.sort_values("green_pp").assign(
            order=lambda d: range(1, len(d) + 1),
            gap=lambda d: d["green_pp"] - WHO_GREEN,
            green_rai=lambda d: (d["green_sqm"] / 1600).round().astype(int),
        )[["order", "district", "green_pp", "gap", "park_pp", "green_rai", "pop"]]
        cols = {
            "order": st.column_config.NumberColumn("#", width="small"),
            "district": st.column_config.TextColumn("เขต", pinned=True),
            "green_pp": st.column_config.ProgressColumn(
                "สีเขียว (ตร.ม./คน)", min_value=0, max_value=float(df["green_pp"].max()), format="%.1f",
                color=pal["green"][1]),
            "gap": st.column_config.NumberColumn("เทียบเกณฑ์ WHO 9", format="%+.1f"),
            "park_pp": st.column_config.NumberColumn("สวนที่เข้าถึงได้ (ตร.ม./คน)", format="%.2f"),
            "green_rai": st.column_config.NumberColumn("พื้นที่สีเขียว (ไร่)", format="localized"),
            "pop": st.column_config.NumberColumn("ประชากร", format="localized"),
        }
    q = st.text_input("ค้นหาเขต", key="table_q", placeholder="พิมพ์ชื่อเขต เช่น บาง, ดินแดง",
                      label_visibility="collapsed", icon=":material/search:")
    if q.strip():
        terms = [w for w in q.replace(",", " ").split() if w]
        table = table[table["district"].apply(lambda d: any(w in d for w in terms))]
    st.caption(f"แสดง {len(table)} จาก 50 เขต · คลิกหัวคอลัมน์เพื่อเรียง คลิกซ้ำเพื่อสลับมากไปน้อย")
    if len(table):
        st.dataframe(table, hide_index=True, height=min(420, 38 + 35 * len(table)), column_config=cols)
    else:
        st.info("ไม่พบเขตที่ค้นหา")

# ---------- tab 2: compare ----------
with tab_cmp:
    st.write(
        "แกนนอนคือปริมาณรถบนถนนหลักเฉลี่ยต่อแยกต่อวัน แกนตั้งคือพื้นที่สีเขียวต่อคน "
        "เส้นแนวนอนคือเกณฑ์ WHO 9 ตร.ม./คน เส้นแนวตั้งคือค่ามัธยฐานของรถ"
    )
    pal = PALETTES["ตาบอดสี" if st.session_state.get("cvd") else "ปกติ"]
    cmp = df.assign(selected=df["district"] == picked)
    base = alt.Chart(cmp)
    dots = base.mark_circle(size=90, opacity=0.9, stroke="#555", strokeWidth=0.5).encode(
        x=alt.X("count_vehicles_main_road:Q", title="รถบนถนนหลัก (คัน/แยก/วัน)"),
        y=alt.Y("green_pp:Q", title="พื้นที่สีเขียว (ตร.ม./คน)", scale=alt.Scale(type="symlog")),
        color=alt.Color(
            "tier:N",
            title="ระดับ",
            scale=alt.Scale(domain=TIERS, range=[pal["tier"][x] for x in TIERS]),
        ),
        tooltip=[
            alt.Tooltip("district:N", title="เขต"),
            alt.Tooltip("count_vehicles_main_road:Q", title="รถถนนหลัก", format=",.0f"),
            alt.Tooltip("green_pp:Q", title="สีเขียว"),
            alt.Tooltip("index:Q", title="ดัชนี"),
        ],
    )
    sel = base.transform_filter("datum.selected").mark_text(dy=-12, fontWeight="bold").encode(
        x="count_vehicles_main_road:Q", y="green_pp:Q", text="district:N"
    )
    who = alt.Chart(pd.DataFrame({"y": [WHO_GREEN]})).mark_rule(strokeDash=[4, 4], color="#666").encode(y="y:Q")
    med = alt.Chart(pd.DataFrame({"x": [df["count_vehicles_main_road"].median()]})).mark_rule(
        strokeDash=[4, 4], color="#666"
    ).encode(x="x:Q")
    st.altair_chart((dots + sel + who + med).properties(height=520), width="stretch")

    hi_traffic = df["count_vehicles_main_road"] > df["count_vehicles_main_road"].median()
    low_green = df["green_pp"] < WHO_GREEN
    st.write(
        f"รถมากกว่ามัธยฐานและสีเขียวต่ำกว่าเกณฑ์: {(hi_traffic & low_green).sum()} เขต · "
        f"รถมากแต่สีเขียวผ่านเกณฑ์: {(hi_traffic & ~low_green).sum()} เขต · "
        f"รถน้อยแต่สีเขียวต่ำกว่าเกณฑ์: {(~hi_traffic & low_green).sum()} เขต"
    )

# ---------- tab 3: one district ----------
with tab_dist:
  if not picked:
    st.info("เลือกเขตจากแถบด้านซ้าย หรือคลิกเขตบนแผนที่ในแท็บ 'แผนที่' เพื่อดูรายละเอียดของเขตนั้น")
  else:
    district = picked
    row = df.set_index("district").loc[district]
    st.subheader(f"เขต{district}")
    if row["few_points"]:
        st.warning(f"เขตนี้มีจุดสำรวจรถแค่ {row['n_intersections']} แยก ค่าเฉลี่ยอาจไม่แทนทั้งเขต")

    diff = row["count_vehicles_main_road"] / df["count_vehicles_main_road"].median() - 1
    kpis([
        ("ดัชนีรวม", f"{row['index']:.0f}", f"อันดับ {row['rank']} จาก 50 · {row['tier']}", ""),
        ("รถบนถนนหลัก", f"{row['count_vehicles_main_road']:,.0f}",
         f"คัน/แยก/วัน · {diff:+.0%} จากมัธยฐาน", ""),
        ("พื้นที่สีเขียวต่อคน", f"{row['green_pp']:.1f}",
         f"ตร.ม./คน · {row['green_pp'] - WHO_GREEN:+.1f} จากเกณฑ์ WHO", ""),
        ("กล้อง CCTV ในเขต", f"{row['cameras']}", "ตัว", ""),
    ])

    td = t[t["district"] == district]
    pts = (
        td.groupby("intersection_key")
        .agg(lat=("latitude", "mean"), lon=("longitude", "mean"), total=("count_vehicles", "sum"),
             roads=("road", "nunique"), month=("report_month", "max"))
        .reset_index()
        .dropna(subset=["lat", "lon"])
    )
    pts["radius"] = np.sqrt(pts["total"]) * 1.2
    pts["name"] = pts["intersection_key"]
    pts["info"] = pts["total"].map("{:,.0f}".format) + " คัน/วัน · " + pts["month"]

    cams = pd.read_csv(CCTV / "cctv_info_with_district.csv", encoding="utf-8-sig")
    cams = cams[cams["district_en"] == row["district_en"]].copy()
    cams["name"] = "กล้อง " + cams["camera_id"].astype(str)
    cams["info"] = cams["location_detail"].fillna("")

    outline = polygons(geo, df[df["district"] == district])
    layers = [
        pdk.Layer("GeoJsonLayer", outline, get_fill_color=[31, 92, 67, 25],
                  get_line_color=[31, 92, 67, 255], get_line_width=0, line_width_min_pixels=2),
        pdk.Layer("ScatterplotLayer", pts, get_position=["lon", "lat"], get_radius="radius",
                  get_fill_color=[168, 50, 42, 170], pickable=True),
        pdk.Layer("ScatterplotLayer", cams, get_position=["longitude", "latitude"], get_radius=1,
                  radius_min_pixels=5, get_fill_color=[30, 90, 200, 230], pickable=True),
    ]
    ctr = pts if len(pts) else cams.rename(columns={"latitude": "lat", "longitude": "lon"})
    left, right = st.columns([3, 2])
    with left:
        st.markdown(
            '<div class="legend"><span><span class="sw" style="background:#A8322A;border-radius:50%"></span>'
            'ทางแยกที่สำรวจ (ขนาดตามจำนวนรถรวมทั้งวัน)</span>'
            '<span><span class="sw" style="background:#1E5AC8;border-radius:50%"></span>กล้อง CCTV</span></div>',
            unsafe_allow_html=True,
        )
        show_deck(
            pdk.Deck(
                layers=layers,
                views=map_view(),
                initial_view_state=pdk.ViewState(latitude=ctr["lat"].mean(), longitude=ctr["lon"].mean(), zoom=12.3),
                map_style="light",
            ),
            height=460,
            tooltip="<b>{name}</b><br/>{info}",
            key="district_map",
            min_zoom=10,
            view_id=district,  # recentre when the district changes
        )

    with right:
        mix = pd.DataFrame({
            "ประเภท": list(VEHICLES.values()),
            "เขตนี้": [row[k] / row["count_vehicles"] for k in VEHICLES],
            "ทั้ง กทม.": [df[k].sum() / df["count_vehicles"].sum() for k in VEHICLES],
        }).melt("ประเภท", var_name="กลุ่ม", value_name="สัดส่วน")
        st.markdown("**สัดส่วนประเภทรถ**")
        st.altair_chart(
            alt.Chart(mix).mark_bar().encode(
                y=alt.Y("ประเภท:N", sort=list(VEHICLES.values()), title=None),
                x=alt.X("สัดส่วน:Q", axis=alt.Axis(format="%"), title=None),
                yOffset="กลุ่ม:N",
                color=alt.Color("กลุ่ม:N", scale=alt.Scale(domain=["เขตนี้", "ทั้ง กทม."], range=["#1F5C43", "#BBB8AE"]), title=None),
                tooltip=["ประเภท", "กลุ่ม", alt.Tooltip("สัดส่วน:Q", format=".1%")],
            ).properties(height=260),
            width="stretch",
        )
        hours = {"morning": 2, "off_peak": 8, "evening": 2}
        band = (td.groupby("time_band")["count_vehicles"].sum() / pd.Series(hours)).reindex(list(BANDS))
        band = pd.DataFrame({"ช่วง": list(BANDS.values()), "คันต่อชั่วโมง": band.values / max(row["n_intersections"], 1)})
        st.markdown("**รถเฉลี่ยต่อชั่วโมงต่อแยก**")
        st.altair_chart(
            alt.Chart(band).mark_bar(color="#1F5C43").encode(
                x=alt.X("ช่วง:N", sort=list(BANDS.values()), title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("คันต่อชั่วโมง:Q", title=None),
                tooltip=["ช่วง", alt.Tooltip("คันต่อชั่วโมง:Q", format=",.0f")],
            ).properties(height=180),
            width="stretch",
        )

    st.markdown("**ทางแยกในเขตนี้**")
    qi = st.text_input("ค้นหาทางแยก", key="int_q", placeholder="พิมพ์ชื่อทางแยก",
                       label_visibility="collapsed", icon=":material/search:")
    ptab = pts.sort_values("total", ascending=False)
    if qi.strip():
        ptab = ptab[ptab["intersection_key"].str.contains(qi.strip(), regex=False)]
    st.caption(f"แสดง {len(ptab)} จาก {len(pts)} แยก · คลิกหัวคอลัมน์เพื่อเรียง")
    st.dataframe(
        ptab[["intersection_key", "total", "roads", "month"]],
        hide_index=True,
        column_config={
            "intersection_key": st.column_config.TextColumn("ทางแยก", pinned=True),
            "total": st.column_config.NumberColumn("รถรวม/วัน", format="localized"),
            "roads": "จำนวนถนน",
            "month": "เดือนที่สำรวจ",
        },
    )

# ---------- tab 4: sources ----------
with tab_src:
    st.markdown(f"""
#### ข้อมูลที่ใช้
- **ปริมาณรถ** สำนักการจราจรและขนส่ง กทม. รายงานนับรถตามทางแยก ({months.min()} ถึง {months.max()})
  ทำความสะอาดแล้วใน `clean/clean_t.ipynb` ใช้การสำรวจล่าสุดของแต่ละแยก
- **พื้นที่สีเขียว** Rocket Media Lab, Bangkok parks 2025 (CC BY 4.0)
- **กล้อง CCTV** รายชื่อกล้อง 100 ตัว จับเขตด้วย `dataprep/assign_district.py`
- **ขอบเขตเขต** ขอบเขตแขวงของ กทม. รวมเป็น 50 เขต

#### วิธีคิดดัชนี (ชั่วคราว)
1. เรียงเขตตามรถบนถนนหลักเฉลี่ยต่อแยก แปลงเป็นเปอร์เซ็นไทล์ (รถมาก = ค่าสูง)
2. เรียงเขตตามพื้นที่สีเขียวต่อคน แปลงเป็นเปอร์เซ็นไทล์ (สีเขียวน้อย = ค่าสูง)
3. ดัชนี = ค่าเฉลี่ยของสองค่า x 100
4. แบ่งระดับ: ดี ต่ำกว่า 25, พอใช้ 25-49, เฝ้าระวัง 50-74, วิกฤต 75 ขึ้นไป

ยังไม่ได้แปลงเป็นปริมาณ CO2 ด้วย emission factor ถ้าทีมตกลงสูตรใหม่ อันดับจะเปลี่ยน

#### ข้อจำกัด
- แต่ละเขตสำรวจไม่กี่แยก บางเขตมีแยกเดียว ({", ".join(df.loc[df['few_points'], 'district'])} มีน้อยกว่า 3 แยก)
- ปีที่สำรวจของแต่ละเขตไม่เท่ากัน
- พิกัดบางแยกเป็นค่าประมาณ (ดู `coord_fixes.csv`)
- กล้อง CCTV มีไม่ครบทุกเขต
""")
    st.download_button(
        "ดาวน์โหลดตารางรายเขต (CSV)",
        df.drop(columns=["traffic_pct", "green_pct", "lon", "lat"]).to_csv(index=False).encode("utf-8-sig"),
        "district_summary.csv",
        "text/csv",
    )
