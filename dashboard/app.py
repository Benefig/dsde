"""Bangkok carbon-green dashboard (50 districts), built on the lakehouse gold tables.

Run from the repo root:
    streamlit run dashboard/app.py
Data: dashboard/lake.py (same .env / LAKE_MODE as the notebooks).
"""
import html
import json
import sys
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
import streamlit.components.v1 as components

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lake  # noqa: E402

BOUNDARY = HERE / "assets/bkk_districts.json"
WHO_GREEN = 9  # ตร.ม./คน
VIEWS = ["ระดับความวิกฤต", "CO2 ต่อคน", "รถบนถนนหลัก", "พื้นที่สีเขียวต่อคน"]
CITY_VIEW = {"lon": 100.6, "lat": 13.74, "zoom": 9.6}

# One severity scale for every view, worst first. The second set avoids red-green pairs.
SEVERITY = {
    "ปกติ": ["#C62828", "#EF6C00", "#F3C969", "#2E7D32"],
    # colour-blind set: different hues AND clearly different lightness (darkest = most severe),
    # so the levels also separate for people who see no colour at all
    "ตาบอดสี": ["#67001F", "#D6604D", "#92C5DE", "#D1E5F0"],
}
SHAPE = {1: "triangle-up", 2: "diamond", 3: "circle", 4: "square"}   # scatter: a shape per level
TIER_SHORT = {1: "วิกฤต", 2: "สูง", 3: "ปานกลาง", 4: "ดี"}
TIER_MEANS = {1: "รถปล่อย CO2 มาก และต้นไม้น้อย", 2: "รถปล่อย CO2 มาก แต่ต้นไม้พอ",
              3: "รถปล่อย CO2 ปานกลาง", 4: "ต้นไม้ดูดซับได้มากกว่าที่รถปล่อย"}
GROUP_NAME = {   # quartile groups, worst first
    "CO2 ต่อคน": ["ปล่อยต่อคนมากที่สุด", "ปล่อยต่อคนมาก", "ปล่อยต่อคนน้อย", "ปล่อยต่อคนน้อยที่สุด"],
    "รถบนถนนหลัก": ["รถมากที่สุด", "รถมาก", "รถน้อย", "รถน้อยที่สุด"],
    "พื้นที่สีเขียวต่อคน": ["สีเขียวน้อยที่สุด", "สีเขียวน้อย", "สีเขียวมาก", "สีเขียวมากที่สุด"],
}
VEH_TH = {"car": "รถยนต์", "pickup": "กระบะ", "van": "รถตู้", "bus": "รถเมล์", "truck": "รถบรรทุก",
          "motorbike": "จักรยานยนต์"}
BANDS = {"morning": "เช้า 7-9 น.", "off_peak": "กลางวัน 9-17 น.", "evening": "เย็น 17-19 น."}
HOURS = {"morning": 2, "off_peak": 8, "evening": 2}
TH_MONTH = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
EXCESS = "CO2 ที่ต้นไม้ดูดซับไม่ทัน"          # = net emission per km2, in plain words
EXCESS_UNIT = "ตัน ต่อ ตร.กม. ต่อปี"


def tier_label(t):
    return TIER_SHORT[int(t)]


def th_month(v):
    """2026-03-01 / '2026-03' -> 'มี.ค. 2569'."""
    d = pd.to_datetime(v, errors="coerce")
    return "" if pd.isna(d) else f"{TH_MONTH[d.month - 1]} {d.year + 543}"


def thai_key(name):
    """Dictionary order for Thai: a leading vowel (เ แ โ ใ ไ) sorts by the consonant after it."""
    out, chars, i = [], list(name), 0
    while i < len(chars):
        if chars[i] in "เแโใไ" and i + 1 < len(chars):
            out += [chars[i + 1], chars[i]]
            i += 2
        else:
            out.append(chars[i])
            i += 1
    swapped = "".join(out)
    consonants = "".join(ch for ch in swapped if "\u0e01" <= ch <= "\u0e2e")   # compare consonants first
    return consonants, swapped


st.set_page_config(page_title="คาร์บอนกับพื้นที่สีเขียว 50 เขต", layout="wide")


@alt.theme.register("greener", enable=True)
def _greener_theme():
    return alt.theme.ThemeConfig({"config": {
        "font": "Sarabun", "view": {"stroke": None},
        "axis": {"labelFont": "Sarabun", "titleFont": "Anuphan", "labelColor": "#555555", "titleColor": "#111111",
                 "titleFontWeight": 500, "titleFontSize": 13, "labelFontSize": 12, "gridColor": "#EEF1EF",
                 "domainColor": "#D5D5D5", "tickColor": "#D5D5D5"},
        "legend": {"labelFont": "Sarabun", "titleFont": "Anuphan"},
        "text": {"font": "Anuphan"}, "background": "#FFFFFF"}})

st.markdown(
    """
<style>
/* ---------- design tokens: look and tones follow greener.bangkok.go.th ----------
   white page, white navbar with a soft shadow, mint hero band, BMA green for accents,
   Anuphan for headings / navigation / buttons, Sarabun for text, black pill buttons, 20px cards */
@import url("https://fonts.googleapis.com/css2?family=Anuphan:wght@400;500;600;700&family=Sarabun:wght@400;500;600;700&display=swap");
:root {
  --green: #00744B; --green-dark: #005A3A; --mint: #73E8A5; --mint-soft: #E6FAEE; --mint-line: #C9F2DA;
  --ink: #111111; --muted: #555555; --line: #E4E8E6; --page: #FFFFFF; --soft: #F5F8F6;
  --radius: 20px; --shadow: 0 4px 18px rgba(17, 17, 17, .06);
  --head: "Anuphan", "Sarabun", "Sukhumvit Set", sans-serif; --body: "Sarabun", "Sukhumvit Set", Thonburi, sans-serif;
  --title-h: 3.6rem; --tabs-h: 3rem;
}
html, body, [data-testid="stAppViewContainer"], [data-testid="stMarkdownContainer"], input, textarea,
[data-baseweb="select"], [data-testid="stCaptionContainer"] { font-family: var(--body); }
[data-testid="stIconMaterial"] { font-family: "Material Symbols Rounded" !important; }
h1, h2, h3, h4, [data-testid="stHeading"] *, button, button p, [role="tab"], [role="tab"] p, label, label p,
.page-title, .hero, .kpi .lb, .kpi .v, .panel h3, .panel .badge, .legend, .footer b {
  font-family: var(--head) !important; }
[data-testid="stHeading"] h2, [data-testid="stHeading"] h3 { color: var(--ink); font-weight: 600; letter-spacing: -.01em; }
[data-testid="stCaptionContainer"], .sub { color: var(--muted); }
[data-testid="stVerticalBlock"] { gap: .75rem; }
.block-container { padding-top: 0; max-width: 1240px; }
[data-testid="stHeader"] { display: none; }   /* empty strip above the navbar */

/* ---------- navbar: row 1 = title, row 2 = tabs with search and colour-blind switch; both stay on top ---------- */
.nav-row { --bleed: 100vmax; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.page-title) {
  position: sticky; top: 0; z-index: 999992; background: #FFFFFF; height: var(--title-h);
  display: flex; align-items: center;
  box-shadow: 0 0 0 100vmax #FFFFFF; clip-path: inset(0 -100vmax); }        /* white bar across the full width */
.page-title { margin: 0; font-size: 1.4rem !important; font-weight: 600; line-height: 1.3; color: var(--green);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; letter-spacing: -.01em; }
.page-title .tag { font-size: .8rem; font-weight: 500; color: var(--ink); background: var(--mint); border-radius: 999px;
  padding: 2px 10px; margin-left: 10px; vertical-align: 3px; }
[data-testid="stTabs"] [role="tablist"] {
  position: sticky; top: var(--title-h); z-index: 999991; background: #FFFFFF; height: var(--tabs-h);
  align-items: center; gap: 1.6rem; border-bottom: 1px solid var(--line);
  box-shadow: 0 0 0 100vmax #FFFFFF, 0 10px 14px -12px rgba(0, 0, 0, .18); clip-path: inset(0 -100vmax -30px); }
[role="tab"] p { font-size: 1rem !important; font-weight: 500; color: var(--ink); }
[role="tab"][aria-selected="true"] p { color: var(--green); font-weight: 600; }
[data-baseweb="tab-highlight"] { background: var(--green) !important; height: 3px !important; border-radius: 3px; }
[data-baseweb="tab-border"] { display: none; }
/* the controls row is drawn on top of the tab bar: it takes no height of its own */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) {
  position: sticky; top: var(--title-h); z-index: 999993; height: var(--tabs-h);
  margin-bottom: calc(-1 * var(--tabs-h) - .75rem); pointer-events: none; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) [data-testid="stColumn"] > * { pointer-events: auto; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) [data-testid="stHorizontalBlock"] { height: var(--tabs-h); align-items: center; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) [data-testid="stCheckbox"] { display: flex; align-items: center; justify-content: flex-end; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) [data-testid="stCheckbox"] label { white-space: nowrap; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) [data-baseweb="select"] > div { min-height: 2.3rem; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) button { min-height: 2.3rem; padding-top: 0; padding-bottom: 0; }
@media (max-width: 640px) {   /* phones: controls get their own row, only the tab bar stays on top */
  [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.page-title),
  [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > :has(.nav-ctl) {
    position: static; height: auto; margin-bottom: 0; clip-path: none; box-shadow: none; }
  [data-testid="stTabs"] [role="tablist"] { top: 0; gap: 1rem; }
  .page-title { white-space: normal; font-size: 1.15rem !important; } }

/* ---------- controls: pill shapes like the site's buttons ---------- */
[data-baseweb="select"] > div { border-radius: 999px !important; background: #FFFFFF !important; border-color: #CFCFCF !important; }
[data-baseweb="select"] > div:hover { border-color: var(--ink) !important; }
[data-testid="stTextInputRootElement"], [data-testid="stTextInputRootElement"] > div { border-radius: 999px !important; background: #FFFFFF; }
[data-testid="stBaseButton-secondary"], [data-testid="stDownloadButton"] button {
  border-radius: 999px !important; border: 1.5px solid var(--ink) !important; background: #FFFFFF !important;
  color: var(--ink) !important; font-weight: 600; }
[data-testid="stBaseButton-secondary"]:hover:not(:disabled), [data-testid="stDownloadButton"] button:hover {
  background: var(--ink) !important; color: #FFFFFF !important; }
[data-testid="stBaseButton-secondary"]:disabled { border-color: #D8D8D8 !important; color: #A8A8A8 !important; }
/* view switch: black pill for the chosen view (the site's main button) */
[data-testid="stButtonGroup"] button { border-radius: 999px !important; font-weight: 500; }
.st-key-view [data-testid="stButtonGroup"] { gap: 6px; flex-wrap: wrap; }
.st-key-view button { border: 1.5px solid var(--ink) !important; background: #FFFFFF !important; color: var(--ink) !important;
  padding: 4px 16px !important; min-height: 2.2rem; }
.st-key-view button[kind="segmented_controlActive"], .st-key-view button[aria-checked="true"],
.st-key-view button[aria-pressed="true"] { background: var(--ink) !important; color: #FFFFFF !important; }
.st-key-view button p, .st-key-view button [data-testid="stMarkdownContainer"] { color: inherit !important; font-weight: 600; }
[data-testid="stCheckbox"] label p { font-weight: 500; }

/* ---------- hero band (mint, like the site's section headers) ---------- */
.hero { background: var(--mint); border-radius: var(--radius); padding: 1.1rem 1.4rem 1.2rem; margin: .4rem 0 .2rem;
  font-size: 1.55rem; font-weight: 500; line-height: 1.45; color: var(--ink); letter-spacing: -.01em; }
.hero b { font-weight: 700; }
.hero .small { display: block; font-family: var(--body); font-size: .95rem; font-weight: 400; margin-top: .25rem; color: #1F3A2D; }
.hero .tip { color: var(--ink); }
.lead { font-size: 1.15rem; margin: .1rem 0 .2rem; }

/* ---------- cards ---------- */
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: .4rem 0 .8rem; }
.kpi { background: #FFFFFF; border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; box-shadow: var(--shadow); }
.kpi .lb { font-size: .85rem; font-weight: 500; color: var(--muted); line-height: 1.35; }
.kpi .v { font-size: 1.7rem; font-weight: 600; line-height: 1.2; margin-top: 4px; color: var(--ink); letter-spacing: -.01em; }
.kpi .u { font-size: .8rem; color: var(--muted); }
.kpis.k6 { grid-template-columns: repeat(3, 1fr); }
@media (min-width: 1100px) { .kpis.k6 { grid-template-columns: repeat(6, 1fr); } }
@media (max-width: 520px) { .kpis.k6 { grid-template-columns: repeat(2, 1fr); } }
.strip { display: flex; flex-wrap: wrap; gap: 6px 22px; padding: 10px 14px; background: #FFFFFF; border: 1px solid var(--line);
  border-radius: var(--radius); margin-bottom: .6rem; font-size: .85rem; color: var(--muted); box-shadow: var(--shadow); }
.strip b { color: var(--ink); font-size: 1.05rem; margin-right: 4px; }
.panel { background: #FFFFFF; border: 1px solid var(--line); border-top: 6px solid var(--c); border-radius: var(--radius);
  padding: 16px 18px; box-shadow: var(--shadow); }
.panel h3 { margin: 0 0 6px; font-size: 1.35rem; font-weight: 600; }
.panel .badge { display: inline-block; padding: 2px 12px; border-radius: 999px; background: var(--c); color: #fff; font-size: .8rem; font-weight: 600; }
.panel .row { display: flex; justify-content: space-between; gap: 8px; padding: 8px 0; border-bottom: 1px solid #EEF1EF; font-size: .9rem; }
.panel .row:last-of-type { border-bottom: 0; }
.panel .row span:last-child { font-weight: 600; text-align: right; }
.panel .cmp { display: block; font-weight: 400; color: var(--muted); font-size: .78rem; }
.panel .todo { margin-top: 10px; font-size: .9rem; background: var(--mint-soft); border-radius: 12px; padding: 8px 12px; }
.panel.how { margin-top: 14px; border-top: 1px solid var(--line); background: var(--soft); box-shadow: none; }
.panel.how h3 { font-size: 1.05rem !important; }
.panel.how .row { font-size: .84rem; border-bottom-color: #E6ECE8; }
.action { background: var(--mint-soft); border-left: 6px solid var(--c); border-radius: 14px; padding: 12px 16px; margin: 0 0 12px; }
/* the map and other custom frames get the same rounded corners */
iframe[title*="deck_map"], iframe[title*="pick_table"] { border-radius: var(--radius); }
[data-testid="stArrowVegaLiteChart"], [data-testid="stVegaLiteChart"] { background: #FFFFFF; border: 1px solid var(--line);
  border-radius: var(--radius); padding: 10px 8px 4px; box-shadow: var(--shadow); }
[data-testid="stDataFrame"] { border-radius: 14px; overflow: hidden; }
[data-testid="stAlert"] { border-radius: 14px; }

/* ---------- small things ---------- */
.tip { position: relative; display: inline-block; margin-left: 4px; color: var(--green); cursor: help; outline: none; }
.tip .box { display: none; position: absolute; left: -8px; top: 1.6em; z-index: 50; width: 260px; padding: 10px 12px;
  background: var(--ink); color: #FFFFFF; border-radius: 12px; font-family: var(--body); font-size: .82rem; line-height: 1.5;
  font-weight: 400; letter-spacing: 0; box-shadow: 0 8px 24px rgba(0,0,0,.2); }
.tip.r .box { left: auto; right: -8px; max-width: 80vw; }
.tip:hover .box, .tip:focus .box { display: block; }
/* legend chips: white pills that wrap */
[class*="st-key-hl_"] [data-testid="stButtonGroup"], [class*="st-key-hl_"] [data-testid="stButtonGroup"] > div { flex-wrap: wrap; gap: 6px; }
[class*="st-key-hl_"] { overflow: visible; }
[class*="st-key-hl_"] button { background: #FFFFFF !important; border: 1px solid #D5D5D5 !important; }
.legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; font-size: .85rem; color: var(--ink); margin: 6px 0 2px; }
.legend .sw { display: inline-block; width: 14px; height: 14px; border-radius: 4px; margin-right: 5px; vertical-align: -2px; border: 1px solid rgba(0,0,0,.12); }
.footer { margin-top: 2.5rem; padding: 1.1rem 0 .6rem; border-top: 1px solid var(--line); color: var(--muted); font-size: .85rem;
  text-align: center; }
.footer b { color: var(--green); font-weight: 600; margin-right: .5rem; }
.footer .dot { margin: 0 .5rem; }
/* Streamlit's empty search result says "No results": show it in Thai */
[data-testid="stSelectboxVirtualDropdown"] [role="option"][style*="display: contents"] > span { font-size: 0; }
[data-testid="stSelectboxVirtualDropdown"] [role="option"][style*="display: contents"] > span::after {
  content: "ไม่พบเขตนี้"; font-size: 14px; }
</style>
""",
    unsafe_allow_html=True,
)


# ---------- data ----------
@st.cache_data(ttl=600, show_spinner="กำลังโหลดข้อมูล")
def load():
    tables = lake.load_tables()
    geo = json.loads(BOUNDARY.read_text(encoding="utf-8"))

    prio = tables["gold.district_priority"].copy()
    bal = tables["gold.district_carbon_balance"]
    traffic = tables["silver.district_traffic_mean"]
    df = (prio.merge(bal[["district_id", "intensity_band", "canopy_below_target", "canopy_to_add_p60_m2"]]
                     .drop_duplicates("district_id"), on="district_id", how="left")
              .merge(traffic[["district_id", "count_vehicles_main_road", "count_vehicles_per_road", "n_intersections",
                              "n_roads", "count_vehicles"]], on="district_id", how="left"))
    df["kg_per_person"] = df["emission_t_year"] * 1000 / df["population"]
    df["district_code"] = df["district_id"].astype(int)
    df["district"] = df["district_name_th"]

    # label position: mean of the largest outer ring
    centre = {}
    for f in geo["features"]:
        g = f["geometry"]
        rings = [p[0] for p in g["coordinates"]] if g["type"] == "MultiPolygon" else [g["coordinates"][0]]
        centre[f["properties"]["district_code"]] = np.array(max(rings, key=len)).mean(axis=0)
    df["lon"] = df["district_code"].map(lambda c: centre[c][0])
    df["lat"] = df["district_code"].map(lambda c: centre[c][1])

    cams = tables["silver.camera_info"].merge(tables["camera_district"], on="camera_id", how="inner")
    df["cameras"] = df["district_id"].map(cams.groupby("district_id").size()).fillna(0).astype(int)
    return geo, df, tables


def polygons(geo, df):
    """District outlines as GeoJSON, with df's columns copied into each feature's properties (for tooltips)."""
    attrs = json.loads(df.set_index("district_code").to_json(orient="index", force_ascii=False))
    feats = [{"type": "Feature", "geometry": f["geometry"], "properties": attrs[str(f["properties"]["district_code"])]}
             for f in geo["features"] if str(f["properties"]["district_code"]) in attrs]
    return {"type": "FeatureCollection", "features": feats}


def hex_rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def severity_classes(metric, df):
    """Per view: (severity 0..3 per district, [(severity, label)] worst first). Traffic and green use equal quartiles."""
    if metric == "ระดับความวิกฤต":
        return df["tier"].astype(int) - 1, [(t - 1, tier_label(t)) for t in (1, 2, 3, 4)]
    if metric == "CO2 ต่อคน":
        v, fmt, worst_high = df["kg_per_person"], "{:,.0f}", True
    elif metric == "รถบนถนนหลัก":
        v, fmt, worst_high = df["count_vehicles_main_road"], "{:,.0f}", True
    else:
        v, fmt, worst_high = df["green_sqm_per_person"], "{:.1f}", False
    q = pd.qcut(v.rank(method="first"), 4, labels=False)          # 0 = lowest quarter
    sev = (3 - q) if worst_high else q
    labels = []
    for s in range(4):
        part = v[sev == s]
        labels.append((s, f"{GROUP_NAME[metric][s]} ({fmt.format(part.min())}-{fmt.format(part.max())})"))
    return sev.astype(int), labels


def tip(text, right=False):
    """ⓘ with a tooltip that also opens on keyboard focus and tap (a native title does not)."""
    return f'<span class="tip{" r" if right else ""}" tabindex="0">ⓘ<span class="box">{html.escape(text)}</span></span>'


def kpis(items):
    cards = "".join(f'<div class="kpi"><div class="lb">{label}{tip(h) if h else ""}</div>'
                    f'<div class="v">{value}</div><div class="u">{unit}</div></div>'
                    for label, value, unit, h in items)
    st.markdown(f'<div class="kpis k{len(items)}">{cards}</div>', unsafe_allow_html=True)


def tons(x):
    return f"{x / 1e6:,.2f} ล้าน" if x >= 1e6 else f"{x:,.0f}"


# ---------- components (dashboard/deck_map, dashboard/pick_table) ----------
# Both stay mounted between reruns and send a clicked district back to Python without a page reload.
_deck_map = components.declare_component("deck_map", path=str(HERE / "deck_map"))
_pick_table = components.declare_component("pick_table", path=str(HERE / "pick_table"))


def show_deck(deck, height, tooltip, key, labels=(), clickable=False, selected=None,
              min_zoom=8, view_id="", focus=None, on_change=None):
    for layer in deck.layers:
        if isinstance(layer.data, pd.DataFrame):  # pydeck can't serialise pandas 3 frames
            layer.data = json.loads(layer.data.to_json(orient="records", force_ascii=False))
    return _deck_map(spec=deck.to_json(), tooltip=tooltip, height=height, labels=list(labels),
                     clickable=clickable, selected=selected, min_zoom=min_zoom, view_id=view_id,
                     focus=focus, key=key, on_change=on_change, default=None)


def map_view():
    """No wheel zoom in deck.gl: deck_map/index.html handles the wheel."""
    return [pdk.View("MapView", controller={"scrollZoom": False, "doubleClickZoom": True})]


def table_markup(rows, cols, sev):
    """<thead>/<tbody> for pick_table. cols: (key, label, kind, fmt), kind text | num | bar."""
    maxes = {k: float(rows[k].max()) or 1.0 for k, _, kind, _ in cols if kind == "bar"}
    head = "".join(f'<th data-i="{i}" class="{kind}">{html.escape(label)}<span class="ar"></span></th>'
                   for i, (k, label, kind, _) in enumerate(cols))
    body = []
    for idx, r in rows.iterrows():
        color = SEV[int(sev.loc[idx])]
        cells = []
        for k, _, kind, fmt in cols:
            v = r[k]
            if kind == "text":
                t = html.escape(str(v))
                cells.append(f'<td class="text" data-v="{t}">{t}</td>')
                continue
            txt = fmt.format(v) if pd.notna(v) else ""
            num = float(v) if pd.notna(v) else -1e18
            if kind == "bar":
                w = max(0.0, min(100.0, (v or 0) / maxes[k] * 100))
                cells.append(f'<td class="bar" data-v="{num}"><div class="b"><div class="t"><div class="f" '
                             f'style="width:{w:.1f}%;background:{color}"></div></div><span>{txt}</span></div></td>')
            else:
                cells.append(f'<td class="num" data-v="{num}">{txt}</td>')
        body.append(f'<tr data-pick="{html.escape(r["district"])}">' + "".join(cells) + "</tr>")
    return f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody>"


# ---------- selection callbacks ----------
def _set_district(name):
    if name in names:
        st.session_state["district"] = name


def pick_from_map():
    v = st.session_state.get("main_map")
    if v:
        _set_district(v.get("district"))


def pick_from_table():
    v = st.session_state.get("district_table")
    if v:
        _set_district(v.get("district"))


def pick_from_chart():
    ev = st.session_state.get("cmp_chart")
    try:
        pts = ev["selection"]["pick"]
    except (KeyError, TypeError):
        return
    if pts:
        _set_district(pts[0].get("district"))


def clear_district():
    st.session_state["district"] = None


def clear_key(key):
    st.session_state[key] = ""


# ---------- load ----------
try:
    geo, df, T = load()
except lake.LakeError as e:
    st.error(f"โหลดข้อมูลไม่ได้: {e}")
    st.markdown("ตรวจไฟล์ `.env` ในโฟลเดอร์ `dsde/` (ดูวิธีตั้งค่าใน `docs/cloud_lakehouse_setup.md`) แล้วกด Rerun")
    st.stop()

names = sorted(df["district"], key=thai_key)
months = pd.to_datetime(T["silver.traffic_count"]["report_month"], errors="coerce").dropna()
period = f"{th_month(months.min())} - {th_month(months.max())}" if len(months) else ""

if "district" not in st.session_state:
    qp = st.query_params.get("district")
    st.session_state["district"] = qp if qp in names else None

emis_total, seq_total = df["emission_t_year"].sum(), df["sequestration_t_year"].sum()

# ---------- navbar: title, district search, colour-blind switch (sticky together with the tab bar) ----------
st.markdown('<div class="page-title" role="heading" aria-level="1">คาร์บอนจากรถกับพื้นที่สีเขียว 50 เขตกรุงเทพฯ</div>',
            unsafe_allow_html=True)
# drawn over the right side of the tab bar (see .nav-ctl in the CSS); the first column is the space the tabs use
c_gap, c_search, c_clear, c_cvd = st.columns([4.2, 2.6, 0.9, 1.5], vertical_alignment="center", gap="small")
c_gap.markdown('<span class="nav-ctl"></span>', unsafe_allow_html=True)
# a selectbox filters its list while you type, so it works as a live search box
district = c_search.selectbox(
    "ค้นหาเขต", names, index=None, key="district", placeholder="ค้นหาเขต เช่น บาง", label_visibility="collapsed",
)
picked = district or None
# always shown (disabled when nothing is picked) so the navbar does not jump
c_clear.button("ล้าง", on_click=clear_district, icon=":material/close:", disabled=not picked, width="stretch",
               help="ล้างเขตที่เลือก กลับไปดูทั้ง 50 เขต")
cvd = c_cvd.toggle("โหมดตาบอดสี", key="cvd")
SEV = SEVERITY["ตาบอดสี" if cvd else "ปกติ"]
if picked:
    st.query_params["district"] = picked
elif "district" in st.query_params:
    del st.query_params["district"]
tab_map, tab_cmp, tab_dist, tab_src = st.tabs(["แผนที่", "เปรียบเทียบ", "รายเขต", "ที่มาข้อมูล"])

# ---------- tab 1: map ----------
with tab_map:
    st.markdown(
        f'<div class="hero">รถในกรุงเทพฯ ปล่อย CO2 <b>{tons(emis_total)} ตันต่อปี</b> '
        f'แต่ต้นไม้ดูดซับได้แค่ <b>{seq_total / emis_total:.1%}</b>'
        + tip(f"ต้องมีต้นไม้มากกว่าตอนนี้ราว {emis_total / seq_total:,.0f} เท่าจึงจะดูดซับได้หมด · "
              "ค่าประมาณจากการนับรถช่วง 7-19 น. และค่า CO2 เฉลี่ยของรถแต่ละประเภท ใช้เทียบระหว่างเขต ไม่ใช่ค่าที่วัดได้จริง "
              "· จำนวนจักรยานยนต์ประมาณจากกล้อง CCTV 100 ตัว · พื้นที่สีเขียวจาก Rocket Media Lab ปี 2568")
        + f'<span class="small">ต้องมีต้นไม้มากกว่าตอนนี้ราว {emis_total / seq_total:,.0f} เท่า จึงจะดูดซับได้ทัน</span>'
        + '</div>', unsafe_allow_html=True)

    if hasattr(st, "segmented_control"):
        metric = st.segmented_control("แสดงบนแผนที่", VIEWS, default=VIEWS[0], key="view",
                                      label_visibility="collapsed") or VIEWS[0]
    else:
        metric = st.radio("แสดงบนแผนที่", VIEWS, horizontal=True, key="view", label_visibility="collapsed")

    style = df.copy()
    style["sev"], classes = severity_classes(metric, style)
    counts = style["sev"].value_counts()
    classes = [(s, label) for s, label in classes if counts.get(s, 0) > 0]   # hide levels with no district

    # clickable legend (one pill per level); choice kept per view, because Streamlit drops
    # a widget's state while it is not shown
    hl_key = {"ระดับความวิกฤต": "hl_tier", "CO2 ต่อคน": "hl_pp", "รถบนถนนหลัก": "hl_traffic",
              "พื้นที่สีเขียวต่อคน": "hl_green"}[metric]
    title = {"ระดับความวิกฤต": "ระดับ (คิดจาก CO2 ต่อพื้นที่ และต้นไม้ปกคลุม)",
             "CO2 ต่อคน": "CO2 จากรถ (กก. ต่อคน ต่อปี)",
             "รถบนถนนหลัก": "รถบนถนนหลัก (คันต่อแยกต่อวัน)",
             "พื้นที่สีเขียวต่อคน": "พื้นที่สีเขียว (ตร.ม. ต่อคน)"}[metric]
    legend_help = {
        "ระดับความวิกฤต": " · ".join(f"{TIER_SHORT[t]}: {TIER_MEANS[t]}" for t in (1, 2, 3, 4))
                          + " · คิดจาก CO2 ต่อพื้นที่ เขตเล็กใจกลางเมืองจึงมีค่าสูง ดูแบบต่อคนได้ที่ปุ่ม 'CO2 ต่อคน'",
        "CO2 ต่อคน": "CO2 จากรถ (กก. ต่อคน ต่อปี) = CO2 ที่รถในเขตปล่อย หารด้วยประชากรในเขต · แบ่ง 50 เขตเป็น 4 กลุ่มเท่ากัน",
        "รถบนถนนหลัก": "รถบนถนนหลัก (คันต่อแยกต่อวัน) · แบ่ง 50 เขตเป็น 4 กลุ่มเท่ากัน",
        "พื้นที่สีเขียวต่อคน": "พื้นที่สีเขียว (ตร.ม. ต่อคน) · แบ่ง 50 เขตเป็น 4 กลุ่มเท่ากัน",
    }[metric] + " · คลิกกลุ่มเพื่อดูเฉพาะกลุ่มนั้น คลิกซ้ำเพื่อยกเลิก"
    store = st.session_state.setdefault("hl_store", {})
    opts = [s for s, _ in classes]
    if hl_key not in st.session_state:
        st.session_state[hl_key] = [s for s in store.get(hl_key, []) if s in opts]
    lab = {s: f"{label} · {counts.get(s, 0)} เขต" for s, label in classes}
    c_leg, c_tip = st.columns([14, 1], vertical_alignment="center")
    hl = c_leg.pills(title, opts, selection_mode="multi", format_func=lab.get, key=hl_key,
                     label_visibility="collapsed") or []
    c_tip.markdown(tip(legend_help, right=True), unsafe_allow_html=True)
    store[hl_key] = list(hl)
    css = "".join(
        f'.st-key-{hl_key} button[data-variant="pills"]:nth-of-type({i + 1})::before {{ content: ""; display: inline-block; '
        f'width: 13px; height: 13px; border-radius: 3px; margin-right: 7px; background: {SEV[s]}; flex: none; }}'
        for i, s in enumerate(opts))
    css += (f'.st-key-{hl_key} button[aria-pressed="true"] {{ border: 2px solid #00744B !important; '
            f'background: #E6FAEE !important; font-weight: 600; color: #111111 !important; }}'
            f'.st-key-{hl_key}:has(button[aria-pressed="true"]) button[aria-pressed="false"] {{ opacity: .45; }}')
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    on = style["sev"].isin(hl) if hl else pd.Series(True, index=style.index)
    style["fill_rgb"] = [hex_rgb(SEV[s]) + ([245] if o else [40])
                         for s, o in zip(style["sev"], on)]
    style["line_rgb"] = [[255, 255, 255, 230] if o else [255, 255, 255, 70] for o in on]
    style["tier_th"] = style["tier"].map(tier_label)
    style["tier_means"] = style["tier"].map(lambda t: TIER_MEANS[int(t)])
    style["traffic_txt"] = style["count_vehicles_main_road"].map("{:,.0f}".format)
    style["int_txt"] = style["intensity_t_km2_year"].map("{:,.0f}".format)
    style["green_txt"] = style["green_sqm_per_person"].map("{:.1f}".format)
    style["pp_txt"] = style["kg_per_person"].map("{:,.0f}".format)
    style["canopy_txt"] = style["canopy_pct"].map("{:.1f}".format)

    # pydeck turns plain strings into JS expressions, so "pixels" units break: use *_min_pixels
    layers = [pdk.Layer(
        "GeoJsonLayer", polygons(geo, style),
        get_fill_color="properties.fill_rgb", get_line_color="properties.line_rgb",
        get_line_width=0, line_width_min_pixels=1, pickable=True, auto_highlight=False,
    )]
    if hl:
        layers.append(pdk.Layer("GeoJsonLayer", polygons(geo, style[on]), filled=False,
                                get_line_color=[40, 40, 40, 255], get_line_width=0, line_width_min_pixels=2))
    if picked:
        layers.append(pdk.Layer("GeoJsonLayer", polygons(geo, style[style["district"] == picked]), filled=False,
                                get_line_color=[20, 20, 20, 255], get_line_width=0, line_width_min_pixels=3))
    # names on the map: the highlighted groups, or the worst group when nothing is highlighted
    named = (style[on] if hl else style[style["sev"] == 0]).sort_values("priority_rank")
    labels = []   # priority order: the selected district first, then by urgency (overlaps are hidden)
    if picked:
        labels.append({"text": picked, "main": True, **df.loc[df["district"] == picked, ["lon", "lat"]].iloc[0].to_dict()})
    labels += [{"text": r.district, "lon": r.lon, "lat": r.lat, "small": True}
               for r in named.itertuples() if r.district != picked]
    focus = ({"id": picked, **df.loc[df["district"] == picked, ["lon", "lat"]].iloc[0].to_dict(), "zoom": 11.2}
             if picked else {"id": "all", **CITY_VIEW})

    tooltip = {
        "ระดับความวิกฤต": "<b>{district}</b><br/>{tier_th}: {tier_means}<br/>"
                          f"{EXCESS} {{int_txt}} {EXCESS_UNIT}<br/>ต้นไม้ปกคลุม {{canopy_txt}}% ของพื้นที่",
        "CO2 ต่อคน": "<b>{district}</b><br/>CO2 จากรถ {pp_txt} กก. ต่อคน ต่อปี<br/>{tier_th}",
        "รถบนถนนหลัก": "<b>{district}</b><br/>รถบนถนนหลัก {traffic_txt} คันต่อแยกต่อวัน<br/>สำรวจ {n_intersections} แยก",
        "พื้นที่สีเขียวต่อคน": "<b>{district}</b><br/>พื้นที่สีเขียว {green_txt} ตร.ม. ต่อคน<br/>"
                              "ต้นไม้ปกคลุม {canopy_txt}% ของพื้นที่",
    }[metric]
    deck = pdk.Deck(layers=layers, views=map_view(), map_style="light",
                    initial_view_state=pdk.ViewState(latitude=CITY_VIEW["lat"], longitude=CITY_VIEW["lon"],
                                                     zoom=CITY_VIEW["zoom"]))

    if picked:
        m_col, p_col = st.columns([3, 2])
    else:
        m_col, p_col = st.container(), None
    with m_col:
        show_deck(deck, height=640, tooltip=tooltip, key="main_map", labels=labels, clickable=True,
                  selected=picked, focus=focus, on_change=pick_from_map)

    if picked:   # summary of the selected district, next to the map
        r = df.set_index("district").loc[picked]
        med = df[["emission_t_year", "intensity_t_km2_year", "canopy_pct", "green_sqm_per_person",
                  "count_vehicles_main_road"]].median()
        em = T["gold.district_vehicle_emission"]
        em = em[em["district_id"] == r["district_id"]].sort_values("co2_t_year", ascending=False)
        top_cls = f'{VEH_TH.get(em.iloc[0]["vehicle_class"], em.iloc[0]["vehicle_class"])} ' \
                  f'({em.iloc[0]["share_of_district"]:.0%} ของ CO2 จากรถ)' if len(em) else "-"
        c = SEV[int(r["tier"]) - 1]

        def row(label, value, cmp):
            return f'<div class="row"><span>{label}</span><span>{value}<span class="cmp">{cmp}</span></span></div>'

        def vs(v, m):
            return "สูงกว่าค่ากลาง กทม." if v > m * 1.05 else "ต่ำกว่าค่ากลาง กทม." if v < m * 0.95 else "ใกล้ค่ากลาง กทม."

        with p_col:
            st.markdown(
                f'<div class="panel" style="--c:{c}"><h3>เขต{html.escape(picked)}</h3>'
                f'<span class="badge">{tier_label(r["tier"])}</span> '
                f'<span style="font-size:.85rem;color:#4F6158">CO2 ต่อพื้นที่สูงเป็นอันดับ {r["priority_rank"]} จาก 50</span>'
                f'<div style="font-size:.85rem;margin:6px 0 4px">{TIER_MEANS[int(r["tier"])]}</div>'
                + row(EXCESS, f'{r["intensity_t_km2_year"]:,.0f}',
                      f'{EXCESS_UNIT} · {vs(r["intensity_t_km2_year"], med["intensity_t_km2_year"])}')
                + row("รถบนถนนหลัก", f'{r["count_vehicles_main_road"]:,.0f}',
                      f'คันต่อแยกต่อวัน · {vs(r["count_vehicles_main_road"], med["count_vehicles_main_road"])}')
                + row("ต้นไม้ปกคลุม", f'{r["canopy_pct"]:.1f}%', "ของพื้นที่ · เป้าหมาย 30%")
                + row("พื้นที่สีเขียว", f'{r["green_sqm_per_person"]:.1f}',
                      f'ตร.ม. ต่อคน · เกณฑ์ WHO 9')
                + row("รถที่ปล่อย CO2 มากที่สุด", top_cls, "")
                + f'<div class="todo"><b>ควรทำ:</b> {html.escape(str(r["action_th"]))}</div></div>',
                unsafe_allow_html=True)
            p67 = float(T["gold.model_parameter"].set_index("name")["value"].get("derived_P67", np.nan))
            p67_txt = f"{p67:,.0f}" if np.isfinite(p67) else "เกณฑ์ P67"
            st.markdown(
                '<div class="panel how" style="--c:#8A8880"><h3 style="font-size:1rem">คิดคะแนนและแบ่งระดับอย่างไร</h3>'
                f'<div class="row"><span>คะแนน</span><span>{EXCESS}<span class="cmp">= CO2 จากรถ − ที่ต้นไม้ดูดซับ แล้วหารด้วยพื้นที่เขต '
                'เรียงจากมากไปน้อยเป็นอันดับ</span></span></div>'
                f'<div class="row"><span>วิกฤต</span><span>มากกว่า {p67_txt} และต้นไม้ปกคลุมไม่ถึง 30%</span></div>'
                f'<div class="row"><span>สูง</span><span>มากกว่า {p67_txt} แต่ต้นไม้ปกคลุมถึง 30%</span></div>'
                f'<div class="row"><span>ปานกลาง</span><span>ไม่เกิน {p67_txt}</span></div>'
                '<div class="row"><span>ดี</span><span>ต้นไม้ดูดซับได้ทัน</span></div></div>',
                unsafe_allow_html=True)

    # table for the current view; bar colour = that row's severity, click a row to pick the district
    if metric == "ระดับความวิกฤต":
        st.subheader("ตาราง 50 เขต เรียงตาม CO2 ต่อพื้นที่")
        table = style.sort_values("priority_rank")
        cols = [("priority_rank", "อันดับ", "num", "{:.0f}"), ("district", "เขต", "text", ""),
                ("intensity_t_km2_year", f"{EXCESS} (ตัน/ตร.กม./ปี)", "bar", "{:,.0f}"),
                ("tier_th", "ระดับ", "text", ""), ("canopy_pct", "ต้นไม้ปกคลุม (%)", "num", "{:.1f}"),
                ("emission_t_year", "รถปล่อย (ตัน/ปี)", "num", "{:,.0f}")]
    elif metric == "CO2 ต่อคน":
        st.subheader("ตาราง 50 เขต เรียงตาม CO2 ต่อคน")
        table = style.sort_values("kg_per_person", ascending=False).assign(
            order=lambda d: range(1, len(d) + 1), level=lambda d: d["sev"].map(lambda v: GROUP_NAME[metric][v]))
        cols = [("order", "อันดับ", "num", "{:.0f}"), ("district", "เขต", "text", ""),
                ("kg_per_person", "CO2 จากรถ (กก. ต่อคน ต่อปี)", "bar", "{:,.0f}"), ("level", "กลุ่ม", "text", ""),
                ("emission_t_year", "รถปล่อย (ตัน/ปี)", "num", "{:,.0f}"), ("population", "ประชากร", "num", "{:,.0f}")]
    elif metric == "รถบนถนนหลัก":
        st.subheader("ตาราง 50 เขต เรียงตามรถบนถนนหลัก")
        table = style.sort_values("count_vehicles_main_road", ascending=False).assign(
            order=lambda d: range(1, len(d) + 1), level=lambda d: d["sev"].map(lambda v: GROUP_NAME[metric][v]))
        cols = [("order", "อันดับ", "num", "{:.0f}"), ("district", "เขต", "text", ""),
                ("count_vehicles_main_road", "รถบนถนนหลัก (คันต่อแยกต่อวัน)", "bar", "{:,.0f}"),
                ("level", "กลุ่ม", "text", ""), ("n_intersections", "จำนวนแยกที่สำรวจ", "num", "{:.0f}")]
    else:
        st.subheader("ตาราง 50 เขต เรียงตามพื้นที่สีเขียวต่อคน (น้อยไปมาก)")
        table = style.sort_values("green_sqm_per_person").assign(
            order=lambda d: range(1, len(d) + 1), gap=lambda d: d["green_sqm_per_person"] - WHO_GREEN,
            level=lambda d: d["sev"].map(lambda v: GROUP_NAME[metric][v]))
        cols = [("order", "อันดับ", "num", "{:.0f}"), ("district", "เขต", "text", ""),
                ("green_sqm_per_person", "พื้นที่สีเขียว (ตร.ม. ต่อคน)", "bar", "{:.1f}"), ("level", "กลุ่ม", "text", ""),
                ("gap", "ขาด/เกินเกณฑ์ WHO", "num", "{:+.1f}"), ("population", "ประชากร", "num", "{:,.0f}")]

    # height grows to fit all 50 rows (the component reports its real height)
    _pick_table(html=table_markup(table, cols, table["sev"]), height=46 + 37 * len(table),
                selected=picked, key="district_table", on_change=pick_from_table, default=None)

# ---------- tab 2: compare (4 equal quarters split at the medians) ----------
# The axes are the two things the level is computed from (CO2 per km2 and tree cover), so a dot's colour
# always agrees with where it sits.
with tab_cmp:
    c = df.assign(selected=df["district"] == picked, tier_th=df["tier"].map(tier_label))
    X, Y = "intensity_t_km2_year", "canopy_pct"
    K = 100.0                                        # symlog constant: CO2 per km2 can be negative (a carbon sink)

    def f(v):
        return np.sign(v) * np.log1p(np.abs(v) / K)

    def f_inv(t):
        return np.sign(t) * K * np.expm1(np.abs(t))

    xm, ym = c[X].median(), c[Y].median()
    d = max(f(c[X].max()) - f(xm), f(xm) - f(c[X].min())) * 1.08      # equal halves in symlog space
    xd = [float(f_inv(f(xm) - d)), float(f_inv(f(xm) + d))]
    ky = max(c[Y].max() / ym, ym / c[Y].min()) * 1.12                    # equal halves on a log axis
    ky *= 1.45                                       # extra band at the top and bottom for the corner labels (no data there)
    yd = [ym / ky, ym * ky]
    hi_x, lo_y = c[X] > xm, c[Y] < ym
    bad_bg, good_bg = ("#FBE9E7", "#E6FAEE") if not cvd else ("#F1E7DF", "#ECECEC")
    quads = pd.DataFrame([
        (xd[0], xm, ym, yd[1], "CO2 ต่ำ · ต้นไม้สูง", (~hi_x & ~lo_y).sum(), good_bg, "left", "top"),
        (xm, xd[1], ym, yd[1], "CO2 สูง · ต้นไม้สูง", (hi_x & ~lo_y).sum(), "#F5F8F6", "right", "top"),
        (xd[0], xm, yd[0], ym, "CO2 ต่ำ · ต้นไม้ต่ำ", (~hi_x & lo_y).sum(), "#F5F8F6", "left", "bottom"),
        (xm, xd[1], yd[0], ym, "CO2 สูง · ต้นไม้ต่ำ", (hi_x & lo_y).sum(), bad_bg, "right", "bottom"),
    ], columns=["x1", "x2", "y1", "y2", "name", "n", "fill", "align", "baseline"])
    quads["label"] = quads["name"] + " (" + quads["n"].astype(str) + ")"
    quads["tx"] = np.where(quads["align"] == "left", quads["x1"], quads["x2"])
    quads["ty"] = np.where(quads["baseline"] == "top", quads["y2"], quads["y1"])

    xs = alt.Scale(domain=xd, type="symlog", constant=K, nice=False, zero=False)
    ys = alt.Scale(domain=yd, type="log", nice=False)
    present = [t for t in (1, 2, 3, 4) if (c["tier"] == t).any()]      # legend = levels that exist, same as the map
    bg = alt.Chart(quads).mark_rect().encode(
        x=alt.X("x1:Q", scale=xs, title=f"{EXCESS} ({EXCESS_UNIT}) · สเกลบีบ",
                axis=alt.Axis(values=[300, 1000, 3000, 10000], format=",.0f")), x2="x2",
        y=alt.Y("y1:Q", scale=ys, title="ต้นไม้ปกคลุม (%) · สเกลลอการิทึม",
                axis=alt.Axis(values=[0.3, 0.5, 1, 2, 3, 5], format=".1f")), y2="y2",
        color=alt.Color("fill:N", scale=None))
    qlab = alt.layer(*[
        alt.Chart(quads.iloc[[i]]).mark_text(fontSize=12, fontWeight="bold", color="#333333",
                                             align=r.align, baseline=r.baseline,
                                             dx=8 if r.align == "left" else -8, dy=8 if r.baseline == "top" else -8)
        .encode(x=alt.X("tx:Q", scale=xs), y=alt.Y("ty:Q", scale=ys), text="label:N")
        for i, r in enumerate(quads.itertuples())])
    pick = alt.selection_point(name="pick", fields=["district"], on="click")
    dots = alt.Chart(c).mark_point(size=120, filled=True, opacity=1, stroke="#333333", strokeWidth=0.7,
                                   cursor="pointer").encode(
        shape=alt.Shape("tier_th:N", title="ระดับ",
                        legend=None, sort=[tier_label(t) for t in present],
                        scale=alt.Scale(domain=[tier_label(t) for t in present],
                                        range=[SHAPE[t] for t in present])),
        x=alt.X(f"{X}:Q", scale=xs), y=alt.Y(f"{Y}:Q", scale=ys),
        color=alt.Color("tier_th:N", title="ระดับ", legend=None, sort=[tier_label(t) for t in present],
                        scale=alt.Scale(domain=[tier_label(t) for t in present], range=[SEV[t - 1] for t in present])),
        tooltip=[alt.Tooltip("district:N", title="เขต"), alt.Tooltip("tier_th:N", title="ระดับ"),
                 alt.Tooltip(f"{X}:Q", title=EXCESS, format=",.0f"),
                 alt.Tooltip(f"{Y}:Q", title="ต้นไม้ปกคลุม %", format=".1f")],
    ).add_params(pick)
    rules = alt.Chart(pd.DataFrame({"x": [xm], "y": [ym]}))
    vx = rules.mark_rule(color="#333333", strokeDash=[4, 4]).encode(x=alt.X("x:Q", scale=xs))
    hy = rules.mark_rule(color="#333333", strokeDash=[4, 4]).encode(y=alt.Y("y:Q", scale=ys))
    sel = alt.Chart(c).transform_filter("datum.selected").mark_text(dy=-14, fontWeight="bold").encode(
        x=alt.X(f"{X}:Q", scale=xs), y=alt.Y(f"{Y}:Q", scale=ys), text="district:N")
    # the level threshold (from gold.model_parameter): right of this line and canopy < 30% = วิกฤต
    par = T["gold.model_parameter"].set_index("name")["value"]
    p67 = float(par.get("derived_P67", np.nan))
    ring = alt.Chart(c).transform_filter("datum.selected").mark_point(
        size=380, filled=False, stroke="#111111", strokeWidth=2.5).encode(
        x=alt.X(f"{X}:Q", scale=xs), y=alt.Y(f"{Y}:Q", scale=ys))
    layers_ = [bg, vx, hy, qlab, dots, ring, sel]
    if np.isfinite(p67):
        thr = alt.Chart(pd.DataFrame({"x": [p67], "y": [yd[1]], "t": ["เกณฑ์วิกฤต"]}))
        layers_ += [thr.mark_rule(color=SEV[0], strokeWidth=1.5).encode(x=alt.X("x:Q", scale=xs)),
                    thr.mark_text(color=SEV[0], align="left", baseline="top", dx=4, dy=26, fontSize=11)
                    .encode(x=alt.X("x:Q", scale=xs), y=alt.Y("y:Q", scale=ys), text="t:N")]
    st.altair_chart(alt.layer(*layers_).properties(height=560), width="stretch", theme=None,
                    on_select=pick_from_chart, selection_mode="pick", key="cmp_chart")
    glyph = {1: "▲", 2: "◆", 3: "●", 4: "■"}
    st.markdown('<div class="legend">' + "".join(
        f'<span><span style="color:{SEV[t - 1]};font-size:1.05rem;margin-right:4px;'
        f'-webkit-text-stroke:.6px #333">{glyph[t]}</span>{tier_label(t)}</span>' for t in present) + "</div>",
        unsafe_allow_html=True)
    st.caption(f"เส้นประ = ค่ากลางของ 50 เขต ({EXCESS} {xm:,.0f} · ต้นไม้ปกคลุม {ym:.1f}%) · "
               f"เส้นแดง = เกณฑ์ระดับวิกฤต ({p67:,.0f}) เขตทางขวาของเส้นเป็นสีแดงเพราะทุกเขตมีต้นไม้ปกคลุมไม่ถึง 30% · "
               "ป้ายมุม = เทียบกับค่ากลาง (ตัวเลขในวงเล็บ = จำนวนเขต) · แกนทั้งสองไม่ใช่สเกลเส้นตรง ระยะห่างจึงไม่เท่ากัน · "
               "คลิกจุดเพื่อเลือกเขต (จุดที่เลือกมีวงดำล้อมรอบ)")

# ---------- tab 3: one district ----------
with tab_dist:
  show = picked or df.sort_values("priority_rank")["district"].iloc[0]
  if not picked:
    st.caption(f"ยังไม่ได้เลือกเขต จึงแสดงเขต{show} (CO2 ต่อพื้นที่สูงที่สุด) · เลือกเขตอื่นได้ที่ช่องค้นหาด้านบน")
  if True:
    row = df.set_index("district").loc[show]
    did = row["district_id"]
    st.subheader(f"เขต{show}")
    st.markdown(f'<div class="action" style="--c:{SEV[int(row["tier"]) - 1]}"><b>ระดับ{tier_label(row["tier"])}</b>: '
                f'{TIER_MEANS[int(row["tier"])]} · CO2 ต่อพื้นที่สูงเป็นอันดับ {row["priority_rank"]} จาก 50<br/>'
                f'ควรทำ: {html.escape(str(row["action_th"]))}</div>', unsafe_allow_html=True)
    kpis([
        ("CO2 ที่รถปล่อย", f"{row['emission_t_year']:,.0f}", "ตันต่อปี", ""),
        (EXCESS, f"{row['intensity_t_km2_year']:,.0f}", EXCESS_UNIT,
         "CO2 ที่รถปล่อย ลบด้วยที่ต้นไม้ดูดซับได้ แล้วหารด้วยพื้นที่เขต"),
        ("ต้นไม้ปกคลุม", f"{row['canopy_pct']:.1f}%", "ของพื้นที่เขต · เป้าหมาย 30%", ""),
        ("พื้นที่สีเขียวต่อคน", f"{row['green_sqm_per_person']:.1f}",
         f"ตร.ม. ต่อคน · {row['green_sqm_per_person'] - WHO_GREEN:+.1f} จากเกณฑ์ WHO", ""),
        ("ต้นไม้ที่ต้องมีเพิ่ม", f"{row['trees_to_plant_p60']:,.0f}", "ต้น · ตัวเลขเปรียบเทียบ ไม่ใช่แผนปลูก",
         "จำนวนต้นที่ทำให้ CO2 ที่ต้นไม้ดูดซับไม่ทัน ลดลงมาอยู่ระดับกลางๆ ของกรุงเทพฯ"
         + (f" เขตนี้ต้องการพื้นที่ปกคลุมเพิ่มเท่ากับ {row['canopy_to_add_p60_pct_of_area']:,.0f}% ของพื้นที่เขต "
            "แปลว่าปลูกอย่างเดียวไม่พอ ต้องลดการปล่อยจากรถด้วย" if not row["planting_alone_feasible"] else "")),
        ("กล้อง CCTV", f"{row['cameras']}", "ตัว", ""),
    ])

    tc = T["silver.traffic_count"]
    td = tc[tc["district_id"] == did]
    pts = (td.groupby("intersection_key")
             .agg(lat=("latitude", "mean"), lon=("longitude", "mean"), total=("count_vehicles", "sum"),
                  roads=("road", "nunique"), month=("report_month", "max"))
             .reset_index().dropna(subset=["lat", "lon"]))
    pts["month_th"] = pts["month"].map(th_month)
    pts["radius"] = np.sqrt(pts["total"]) * 1.2
    pts["name"] = pts["intersection_key"]
    pts["info"] = pts["total"].map("{:,.0f}".format) + " คันต่อวัน · สำรวจ " + pts["month_th"]
    cams = T["silver.camera_info"].merge(T["camera_district"], on="camera_id")
    cams = cams[cams["district_id"] == did].copy()
    cams["name"] = "กล้อง " + cams["camera_id"].astype(str)
    cams["info"] = cams["location_detail"].fillna("").astype(str)
    cams = cams[["name", "info", "latitude", "longitude"]]

    layers = [
        pdk.Layer("GeoJsonLayer", polygons(geo, df[df["district"] == show]), get_fill_color=[31, 92, 67, 25],
                  get_line_color=[31, 92, 67, 255], get_line_width=0, line_width_min_pixels=2),
        pdk.Layer("ScatterplotLayer", pts.drop(columns=["month"]), get_position=["lon", "lat"], get_radius="radius",
                  get_fill_color=[198, 40, 40, 170], pickable=True),
        pdk.Layer("ScatterplotLayer", cams, get_position=["longitude", "latitude"], get_radius=1,
                  radius_min_pixels=5, get_fill_color=[30, 90, 200, 230], pickable=True),
    ]
    ctr = pts if len(pts) else pd.DataFrame({"lat": [row["lat"]], "lon": [row["lon"]]})
    left, right = st.columns([3, 2])
    with left:
        st.markdown('<div class="legend"><span><span class="sw" style="background:#C62828;border-radius:50%"></span>'
                    'ทางแยกที่สำรวจ</span><span><span class="sw" style="background:#1E5AC8;'
                    'border-radius:50%"></span>กล้อง CCTV</span></div>', unsafe_allow_html=True)
        show_deck(
            pdk.Deck(layers=layers, views=map_view(), map_style="light",
                     initial_view_state=pdk.ViewState(latitude=ctr["lat"].mean(), longitude=ctr["lon"].mean(),
                                                      zoom=12.3)),
            height=460, tooltip="<b>{name}</b><br/>{info}", key="district_map", min_zoom=10, view_id=show,
        )
    with right:
        em = T["gold.district_vehicle_emission"]
        em = em[em["district_id"] == did].assign(ประเภท=lambda d: d["vehicle_class"].map(VEH_TH))
        st.markdown("**CO2 แยกตามประเภทรถ (ตันต่อปี)**")
        st.altair_chart(
            alt.Chart(em).mark_bar(color=SEV[0]).encode(
                y=alt.Y("ประเภท:N", sort="-x", title=None), x=alt.X("co2_t_year:Q", title=None),
                tooltip=["ประเภท", alt.Tooltip("co2_t_year:Q", title="ตันต่อปี", format=",.0f"),
                         alt.Tooltip("share_of_district:Q", title="สัดส่วน", format=".1%")],
            ).properties(height=230), width="stretch", theme=None)
        band = (td.groupby("time_band")["count_vehicles"].sum() / pd.Series(HOURS)).reindex(list(BANDS))
        n_int = row["n_intersections"] if pd.notna(row["n_intersections"]) and row["n_intersections"] else 1
        band = pd.DataFrame({"ช่วง": list(BANDS.values()), "คันต่อชั่วโมง": band.values / n_int})
        st.markdown("**รถเฉลี่ยต่อชั่วโมงต่อแยก**")
        st.altair_chart(
            alt.Chart(band).mark_bar(color="#00744B", cornerRadiusTopLeft=6, cornerRadiusTopRight=6).encode(
                x=alt.X("ช่วง:N", sort=list(BANDS.values()), title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("คันต่อชั่วโมง:Q", title=None),
                tooltip=["ช่วง", alt.Tooltip("คันต่อชั่วโมง:Q", format=",.0f")]).properties(height=170),
            width="stretch", theme=None)

    st.markdown("**ทางแยกในเขตนี้**")
    c_q, c_x = st.columns([6, 1], vertical_alignment="bottom")
    qi = c_q.text_input("ค้นหาทางแยก", key="int_q", placeholder="ค้นหาทางแยก", label_visibility="collapsed",
                        icon=":material/search:")
    c_x.button("ล้าง", key="int_q_clear", on_click=clear_key, args=("int_q",), icon=":material/close:",
               width="stretch", disabled=not qi)
    ptab = pts.sort_values("total", ascending=False)
    if qi.strip():
        ptab = ptab[ptab["intersection_key"].str.contains(qi.strip(), regex=False)]
    st.caption(f"{len(ptab)} จาก {len(pts)} แยก")
    if ptab.empty:
        st.info("ไม่พบทางแยกที่ค้นหา")
    else:
      st.dataframe(ptab[["intersection_key", "total", "roads", "month_th"]], hide_index=True, column_config={
        "intersection_key": st.column_config.TextColumn("ทางแยก", pinned=True),
        "total": st.column_config.NumberColumn("รถรวมต่อวัน", format="localized"),
        "roads": "จำนวนถนน", "month_th": "เดือนที่สำรวจ"})

# ---------- tab 4: sources ----------
with tab_src:
    params = T["gold.model_parameter"]
    st.markdown(f"""
#### ข้อมูลมาจากไหน
- **ปริมาณรถ** การนับรถตามทางแยกของสำนักการจราจรและขนส่ง กทม. ({period} แต่ละเขตสำรวจคนละเดือน)
- **พื้นที่สีเขียวและประชากร** Rocket Media Lab, Bangkok parks 2025 (CC BY 4.0) จากสำนักสิ่งแวดล้อม กทม.
- **CO2 ที่รถแต่ละประเภทปล่อย** ฉลาก Eco Sticker, องค์การบริหารจัดการก๊าซเรือนกระจก (อบก.) และ Carbon Independent
- **กล้อง CCTV** กล้องจราจรของ กทม. 100 ตัว

#### คำนวณอย่างไร
1. **CO2 ที่รถปล่อย** = จำนวนรถที่นับได้ × CO2 ของรถแต่ละประเภท คิดเป็นตันต่อปี
2. **CO2 ที่ต้นไม้ดูดซับ** = พื้นที่ต้นไม้ปกคลุม × 0.829 กก. ต่อ ตร.ม. ต่อปี
3. **{EXCESS}** = ที่รถปล่อย ลบที่ต้นไม้ดูดซับ แล้วหารด้วยพื้นที่เขต

#### แบ่งระดับอย่างไร
| ระดับ | ความหมาย | เงื่อนไข |
|---|---|---|
| วิกฤต | {TIER_MEANS[1]} | {EXCESS}ต่อพื้นที่อยู่ในกลุ่ม 1 ใน 3 ที่สูงที่สุด และต้นไม้ปกคลุมไม่ถึง 30% |
| สูง (ตอนนี้ไม่มีเขตใด) | {TIER_MEANS[2]} | {EXCESS}ต่อพื้นที่อยู่ในกลุ่ม 1 ใน 3 ที่สูงที่สุด แต่ต้นไม้ปกคลุมถึง 30% |
| ปานกลาง | {TIER_MEANS[3]} | ยังมี CO2 ที่ดูดซับไม่ทัน แต่ไม่อยู่ในกลุ่มที่สูงที่สุด |
| ดี | {TIER_MEANS[4]} | ต้นไม้ดูดซับได้มากกว่าที่รถปล่อย |

#### ข้อจำกัด
- ตัวเลขเป็นค่าประมาณจากการนับรถช่วงกลางวัน ใช้เทียบกันระหว่างเขต ไม่ใช่ปริมาณ CO2 ที่วัดได้จริง
- ระดับคิด CO2 ต่อพื้นที่ เขตเล็กใจกลางเมืองที่มีรถผ่านมากจึงมีค่าสูง ดูแบบต่อคนได้ที่ปุ่ม 'CO2 ต่อคน' บนแผนที่
- แต่ละเขตสำรวจรถไม่กี่แยก และสำรวจคนละเดือน
- จำนวนจักรยานยนต์ประมาณจากภาพกล้อง CCTV 100 ตัว
""")
    with st.expander("ค่าที่ใช้ในการคำนวณ"):
        st.dataframe(params[["name", "value", "unit", "source"]], hide_index=True, column_config={
            "name": "ค่า", "value": st.column_config.NumberColumn("ตัวเลข", format="%.3f"), "unit": "หน่วย",
            "source": "ที่มา"})
        st.caption("ตารางในระบบ: gold.district_priority, gold.district_carbon_balance, "
                   "gold.district_vehicle_emission, gold.model_parameter, silver.district_traffic_mean, "
                   "silver.traffic_count, silver.camera_info")
    st.download_button("ดาวน์โหลดตารางรายเขต (CSV)",
                       df.drop(columns=["lon", "lat"]).to_csv(index=False).encode("utf-8-sig"),
                       "district_priority.csv", "text/csv")

# ---------- footer ----------
st.markdown(
    f'<div class="footer"><b>คาร์บอนกับพื้นที่สีเขียว 50 เขต</b>นับรถ {period} · {T["silver.traffic_count"]["intersection_key"].nunique()} ทางแยก'
    '<span class="dot">·</span>ค่าประมาณ ใช้เทียบระหว่างเขต</div>', unsafe_allow_html=True)
