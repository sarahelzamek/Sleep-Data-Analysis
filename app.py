"""
Sleep EEG Analysis Dashboard — a calm, ring-based sleep tracker interface
built on top of the Sleep-EDF analysis in analysis.py.

Run with:   streamlit run app.py
"""

import json
import os

import numpy as np
import plotly.graph_objects as go
import streamlit as st

_trapz = getattr(np, "trapezoid", None) or np.trapz

import ui
from analysis import validate_files
from sleep_core import (BANDS, CLINICAL_LABELS, CODE_TO_GROUP, EPOCH_SEC,
                        GROUPS, clock, demo_nights, discover_subjects,
                        eeg_features, load_night_from_hypnogram, rating,
                        segments)

st.set_page_config(page_title="Sleep EEG Dashboard", page_icon="🌙",
                   layout="wide", initial_sidebar_state="collapsed")
ui.inject_css()

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SUBJECT_DB = os.path.join(APP_DIR, "subjects.json")
UPLOAD_DIR = os.path.join(APP_DIR, "data", "custom_subjects")

DEFAULT_FOLDERS = [
    os.environ.get("SLEEP_EDF_DIR", ""),
    os.path.join(APP_DIR, "sleep-edf-database-expanded-1.0.0", "sleep-cassette"),
    r"C:\Users\cierr\Documents\BME_PYTH\sleep_final"
    r"\sleep-edf-database-expanded-1.0.0\sleep-cassette",
]


def load_custom_subjects():
    if not os.path.exists(SUBJECT_DB):
        return {}
    try:
        with open(SUBJECT_DB) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


# --------------------------------------------------------------------------
# Cached loaders
# --------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def cached_night(key, psg, hyp):
    return load_night_from_hypnogram(key, psg, hyp)


@st.cache_data(show_spinner=False)
def cached_demo():
    return demo_nights()


@st.cache_data(show_spinner=False)
def cached_eeg(_night, key):
    return eeg_features(_night)


# --------------------------------------------------------------------------
# Sidebar: data source + add a night
# --------------------------------------------------------------------------

with st.sidebar:
    st.markdown("### 🌙 Data")
    guess = next((f for f in DEFAULT_FOLDERS if f and os.path.isdir(f)), "")
    folder = st.text_input("Sleep-EDF folder", value=guess,
                           help="Folder containing *-PSG.edf and *-Hypnogram.edf files. "
                                "You can also set the SLEEP_EDF_DIR environment variable.")
    subjects = discover_subjects(folder)
    subjects.update({k: v for k, v in load_custom_subjects().items()
                     if os.path.exists(v.get("hyp", ""))})

    use_demo = st.toggle("Use demo nights", value=not subjects,
                         help="Synthetic nights so you can explore the interface without the dataset.")
    if not subjects:
        st.caption("No PSG/Hypnogram pairs found — showing demo data.")
    else:
        st.caption(f"Found **{len(subjects)}** recording(s).")

    with st.expander("➕ Add a night"):
        name = st.text_input("Subject name")
        up_psg = st.file_uploader("Polysomnography (PSG) .edf", type=["edf"], key="upload_psg")
        up_hyp = st.file_uploader("Hypnogram .edf", type=["edf"], key="upload_hyp")
        if st.button("Add night", type="primary", width="stretch"):
            if not (name and up_psg and up_hyp):
                st.warning("Add a name and both files.")
            else:
                os.makedirs(UPLOAD_DIR, exist_ok=True)
                psg_path = os.path.join(UPLOAD_DIR, f"{name}-PSG.edf")
                hyp_path = os.path.join(UPLOAD_DIR, f"{name}-Hypnogram.edf")
                with open(psg_path, "wb") as f:
                    f.write(up_psg.getbuffer())
                with open(hyp_path, "wb") as f:
                    f.write(up_hyp.getbuffer())
                if not validate_files(psg_path, hyp_path):
                    st.error("Those files could not be read as EDF.")
                else:
                    db = load_custom_subjects()
                    db[name] = {"psg": psg_path, "hyp": hyp_path}
                    with open(SUBJECT_DB, "w") as f:
                        json.dump(db, f, indent=2)
                    st.success(f"{name} added.")
                    st.rerun()

# --------------------------------------------------------------------------
# Build the list of nights
# --------------------------------------------------------------------------

nights = []
if use_demo or not subjects:
    nights = cached_demo()
else:
    failed = []
    with st.spinner("Reading hypnograms…"):
        for key in sorted(subjects):
            try:
                nights.append(cached_night(key, subjects[key]["psg"], subjects[key]["hyp"]))
            except Exception:
                failed.append(key)
    if failed:
        st.sidebar.warning(f"Skipped unreadable: {', '.join(failed)}")
    if not nights:
        nights = cached_demo()

by_key = {n.key: n for n in nights}
keys = [n.key for n in nights]

if st.session_state.get("night") not in by_key:
    st.session_state.night = keys[-1]
if "pending_night" in st.session_state:
    st.session_state.night = st.session_state.pop("pending_night")


def step(delta):
    i = keys.index(st.session_state.night)
    st.session_state.night = keys[(i + delta) % len(keys)]


# --------------------------------------------------------------------------
# Top bar: night picker
# --------------------------------------------------------------------------

c_prev, c_sel, c_next = st.columns([1, 6, 1], vertical_alignment="center")
c_prev.button("←", on_click=step, args=(-1,), width="stretch", help="Previous night")
c_sel.selectbox("Night", keys, key="night", format_func=lambda k: by_key[k].label,
                label_visibility="collapsed")
c_next.button("→", on_click=step, args=(1,), width="stretch", help="Next night")

night = by_key[st.session_state.night]
m = night.metrics
if night.demo:
    ui.banner("✨ <b>Demo mode</b> — these nights are synthetic. Point the sidebar at a "
              "Sleep-EDF folder (or upload a PSG + Hypnogram) to see real recordings.")


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

LANES = ["Awake", "REM", "Light", "Deep"]
CLIN_LANES = ["Wake", "REM", "N1", "N2", "N3"]


def hypnogram_fig(n, clinical=False, height=300, pad_epochs=20, show_line=True):
    mm = n.metrics
    a = max(0, mm["first_epoch"] - pad_epochs)
    b = min(len(n.hyp), mm["last_epoch"] + 1 + pad_epochs)
    fig = go.Figure()

    if clinical:
        runs, cur, s = [], int(n.hyp[a]), a
        for i in range(a + 1, b):
            if int(n.hyp[i]) != cur:
                runs.append((cur, s, i))
                cur, s = int(n.hyp[i]), i
        runs.append((cur, s, b))
        lanes, label_of = CLIN_LANES, (lambda c: CLINICAL_LABELS[c])
        color_of = lambda c: ui.CLINICAL_COLORS[c]
        groups = [0, 4, 1, 2, 3]
    else:
        runs = segments(n.hyp, a, b)
        lanes, label_of = LANES, (lambda g: g)
        color_of = lambda g: ui.STAGE_COLORS[g]
        groups = LANES

    # connector line
    if show_line:
        xs, ys = [], []
        for g, s, e in runs:
            xs += [n.epoch_time(s), n.epoch_time(e)]
            ys += [label_of(g), label_of(g)]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="rgba(255,255,255,.18)", width=1),
                                 hoverinfo="skip", line_shape="hv"))

    for g in groups:
        rs = [(s, e) for gg, s, e in runs if gg == g]
        if not rs:
            continue
        starts = [n.epoch_time(s) for s, _ in rs]
        durs_ms = [(e - s) * EPOCH_SEC * 1000 for s, e in rs]
        mins = [(e - s) * EPOCH_SEC / 60 for s, e in rs]
        ends = [n.epoch_time(e) for _, e in rs]
        fig.add_trace(go.Bar(
            y=[label_of(g)] * len(rs), x=durs_ms, base=starts, orientation="h",
            marker=dict(color=color_of(g), line=dict(width=0), cornerradius=4),
            width=0.62, name=label_of(g),
            customdata=np.stack([[clock(t) for t in starts], [clock(t) for t in ends],
                                 [ui.fmt_dur(x) if x >= 1 else f"{x * 60:.0f}s" for x in mins]], axis=-1),
            hovertemplate="<b>%{y}</b><br>%{customdata[0]} – %{customdata[1]}<br>%{customdata[2]}<extra></extra>",
        ))
    fig.update_layout(**ui.plot_layout(
        height=height, barmode="overlay", bargap=0.2,
        xaxis=dict(type="date", tickformat="%I %p", showgrid=True, gridcolor="rgba(255,255,255,.05)"),
        yaxis=dict(categoryorder="array", categoryarray=list(reversed(lanes)), showgrid=False,
                   tickfont=dict(size=13, color=ui.TEXT), title_font=dict(color=ui.MUTED)),
    ))
    return fig


def donut_fig(n):
    mm = n.metrics["minutes"]
    labels = LANES
    vals = [mm[g] for g in labels]
    fig = go.Figure(go.Pie(
        labels=labels, values=vals, hole=.72, sort=False, direction="clockwise",
        marker=dict(colors=[ui.STAGE_COLORS[g] for g in labels], line=dict(color=ui.BG, width=3)),
        textinfo="none", hovertemplate="<b>%{label}</b><br>%{value:.0f} min · %{percent}<extra></extra>",
    ))
    fig.update_layout(**ui.plot_layout(
        height=290, margin=dict(l=10, r=10, t=10, b=10),
        annotations=[dict(text=f"<b style='font-size:26px;color:{ui.TEXT}'>{ui.fmt_dur(n.metrics['tst'])}</b>"
                             f"<br><span style='color:{ui.MUTED}'>asleep</span>",
                          showarrow=False, font=dict(size=13))],
    ))
    return fig


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def headline(score):
    r = rating(score)
    return {"Optimal": "Your sleep was optimal",
            "Good": "You slept well",
            "Pay attention": "Your sleep needs attention"}[r]


def insight_text(mm):
    tips = []
    c = mm["contributors"]
    weakest = min(c, key=lambda k: c[k][0])
    strongest = max(c, key=lambda k: c[k][0])
    tips.append(f"Your strongest contributor was <b>{strongest.lower()}</b>")
    if c[weakest][0] < 85:
        advice = {
            "Total sleep": "aim for 7–9 hours by moving bedtime a little earlier",
            "Efficiency": "keep the bed for sleep and get up if you can't drift off",
            "Restfulness": "a cool, dark, quiet room helps reduce wake-ups",
            "REM sleep": "REM concentrates late in the night, so a full night protects it",
            "Deep sleep": "regular exercise and less late caffeine support deep sleep",
            "Timing": "a consistent schedule near the middle of the night helps",
        }[weakest]
        tips.append(f"while <b>{weakest.lower()}</b> has the most room to grow — {advice}.")
    else:
        tips.append("and every contributor is in a healthy range. Keep it up.")
    return f"{tips[0]}, {tips[1]}" if len(tips) > 1 else tips[0] + "."


def score_colors(score):
    r = rating(score)
    return {"Optimal": ("#E2FFF4", "#79D9B8"), "Good": ("#E3EAFF", "#8FA6FF"),
            "Pay attention": ("#FFE7D6", "#F0A274")}[r]


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

tab_today, tab_sleep, tab_brain, tab_trends, tab_learn = st.tabs(
    ["Today", "Sleep", "Brain waves", "Trends", "Learn"])

# ---------------------------- Today ---------------------------------------
with tab_today:
    ui.header(f"Sleep · {m['wake_time'].strftime('%A, %B %d')}", headline(m["score"]),
              f"{clock(m['bedtime'])} – {clock(m['wake_time'])}  ·  {night.key}")
    st.write("")
    tst_h = m["tst"] / 60
    ui.rings([
        dict(value=m["score"], display=str(m["score"]), unit="SCORE", name="Sleep score",
             tag=rating(m["score"]), colors=score_colors(m["score"]),
             tip="Weighted combination of the six contributors below"),
        dict(value=min(tst_h / 8, 1) * 100, display=ui.fmt_dur(m["tst"]).replace(" ", ""),
             unit="TOTAL SLEEP", name="Total sleep", tag=rating(m["contributors"]["Total sleep"][0]),
             colors=("#E9E2FF", "#A98BFF"), tip="Ring fills at 8 hours"),
        dict(value=m["efficiency"], display=f"{m['efficiency']:.0f}%", unit="EFFICIENCY",
             name="Efficiency", tag=rating(m["contributors"]["Efficiency"][0]),
             colors=("#DFF6FF", "#6FC3F0"), tip="Time asleep ÷ time from sleep onset to final wake"),
    ])
    st.write("")
    ui.insight("✦", insight_text(m))

    ui.section("Contributors", "Hover a bar for its score")
    ui.contributors(m["contributors"], rating)

    ui.section("Sleep stages", f"{clock(m['bedtime'])} – {clock(m['wake_time'])}")
    ui.legend()
    st.plotly_chart(hypnogram_fig(night, height=250), width="stretch",
                    config={"displayModeBar": False}, key="hyp_today")

# ---------------------------- Sleep ---------------------------------------
with tab_sleep:
    ui.header("Sleep details", ui.fmt_dur(m["tst"]) + " of sleep",
              f"{m['cycles']} sleep cycles · {m['awakenings']} awakenings")
    st.write("")
    ui.tiles([
        ("Total sleep", ui.fmt_dur(m["tst"]), "", "Light + Deep + REM"),
        ("Time in bed", ui.fmt_dur(m["time_in_bed"]), "", "Sleep onset → final wake"),
        ("Efficiency", f"{m['efficiency']:.0f}", "%", "≥ 85% is healthy"),
        ("Awake (WASO)", f"{m['waso']:.0f}", "min", "Wake after sleep onset"),
        ("Restorative", f"{m['restorative_pct']:.0f}", "%", "REM + Deep share"),
        ("REM latency", f"{m['rem_latency']:.0f}" if m["rem_latency"] is not None else "–", "min",
         "Sleep onset → first REM"),
    ])

    ui.section("Hypnogram", "Drag to zoom · double-click to reset")
    mode = st.segmented_control("Stage view", ["Simple", "Clinical (AASM)"], default="Simple",
                                label_visibility="collapsed", key="hyp_mode")
    clinical = mode == "Clinical (AASM)"
    if clinical:
        st.caption("Wake · REM · N1 · N2 · N3 — N1 + N2 make up *Light*, N3 is *Deep*.")
    else:
        ui.legend()
    fig = hypnogram_fig(night, clinical=clinical, height=360)
    fig.update_layout(dragmode="zoom", xaxis_rangeslider=dict(visible=True, thickness=.07,
                                                              bgcolor="rgba(255,255,255,.03)"))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key="hyp_detail")

    ui.section("Time in each stage")
    left, right = st.columns([3, 2], gap="large")
    with left:
        ui.stage_breakdown(m["minutes"], m["time_in_bed"])
        st.write("")
        with st.expander("Clinical breakdown (AASM stages)"):
            cm = m["clinical_minutes"]
            for c in [0, 1, 2, 3, 4]:
                st.markdown(f"**{CLINICAL_LABELS[c]}** — {cm[c]:.1f} min "
                            f"({cm[c] / m['time_in_bed'] * 100:.1f}%)")
    with right:
        st.plotly_chart(donut_fig(night), width="stretch",
                        config={"displayModeBar": False}, key="donut")

# ---------------------------- Brain waves ---------------------------------
with tab_brain:
    ui.header("EEG · Fpz-Cz", "Brain waves by stage",
              "Each sleep stage has a distinct electrical signature")
    st.write("")
    load_eeg = night.demo or st.session_state.get(f"eeg_{night.key}", False)
    if not load_eeg:
        st.info("Loading the raw EEG reads the full PSG file and can take a few seconds.")
        if st.button("Load EEG for this night", type="primary"):
            st.session_state[f"eeg_{night.key}"] = True
            st.rerun()
    else:
        with st.spinner("Reading EEG and computing spectra…"):
            try:
                feats = cached_eeg(night, night.key + ("demo" if night.demo else ""))
            except Exception as e:
                feats = {}
                st.error(f"Could not read EEG: {e}")
        if feats:
            options = [c for c in [0, 1, 2, 3, 4] if c in feats]
            pick = st.pills("Stage", options, default=options[min(2, len(options) - 1)],
                            format_func=lambda c: CLINICAL_LABELS[c], key="eeg_stage",
                            label_visibility="collapsed") or options[0]
            f = feats[pick]
            t = np.arange(len(f["trace"])) / f["fs"]
            color = ui.CLINICAL_COLORS[pick] if pick != 3 else "#6F86F0"
            trace_fig = go.Figure(go.Scatter(
                x=t, y=f["trace"], mode="lines", line=dict(color=color, width=1.2),
                hovertemplate="%{x:.2f}s · %{y:.1f} µV<extra></extra>"))
            trace_fig.update_layout(**ui.plot_layout(
                height=260, xaxis=dict(title="seconds", showgrid=True, gridcolor="rgba(255,255,255,.04)"),
                yaxis=dict(title="µV")))
            ui.section(f"30-second example · {CLINICAL_LABELS[pick]}",
                       {0: "Fast, low-amplitude activity with alpha (8–12 Hz)",
                        1: "Slowing into theta (4–8 Hz)",
                        2: "Sleep spindles & K-complexes",
                        3: "Large, slow delta waves (0.5–4 Hz)",
                        4: "Mixed, low-amplitude — looks almost awake"}[pick])
            st.plotly_chart(trace_fig, width="stretch", config={"displayModeBar": False},
                            key="eeg_trace")

            ui.section("Power spectrum", "Click legend items to toggle stages")
            psd = go.Figure()
            band_tint = ["rgba(40,58,158,.18)", "rgba(79,123,247,.12)", "rgba(233,230,242,.07)",
                         "rgba(143,182,255,.10)", "rgba(255,255,255,.04)"]
            for (bname, lo, hi), tint in zip(BANDS, band_tint):
                psd.add_vrect(x0=lo, x1=hi, fillcolor=tint, line_width=0,
                              annotation_text=bname, annotation_position="top left",
                              annotation_font=dict(color=ui.FAINT, size=11))
            for c in options:
                psd.add_trace(go.Scatter(
                    x=feats[c]["freqs"], y=feats[c]["psd"], name=CLINICAL_LABELS[c], mode="lines",
                    line=dict(color=ui.CLINICAL_COLORS[c] if c != 3 else "#6F86F0",
                              width=3 if c == pick else 1.6),
                    opacity=1 if c == pick else .55,
                    hovertemplate=f"<b>{CLINICAL_LABELS[c]}</b> · %{{x:.1f}} Hz<br>%{{y:.2f}} µV²/Hz<extra></extra>"))
            psd.update_layout(**ui.plot_layout(
                height=340, showlegend=True,
                legend=dict(orientation="h", y=-0.18, font=dict(color=ui.TEXT)),
                xaxis=dict(title="Hz", range=[0.5, 30], showgrid=False),
                yaxis=dict(title="µV²/Hz", type="log")))
            st.plotly_chart(psd, width="stretch", config={"displayModeBar": False}, key="psd")

            # Relative band power
            ui.section("Relative band power")
            bp = go.Figure()
            band_colors = ["#283A9E", "#4F7BF7", "#E9E6F2", "#8FB6FF", "#B9A8FF"]
            for (bname, lo, hi), bc in zip(BANDS, band_colors):
                vals = []
                for c in options:
                    fr, p = feats[c]["freqs"], feats[c]["psd"]
                    tot = _trapz(p, fr)
                    sel = (fr >= lo) & (fr < hi)
                    vals.append(_trapz(p[sel], fr[sel]) / tot * 100)
                bp.add_trace(go.Bar(x=[CLINICAL_LABELS[c] for c in options], y=vals, name=bname,
                                    marker=dict(color=bc, cornerradius=3),
                                    hovertemplate=f"<b>{bname}</b> · %{{y:.0f}}%<extra></extra>"))
            bp.update_layout(**ui.plot_layout(barmode="stack", height=320, showlegend=True,
                                              legend=dict(orientation="h", y=-0.15, font=dict(color=ui.TEXT)),
                                              yaxis=dict(title="% of power", range=[0, 100])))
            st.plotly_chart(bp, width="stretch", config={"displayModeBar": False}, key="bandpower")

# ---------------------------- Trends --------------------------------------
with tab_trends:
    ui.header("Trends", f"{len(nights)} nights",
              "Click any bar to open that night")
    st.write("")
    scores = [n.metrics["score"] for n in nights]
    avg = lambda f: float(np.mean([f(n.metrics) for n in nights]))
    ui.tiles([
        ("Average score", f"{np.mean(scores):.0f}", "", rating(np.mean(scores))),
        ("Average sleep", ui.fmt_dur(avg(lambda x: x["tst"])), "", "per night"),
        ("Avg efficiency", f"{avg(lambda x: x['efficiency']):.0f}", "%", ""),
        ("Avg awakenings", f"{avg(lambda x: x['awakenings']):.1f}", "", "per night"),
    ])

    ui.section("Sleep score")
    labels = [n.label for n in nights]
    sfig = go.Figure(go.Bar(
        x=labels, y=scores, customdata=[n.key for n in nights],
        marker=dict(color=[ui.RATING_COLORS[rating(s)] for s in scores], cornerradius=8,
                    line=dict(width=[3 if n.key == night.key else 0 for n in nights], color="#FFFFFF")),
        text=scores, textposition="outside", textfont=dict(color=ui.TEXT),
        hovertemplate="<b>%{x}</b><br>Score %{y}<extra></extra>"))
    sfig.update_layout(**ui.plot_layout(height=300, yaxis=dict(range=[0, 108], showgrid=False, visible=False),
                                        xaxis=dict(type="category"), clickmode="event+select",
                                        bargap=0.65 if len(nights) < 5 else 0.3))
    ev = st.plotly_chart(sfig, width="stretch", config={"displayModeBar": False},
                         on_select="rerun", selection_mode="points", key="score_chart")
    try:
        pts = ev.selection.points if ev else []
    except AttributeError:
        pts = []
    if pts:
        clicked = pts[0].get("customdata") or nights[pts[0]["point_index"]].key
        if isinstance(clicked, list):
            clicked = clicked[0]
        if clicked != night.key:
            st.session_state.pending_night = clicked
            st.session_state.pop("score_chart", None)
            st.rerun()

    ui.section("Stages per night", "Hours")
    stk = go.Figure()
    for g in ["Deep", "Light", "REM", "Awake"]:
        stk.add_trace(go.Bar(x=labels, y=[n.metrics["minutes"][g] / 60 for n in nights], name=g,
                             marker=dict(color=ui.STAGE_COLORS[g]),
                             hovertemplate=f"<b>{g}</b> · %{{y:.1f}} h<extra></extra>"))
    stk.update_layout(**ui.plot_layout(barmode="stack", height=320, showlegend=True,
                                       legend=dict(orientation="h", y=-0.2, font=dict(color=ui.TEXT)),
                                       xaxis=dict(type="category")))
    st.plotly_chart(stk, width="stretch", config={"displayModeBar": False}, key="stack")

    # ---- compare two nights
    ui.section("Compare two nights")
    if len(nights) < 2:
        st.caption("Add another night to compare.")
    else:
        ca, cb = st.columns(2)
        k1 = ca.selectbox("Night A", keys, index=keys.index(night.key),
                          format_func=lambda k: by_key[k].label, key="cmp_a")
        k2 = cb.selectbox("Night B", keys, index=(keys.index(night.key) - 1) % len(keys),
                          format_func=lambda k: by_key[k].label, key="cmp_b")
        A, B = by_key[k1], by_key[k2]
        with ca:
            ui.rings([dict(value=A.metrics["score"], display=str(A.metrics["score"]), unit="SCORE",
                           name=A.label, tag=rating(A.metrics["score"]), colors=score_colors(A.metrics["score"]))])
        with cb:
            ui.rings([dict(value=B.metrics["score"], display=str(B.metrics["score"]), unit="SCORE",
                           name=B.label, tag=rating(B.metrics["score"]), colors=score_colors(B.metrics["score"]))])

        cmp = go.Figure()
        for N, col, nm in [(A, "#B9CCFF", A.label), (B, "#A98BFF", B.label)]:
            cmp.add_trace(go.Bar(x=LANES, y=[N.metrics["minutes"][g] for g in LANES], name=nm,
                                 marker=dict(color=col, cornerradius=6),
                                 hovertemplate=f"<b>{nm}</b><br>%{{x}} · %{{y:.0f}} min<extra></extra>"))
        cmp.update_layout(**ui.plot_layout(barmode="group", height=300, showlegend=True,
                                           legend=dict(orientation="h", y=-0.15, font=dict(color=ui.TEXT)),
                                           yaxis=dict(title="minutes")))
        st.plotly_chart(cmp, width="stretch", config={"displayModeBar": False}, key="cmp")

        def delta(a, b, fmt, better_high=True):
            d = a - b
            good = (d >= 0) == better_high
            arrow = "▲" if d > 0 else "▼" if d < 0 else "•"
            col = ui.RATING_COLORS["Optimal"] if good or d == 0 else ui.RATING_COLORS["Pay attention"]
            return f"<span style='color:{col}'>{arrow} {fmt(abs(d))}</span>"

        rows = [
            ("Total sleep", A.metrics["tst"], B.metrics["tst"], ui.fmt_dur, True),
            ("Efficiency", A.metrics["efficiency"], B.metrics["efficiency"], lambda v: f"{v:.0f}%", True),
            ("Awakenings", A.metrics["awakenings"], B.metrics["awakenings"], lambda v: f"{v:.0f}", False),
            ("WASO", A.metrics["waso"], B.metrics["waso"], lambda v: f"{v:.0f} min", False),
            ("Deep", A.metrics["minutes"]["Deep"], B.metrics["minutes"]["Deep"], ui.fmt_dur, True),
            ("REM", A.metrics["minutes"]["REM"], B.metrics["minutes"]["REM"], ui.fmt_dur, True),
        ]
        body = "".join(
            f"<div class='o-crow'><div class='top'><b>{n}</b>"
            f"<span>{f(a)} vs {f(b)} &nbsp; {delta(a, b, f, hi)}</span></div></div>"
            for n, a, b, f, hi in rows)
        ui.show(f"<div class='o-card o-fade'><div class='o-contrib'>{body}</div></div>")

# ---------------------------- Learn ---------------------------------------
with tab_learn:
    ui.header("Learn", "Understanding your night", "What each number means and how it's calculated")
    st.write("")
    cols = st.columns(2, gap="medium")
    cards = [
        ("Sleep score",
         "A 0–100 summary built from six contributors: total sleep (30%), efficiency, restfulness, "
         "REM and deep sleep (15% each) and timing (10%). <b>85+</b> is optimal, <b>70–84</b> good."),
        ("Light sleep (N1 + N2)",
         "N1 is the brief transition from wake to sleep. N2 is stable light sleep marked by sleep "
         "spindles and K-complexes, and usually makes up about half the night."),
        ("Deep sleep (N3)",
         "Slow-wave sleep dominated by large delta waves. It's when the body does most physical "
         "recovery and immune work, and it's concentrated in the first half of the night."),
        ("REM sleep",
         "Rapid-eye-movement sleep: vivid dreaming, memory consolidation and learning. REM periods "
         "lengthen toward morning, so cutting a night short cuts REM the most."),
        ("Efficiency",
         "Time asleep divided by the time between first falling asleep and final waking. "
         "Above 85% is considered healthy."),
        ("WASO & awakenings",
         "Wake After Sleep Onset is the total time awake after first falling asleep. Awakenings "
         "count every return to wake. Lower values mean more consolidated sleep."),
        ("Timing",
         "Sleep whose midpoint falls roughly between 2 and 4 AM tends to line up best with the "
         "body clock. Large shifts from night to night lower this contributor."),
        ("About the data",
         "Recordings come from the <b>Sleep-EDF Expanded</b> database on PhysioNet: overnight "
         "polysomnography with expert-scored 30-second hypnograms (Rechtschaffen & Kales, with "
         "stages 3 and 4 merged into N3)."),
    ]
    for i, (t, b) in enumerate(cards):
        with cols[i % 2]:
            ui.learn_card(t, b)
            st.write("")

    with st.expander("How is each contributor scored?"):
        st.markdown(
            "- **Total sleep** — 100 between 7 and 9 h, −22 per hour short, −15 per hour over\n"
            "- **Efficiency** — 100 at ≥ 90 %, −3.5 per point below\n"
            "- **Restfulness** — −3 per awakening beyond 2, −0.6 per WASO minute beyond 10\n"
            "- **REM sleep** — 100 at 20–25 % of sleep, −4.5 per point outside\n"
            "- **Deep sleep** — 100 at 13–23 % of sleep, −4.5 per point outside\n"
            "- **Timing** — 100 when the midpoint is 2–4 AM, −25 per hour outside")
    with st.expander("Original project quality score"):
        st.markdown(
            f"The original dashboard's score for this night is **{m['classic_score']}/100**. "
            "It starts at 100 and subtracts penalties for under 7 h of sleep, more than 5 "
            "awakenings and more than 30 minutes of WASO.")
