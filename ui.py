"""Visual theme + small HTML components for the sleep dashboard."""

from __future__ import annotations

import hashlib
import html
import itertools

import streamlit as st

# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------

BG = "#090B14"
CARD = "rgba(255,255,255,0.045)"
CARD_BORDER = "rgba(255,255,255,0.08)"
TEXT = "#F3F4F8"
MUTED = "#8C92A8"
FAINT = "#5A6078"
ACCENT = "#B9CCFF"

STAGE_COLORS = {
    "Awake": "#E9E6F2",
    "REM": "#8FB6FF",
    "Light": "#4F7BF7",
    "Deep": "#283A9E",
}
CLINICAL_COLORS = {0: "#E9E6F2", 1: "#7FA0FA", 2: "#4F7BF7", 3: "#283A9E", 4: "#8FB6FF"}

RATING_COLORS = {"Optimal": "#9EE6CF", "Good": "#B9CCFF", "Pay attention": "#F4B998"}

_uid = itertools.count()


def _h(s: str) -> str:
    """Collapse whitespace so Markdown never treats HTML as a code block."""
    return " ".join(line.strip() for line in s.splitlines() if line.strip())


def show(markup: str):
    st.markdown(_h(markup), unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Global CSS
# --------------------------------------------------------------------------

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@300;400;500;600;700;800&display=swap');

:root {{ --text:{TEXT}; --muted:{MUTED}; --faint:{FAINT}; --card:{CARD}; --border:{CARD_BORDER}; }}

html, body, .stApp, [class*="css"], .stMarkdown, button, input, select, textarea {{
  font-family: 'Manrope', system-ui, sans-serif !important;
}}

.stApp {{
  background:
    radial-gradient(1200px 600px at 50% -200px, rgba(90,110,220,.28), transparent 70%),
    radial-gradient(900px 500px at 100% 0%, rgba(140,90,200,.14), transparent 70%),
    {BG};
  color: var(--text);
}}

header[data-testid="stHeader"] {{ background: transparent; }}
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ visibility: hidden; height: 0; }}

.block-container {{ max-width: 1120px; padding-top: 1.6rem; padding-bottom: 5rem; }}

h1, h2, h3, h4 {{ color: var(--text) !important; font-weight: 600 !important; letter-spacing: -.01em; }}
p, li, label, span {{ color: inherit; }}

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] {{
  background: linear-gradient(180deg, #0E1120 0%, #0B0D18 100%);
  border-right: 1px solid var(--border);
}}
section[data-testid="stSidebar"] * {{ color: var(--text); }}

/* ---------- tabs as a floating pill nav ---------- */
.stTabs [data-baseweb="tab-list"], .stTabs [role="tablist"] {{
  gap: 4px !important; background: rgba(255,255,255,.05); border: 1px solid var(--border);
  padding: 5px; border-radius: 999px; width: fit-content; margin: 0 auto 1.6rem auto;
  backdrop-filter: blur(14px);
}}
.stTabs [data-baseweb="tab"], .stTabs [role="tab"] {{
  height: 40px !important; padding: 0 22px !important; border-radius: 999px !important;
  background: transparent; margin: 0 !important;
  color: var(--muted); font-weight: 600; transition: all .25s ease;
}}
.stTabs [role="tab"]:hover {{ color: var(--text); background: rgba(255,255,255,.06); }}
.stTabs [aria-selected="true"] {{
  background: linear-gradient(135deg, rgba(185,204,255,.95), rgba(150,170,255,.85)) !important;
  color: #0B0E1A !important; box-shadow: 0 6px 24px rgba(140,160,255,.35);
}}
.stTabs [aria-selected="true"] p {{ color: #0B0E1A !important; }}
.stTabs [role="tab"] p {{ font-size: .95rem; font-weight: 600; }}
.stTabs [role="tab"] {{ display: flex !important; align-items: center; justify-content: center; cursor: pointer; }}
.stTabs [role="tablist"] {{ align-items: center; }}
.stTabs [data-testid="stTabHighlight"], .stTabs [data-testid="stTabBorder"] {{ display: none !important; }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}

/* ---------- inputs ---------- */
div[data-baseweb="select"] > div, .stTextInput input {{
  background: rgba(255,255,255,.05) !important; border: 1px solid var(--border) !important;
  border-radius: 14px !important; color: var(--text) !important;
}}
.stButton > button, .stDownloadButton > button {{
  border-radius: 999px; border: 1px solid var(--border); background: rgba(255,255,255,.06);
  color: var(--text); font-weight: 600; padding: .45rem 1.2rem; transition: all .2s ease;
}}
.stButton > button:hover {{ border-color: {ACCENT}; color: #fff; background: rgba(185,204,255,.12); }}
.stButton > button[kind="primary"] {{ background: {ACCENT}; color: #0B0E1A; border: none; }}

[data-testid="stExpander"] {{
  background: var(--card); border: 1px solid var(--border) !important; border-radius: 20px;
}}
[data-testid="stExpander"] summary:hover {{ color: {ACCENT}; }}

/* pills / segmented controls */
[data-testid="stPills"] button, [data-testid="stSegmentedControl"] button,
div[data-testid="stButtonGroup"] button {{
  border-radius: 999px !important; background: rgba(255,255,255,.05) !important;
  border: 1px solid var(--border) !important; color: var(--muted) !important;
}}
div[data-testid="stButtonGroup"] button[kind$="Active"],
div[data-testid="stButtonGroup"] button[aria-checked="true"] {{
  background: rgba(185,204,255,.18) !important; color: #fff !important; border-color: {ACCENT} !important;
}}

/* plotly chart containers */
[data-testid="stPlotlyChart"] {{
  background: var(--card); border: 1px solid var(--border); border-radius: 24px; padding: 10px 6px 4px 6px;
}}

/* ---------- custom components ---------- */
.o-fade {{ animation: oFade .7s cubic-bezier(.2,.8,.2,1) both; }}
@keyframes oFade {{ from {{ opacity:0; transform: translateY(10px); }} to {{ opacity:1; transform:none; }} }}

.o-eyebrow {{ color: var(--muted); font-size: .78rem; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; }}
.o-title {{ font-size: 2.1rem; font-weight: 700; letter-spacing: -.02em; margin: .1rem 0 .2rem 0; color: var(--text); }}
.o-sub {{ color: var(--muted); font-size: 1rem; }}
.o-section {{ margin: 2.2rem 0 .9rem 0; display:flex; align-items:baseline; justify-content:space-between; }}
.o-section .h {{ margin:0; font-size: 1.3rem; font-weight: 700; color: var(--text); letter-spacing: -.01em; }}
.o-section span {{ color: var(--muted); font-size:.88rem; }}

.o-card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 24px;
  padding: 22px 24px; transition: transform .25s ease, border-color .25s ease, background .25s ease;
}}
.o-card:hover {{ transform: translateY(-2px); border-color: rgba(185,204,255,.28); background: rgba(255,255,255,.06); }}

.o-rings {{ display:flex; gap: 18px; justify-content: center; flex-wrap: wrap; }}
.o-ring {{ text-align:center; padding: 22px 18px 18px; flex: 1 1 220px; max-width: 320px; cursor: default; }}
.o-ring svg {{ overflow: visible; }}
.o-ring .arc {{ filter: drop-shadow(0 0 8px rgba(185,204,255,.35)); }}
.o-ring:hover .arc {{ filter: drop-shadow(0 0 14px rgba(185,204,255,.7)); }}
.o-ring .val {{ font-size: 2.6rem; font-weight: 700; fill: var(--text); letter-spacing:-.03em; }}
.o-ring .unit {{ font-size: .8rem; fill: var(--muted); font-weight:600; }}
.o-ring .name {{ margin-top: 10px; font-weight: 700; font-size: 1.02rem; color: var(--text); }}
.o-ring .tag {{ font-size: .82rem; font-weight: 600; margin-top: 2px; }}

.o-contrib {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 6px 36px; }}
.o-crow {{ padding: 12px 2px; border-bottom: 1px solid rgba(255,255,255,.06); }}
.o-crow .top {{ display:flex; justify-content: space-between; font-size: .95rem; }}
.o-crow .top b {{ font-weight: 600; color: var(--text); }}
.o-crow .top span {{ color: var(--muted); font-weight: 500; }}
.o-track {{ height: 6px; background: rgba(255,255,255,.08); border-radius: 99px; margin-top: 9px; overflow:hidden; }}
.o-fill {{ height: 100%; border-radius: 99px; animation: oGrow 1.4s cubic-bezier(.2,.8,.2,1) both; transform-origin:left; }}
@keyframes oGrow {{ from {{ transform: scaleX(0); }} to {{ transform: scaleX(1); }} }}

.o-tiles {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 14px; }}
.o-tile .lab {{ color: var(--muted); font-size: .82rem; font-weight: 600; }}
.o-tile .num {{ font-size: 1.75rem; font-weight: 700; letter-spacing: -.02em; margin-top: 4px; color: var(--text); }}
.o-tile .num small {{ font-size: .95rem; color: var(--muted); font-weight: 600; margin-left: 2px; }}
.o-tile .hint {{ color: var(--faint); font-size: .8rem; margin-top: 2px; }}

.o-stage {{ display:flex; align-items:center; gap: 14px; padding: 11px 0; border-bottom: 1px solid rgba(255,255,255,.06); }}
.o-stage .dot {{ width: 12px; height: 12px; border-radius: 4px; flex: none; }}
.o-stage .nm {{ width: 70px; font-weight: 600; color: var(--text); }}
.o-stage .bar {{ flex: 1; height: 8px; background: rgba(255,255,255,.06); border-radius: 99px; overflow: hidden; }}
.o-stage .bar div {{ height: 100%; border-radius: 99px; animation: oGrow 1.2s cubic-bezier(.2,.8,.2,1) both; transform-origin:left; }}
.o-stage .dur {{ width: 70px; text-align: right; font-weight: 600; color: var(--text); }}
.o-stage .pc {{ width: 44px; text-align: right; color: var(--muted); font-size: .88rem; }}

.o-banner {{
  border-radius: 20px; padding: 14px 18px; border: 1px solid rgba(185,204,255,.25);
  background: linear-gradient(90deg, rgba(120,140,255,.14), rgba(160,120,255,.08)); color: var(--text); font-size: .92rem;
}}
.o-insight {{ display:flex; gap: 14px; align-items:flex-start; }}
.o-insight .ic {{ font-size: 1.3rem; line-height: 1.3; }}
.o-insight p {{ margin: 0; color: #CDD2E4; line-height: 1.55; }}
.o-insight b {{ color: var(--text); }}

.o-legend {{ display:flex; gap: 18px; flex-wrap: wrap; color: var(--muted); font-size: .85rem; margin: 4px 0 6px 4px; }}
.o-legend i {{ display:inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }}

/* greeting */
.o-hello {{ margin: .2rem 0 1.4rem 0; }}
.o-hello .hi {{ font-size: 2.6rem; font-weight: 800; letter-spacing: -.03em; color: var(--text); line-height: 1.1;
  background: linear-gradient(90deg, #FFFFFF, #B9CCFF 60%, #C9B5FF); -webkit-background-clip: text;
  background-clip: text; -webkit-text-fill-color: transparent; }}
.o-hello .msg {{ color: var(--muted); font-size: 1.05rem; margin-top: .35rem; }}

/* inline explanations */
.o-note {{ color: #B5BBD0; font-size: .92rem; line-height: 1.6; margin: -.35rem 0 .9rem 0; max-width: 820px; }}
.o-note b {{ color: var(--text); font-weight: 600; }}
.o-ring .desc {{ color: var(--faint); font-size: .82rem; line-height: 1.45; margin-top: 8px; }}
.o-crow .desc {{ color: var(--faint); font-size: .82rem; line-height: 1.45; margin-top: 7px; }}
.o-tile .hint {{ line-height: 1.4; }}

/* comparison table */
.o-ctable {{ width: 100%; border-collapse: collapse; }}
.o-ctable th {{ text-align: left; color: var(--muted); font-size: .78rem; font-weight: 600; letter-spacing: .08em;
  text-transform: uppercase; padding: 0 10px 10px 0; }}
.o-ctable td {{ padding: 12px 10px 12px 0; border-top: 1px solid rgba(255,255,255,.06); vertical-align: top; }}
.o-ctable td.m b {{ color: var(--text); font-weight: 600; }}
.o-ctable td.m div {{ color: var(--faint); font-size: .8rem; line-height: 1.4; margin-top: 3px; max-width: 360px; }}
.o-ctable td.v {{ color: var(--text); font-weight: 600; white-space: nowrap; }}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Components
# --------------------------------------------------------------------------

def header(eyebrow: str, title: str, sub: str = ""):
    show(f"""
    <div class="o-fade">
      <div class="o-eyebrow">{html.escape(eyebrow)}</div>
      <div class="o-title">{html.escape(title)}</div>
      <div class="o-sub">{html.escape(sub)}</div>
    </div>""")


def greeting(name: str, message: str = ""):
    show(f"""
    <div class="o-hello o-fade">
      <div class="hi">Hi, {html.escape(name)}</div>
      <div class="msg">{html.escape(message)}</div>
    </div>""")


def note(markup: str):
    """A short plain-language explanation shown right under a section."""
    show(f'<div class="o-note o-fade">{markup}</div>')


def section(title: str, aside: str = ""):
    show(f'<div class="o-section"><div class="h">{html.escape(title)}</div><span>{html.escape(aside)}</span></div>')


def ring_svg(value: float, display: str, unit: str = "", size: int = 168,
             stroke: int = 11, colors=("#DCE5FF", "#8FA6FF")) -> str:
    uid = next(_uid)
    r = (size - stroke) / 2 - 4
    c = 2 * 3.14159265 * r
    frac = max(0.0, min(1.0, value / 100))
    off = c * (1 - frac)
    cx = size / 2
    # The keyframes are named after the target, so when a new night changes the
    # ring's value the animation name changes too and the browser replays it.
    # (An SVG <animate> tag only plays once per page load and then stays stuck
    # on the first night's value.)
    anim = "ring" + hashlib.md5(f"{size}-{c:.2f}-{off:.2f}".encode()).hexdigest()[:10]
    return f"""
    <style>@keyframes {anim} {{ from {{ stroke-dashoffset: {c:.2f}; }} to {{ stroke-dashoffset: {off:.2f}; }} }}</style>
    <svg width="{size}" height="{size}" viewBox="0 0 {size} {size}">
      <defs>
        <linearGradient id="g{uid}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="{colors[0]}"/>
          <stop offset="100%" stop-color="{colors[1]}"/>
        </linearGradient>
      </defs>
      <circle cx="{cx}" cy="{cx}" r="{r}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="{stroke}"/>
      <circle class="arc" cx="{cx}" cy="{cx}" r="{r}" fill="none" stroke="url(#g{uid})"
        stroke-width="{stroke}" stroke-linecap="round"
        stroke-dasharray="{c:.2f}" stroke-dashoffset="{off:.2f}"
        style="animation: {anim} 1.6s cubic-bezier(.2,.8,.2,1) both"
        transform="rotate(-90 {cx} {cx})"/>
      <text x="50%" y="{cx + 10}" text-anchor="middle" class="val">{html.escape(display)}</text>
      <text x="50%" y="{cx + 32}" text-anchor="middle" class="unit">{html.escape(unit)}</text>
    </svg>"""


def rings(items):
    """items: list of dicts with value, display, unit, name, tag, colors, desc."""
    parts = []
    for i, it in enumerate(items):
        tag = it.get("tag", "")
        tag_color = RATING_COLORS.get(tag, MUTED)
        parts.append(f"""
        <div class="o-card o-ring o-fade" style="animation-delay:{i * .08}s" title="{html.escape(it.get('tip', ''))}">
          {ring_svg(it['value'], it['display'], it.get('unit', ''), colors=it.get('colors', ('#DCE5FF', '#8FA6FF')))}
          <div class="name">{html.escape(it['name'])}</div>
          <div class="tag" style="color:{tag_color}">{html.escape(tag)}</div>
          {f'<div class="desc">{it["desc"]}</div>' if it.get("desc") else ""}
        </div>""")
    show(f'<div class="o-rings">{"".join(parts)}</div>')


def contributors(contribs: dict, rating_fn, descriptions: dict | None = None):
    descriptions = descriptions or {}
    rows = []
    for i, (name, (score, value)) in enumerate(contribs.items()):
        r = rating_fn(score)
        col = RATING_COLORS[r]
        rows.append(f"""
        <div class="o-crow" title="{html.escape(name)}: {score:.0f}/100 · {r}">
          <div class="top"><b>{html.escape(name)}</b><span>{html.escape(value)} · <span style="color:{col}">{r}</span></span></div>
          <div class="o-track"><div class="o-fill" style="width:{score:.0f}%;
            background:linear-gradient(90deg,{col}88,{col}); animation-delay:{i * .07}s"></div></div>
          {f'<div class="desc">{descriptions[name]}</div>' if name in descriptions else ""}
        </div>""")
    show(f'<div class="o-card o-fade"><div class="o-contrib">{"".join(rows)}</div></div>')


def tiles(items):
    """items: list of (label, value, unit, hint)."""
    parts = []
    for i, (lab, val, unit, hint) in enumerate(items):
        parts.append(f"""
        <div class="o-card o-tile o-fade" style="animation-delay:{i * .05}s">
          <div class="lab">{html.escape(lab)}</div>
          <div class="num">{html.escape(str(val))}<small>{html.escape(unit)}</small></div>
          <div class="hint">{html.escape(hint)}</div>
        </div>""")
    show(f'<div class="o-tiles">{"".join(parts)}</div>')


def stage_breakdown(minutes: dict, total: float, order=("Awake", "REM", "Light", "Deep")):
    rows = []
    biggest = max(minutes[g] for g in order) or 1
    for i, g in enumerate(order):
        m = minutes[g]
        pct = m / total * 100 if total else 0
        rows.append(f"""
        <div class="o-stage">
          <div class="dot" style="background:{STAGE_COLORS[g]}"></div>
          <div class="nm">{g}</div>
          <div class="bar"><div style="width:{m / biggest * 100:.1f}%;background:{STAGE_COLORS[g]};animation-delay:{i * .08}s"></div></div>
          <div class="dur">{fmt_dur(m)}</div>
          <div class="pc">{pct:.0f}%</div>
        </div>""")
    show(f'<div class="o-card o-fade">{"".join(rows)}</div>')


def legend(order=("Awake", "REM", "Light", "Deep")):
    show('<div class="o-legend">' + "".join(
        f'<span><i style="background:{STAGE_COLORS[g]}"></i>{g}</span>' for g in order) + "</div>")


def insight(icon: str, markup: str):
    show(f'<div class="o-card o-insight o-fade"><div class="ic">{icon}</div><p>{markup}</p></div>')


def banner(markup: str):
    show(f'<div class="o-banner o-fade">{markup}</div>')


def fmt_dur(minutes: float) -> str:
    minutes = int(round(minutes))
    h, m = divmod(minutes, 60)
    return f"{h}h {m}m" if h else f"{m}m"


# --------------------------------------------------------------------------
# Interactive charts
# --------------------------------------------------------------------------

CHART_CONFIG = {
    "displaylogo": False,
    "scrollZoom": False,
    "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines"],
    "toImageButtonOptions": {"format": "png", "filename": "sleep-chart", "scale": 2},
}


def chart(fig, key, **kw):
    """Render a Plotly figure with hover, zoom, pan, reset and PNG download."""
    return st.plotly_chart(fig, width="stretch", config=CHART_CONFIG, key=key, **kw)


# --------------------------------------------------------------------------
# Plotly base layout
# --------------------------------------------------------------------------

def plot_layout(**kw):
    base = dict(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Manrope, system-ui, sans-serif", color=MUTED, size=12),
        margin=dict(l=12, r=12, t=16, b=10),
        hoverlabel=dict(bgcolor="#161A2C", bordercolor="rgba(185,204,255,.4)",
                        font=dict(family="Manrope", color=TEXT, size=13)),
        xaxis=dict(showgrid=False, zeroline=False, linecolor="rgba(255,255,255,.08)",
                   tickfont=dict(color=MUTED, size=12), title_font=dict(color=MUTED)),
        yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,.06)", zeroline=False,
                   tickfont=dict(color=MUTED, size=12), title_font=dict(color=MUTED)),
        showlegend=False,
        modebar=dict(bgcolor="rgba(0,0,0,0)", color=MUTED, activecolor=ACCENT),
        legend=dict(itemclick="toggle", itemdoubleclick="toggleothers"),
    )
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return base
