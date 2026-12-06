"""
Sleep EEG Analysis Dashboard — a calm, ring-based sleep tracker interface
built on top of the Sleep-EDF analysis in analysis.py.

Run with:   streamlit run app.py
"""

import datetime as dt
import json
import os
import re

import numpy as np
import plotly.graph_objects as go
import streamlit as st

_trapz = getattr(np, "trapezoid", None) or np.trapz

import ui
from sleep_core import (BANDS, CLINICAL_LABELS, CODE_TO_GROUP, EPOCH_SEC,
                        clock, demo_nights, discover_subjects, eeg_features,
                        YOU, ensure_psg, epoch_trace, fetch_hypnograms,
                        load_eeg_signal, load_night_from_hypnogram,
                        load_uploaded_night, rating, segments, synthetic_trace,
                        template_csv)

USER_NAME = "Sarah"

st.set_page_config(page_title="Sleep EEG Dashboard", page_icon="🌙",
                   layout="wide", initial_sidebar_state="collapsed")
ui.inject_css()

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SUBJECT_DB = os.path.join(APP_DIR, "subjects.json")
UPLOAD_DIR = os.path.join(APP_DIR, "data", "custom_subjects")

DATA_DIR = os.path.join(APP_DIR, "sleep-edf-database-expanded-1.0.0", "sleep-cassette")

DEFAULT_FOLDERS = [
    os.environ.get("SLEEP_EDF_DIR", ""),
    DATA_DIR,
    r"C:\Users\cierr\Documents\BME_PYTH\sleep_final"
    r"\sleep-edf-database-expanded-1.0.0\sleep-cassette",
]


def load_uploads():
    """The user's own nights: {key: {"name", "hyp", "psg", "start"}}."""
    if not os.path.exists(SUBJECT_DB):
        return {}
    try:
        with open(SUBJECT_DB) as f:
            db = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: {"name": v.get("name", k), **v} for k, v in db.items()
            if os.path.exists(v.get("hyp", ""))}


def save_uploads(db):
    with open(SUBJECT_DB, "w") as f:
        json.dump(db, f, indent=2)


def subject_name(s):
    return "You" if s == YOU else f"Subject {s}"


# --------------------------------------------------------------------------
# Plain-language explanations, shown next to the numbers they describe
# --------------------------------------------------------------------------

EXPLAIN = {
    "Sleep score": "A 0–100 summary of the six contributors below. "
                   "<b>85+</b> is optimal and <b>70–84</b> is good.",
    "Total sleep": "Time actually asleep (light + deep + REM). Most adults need "
                   "<b>7–9 hours</b>; the ring fills at 8.",
    "Efficiency": "Share of the night spent asleep between first dozing off and "
                  "finally waking. Above <b>85%</b> is healthy.",
}

CONTRIB_EXPLAIN = {
    "Total sleep": "Full marks between 7 and 9 hours of sleep.",
    "Efficiency": "Full marks when you're asleep at least 90% of the night.",
    "Restfulness": "How unbroken the night was. Up to 2 wake-ups and 10 minutes awake are free.",
    "REM sleep": "Dreaming sleep that supports memory and mood. Ideal is 20–25% of sleep.",
    "Deep sleep": "Slow-wave sleep, when the body recovers most. Ideal is 13–23% of sleep.",
    "Timing": "The midpoint of your sleep. Between 2 and 4 AM lines up best with the body clock.",
}

STAGE_EXPLAIN = {
    "Awake": "brief wake-ups after first falling asleep. A few are normal; you rarely remember them.",
    "REM": "rapid-eye-movement sleep, when most vivid dreaming happens. It helps memory and "
           "mood and gets longer toward morning.",
    "Light": "stages N1 and N2. N1 is the doorway into sleep; N2 is stable light sleep with "
             "sleep spindles, and usually fills about half the night.",
    "Deep": "stage N3, or slow-wave sleep. Large, slow delta waves dominate while the body "
            "repairs tissue and strengthens immunity. It's concentrated early in the night.",
}

BAND_EXPLAIN = (
    "<b>Delta</b> (0.5–4 Hz) is the slow wave of deep sleep · <b>Theta</b> (4–8 Hz) appears "
    "as you drift off · <b>Alpha</b> (8–12 Hz) is relaxed wakefulness with eyes closed · "
    "<b>Sigma</b> (12–15 Hz) holds the sleep spindles of N2 · <b>Beta</b> (15–30 Hz) is "
    "alert, active thinking."
)


# --------------------------------------------------------------------------
# Cached loaders
# --------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def cached_night(key, psg, hyp):
    return load_night_from_hypnogram(key, psg, hyp)


@st.cache_data(show_spinner=False)
def cached_upload(key, entry_json, mtime):
    return load_uploaded_night(key, json.loads(entry_json))


@st.cache_data(show_spinner=False)
def cached_demo():
    return demo_nights()


@st.cache_resource(show_spinner=False)
def download_real_data(folder):
    """First launch without the dataset: fetch the hypnograms from PhysioNet."""
    try:
        return fetch_hypnograms(folder)
    except Exception as e:
        return str(e)


@st.cache_resource(show_spinner=False, max_entries=2)
def cached_signal(_night, key):
    ensure_psg(_night)
    return load_eeg_signal(_night)


@st.cache_data(show_spinner=False)
def cached_eeg(_night, key):
    if _night.demo:
        return eeg_features(_night)
    return eeg_features(_night, signal=cached_signal(_night, key))


# --------------------------------------------------------------------------
# Sidebar: data source + add a night
# --------------------------------------------------------------------------

with st.sidebar:
    st.markdown("### 🌙 Data")
    if not discover_subjects(DATA_DIR) and not any(
            f and discover_subjects(f) for f in DEFAULT_FOLDERS if f != DATA_DIR):
        with st.spinner("Downloading Sleep-EDF hypnograms from PhysioNet…"):
            result = download_real_data(DATA_DIR)
        if isinstance(result, str):
            st.warning(f"Couldn't download the Sleep-EDF data ({result}). Showing demo nights.")
    guess = next((f for f in DEFAULT_FOLDERS if f and discover_subjects(f)), "")
    folder = st.text_input("Sleep-EDF folder", value=guess,
                           help="Folder containing *-PSG.edf and *-Hypnogram.edf files. "
                                "You can also set the SLEEP_EDF_DIR environment variable.")
    subjects = discover_subjects(folder)
    uploads = load_uploads()

    use_demo = st.toggle("Use demo nights", value=not subjects,
                         help="Synthetic nights so you can explore the interface without the dataset.")
    if not subjects:
        st.caption("No PSG/Hypnogram pairs found — showing demo data.")
    else:
        st.caption(f"Found **{len(subjects)}** recording(s).")
    st.caption("To add your own nights, open the **Your data** tab.")

    st.markdown("---")
    st.caption(
        "**About the data** — recordings come from the Sleep-EDF Expanded database on "
        "PhysioNet: overnight polysomnography with expert-scored 30-second hypnograms "
        "(Rechtschaffen & Kales, with stages 3 and 4 merged into N3).")

# --------------------------------------------------------------------------
# Build the list of nights
# --------------------------------------------------------------------------

nights, failed = [], []
for key in sorted(uploads, key=lambda k: uploads[k].get("added", ""), reverse=True):
    try:
        nights.append(cached_upload(key, json.dumps(uploads[key], sort_keys=True),
                                    os.path.getmtime(uploads[key]["hyp"])))
    except Exception:
        failed.append(uploads[key]["name"])
my_count = len(nights)
if use_demo or not subjects:
    nights += cached_demo()
else:
    with st.spinner("Reading hypnograms…"):
        for key in sorted(subjects):
            try:
                nights.append(cached_night(key, subjects[key]["psg"], subjects[key]["hyp"]))
            except Exception:
                failed.append(key)
    if len(nights) == my_count:
        nights += cached_demo()
if failed:
    st.sidebar.warning(f"Skipped unreadable: {', '.join(failed)}")

by_key = {n.key: n for n in nights}
keys = [n.key for n in nights]

if st.session_state.get("night") not in by_key:
    st.session_state.night = keys[0]
if "pending_night" in st.session_state:
    st.session_state.night = st.session_state.pop("pending_night")


def step(delta):
    i = keys.index(st.session_state.night)
    st.session_state.night = keys[(i + delta) % len(keys)]


# --------------------------------------------------------------------------
# Greeting + night picker
# --------------------------------------------------------------------------

night = by_key[st.session_state.night]
m = night.metrics

ui.greeting(USER_NAME,
            f"Here's your night of {m['bedtime'].strftime('%B %d')} — "
            f"{ui.fmt_dur(m['tst'])} of sleep and a score of {m['score']}.")

c_prev, c_sel, c_next = st.columns([1, 6, 1], vertical_alignment="center")
c_prev.button("←", on_click=step, args=(-1,), width="stretch", help="Previous night")
c_sel.selectbox("Night", keys, key="night", format_func=lambda k: by_key[k].label,
                label_visibility="collapsed")
c_next.button("→", on_click=step, args=(1,), width="stretch", help="Next night")

if night.demo:
    ui.banner("✨ <b>Demo mode</b> — these nights are synthetic. Point the sidebar at a "
              "Sleep-EDF folder (or upload a PSG + Hypnogram) to see real recordings.")


# --------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------

LANES = ["Awake", "REM", "Light", "Deep"]
CLIN_LANES = ["Wake", "REM", "N1", "N2", "N3"]
COMPARE_COLORS = ("#B9CCFF", "#C9A2FF")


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

    if show_line:
        xs, ys = [], []
        for g, s, e in runs:
            xs += [n.epoch_time(s), n.epoch_time(e)]
            ys += [label_of(g), label_of(g)]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="rgba(255,255,255,.18)", width=1),
                                 hoverinfo="skip", line_shape="hv", showlegend=False))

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
        height=height, barmode="overlay", bargap=0.2, dragmode="zoom",
        xaxis=dict(type="date", tickformat="%I %p", showgrid=True, gridcolor="rgba(255,255,255,.05)"),
        yaxis=dict(categoryorder="array", categoryarray=list(reversed(lanes)), showgrid=False,
                   tickfont=dict(size=13, color=ui.TEXT), title_font=dict(color=ui.MUTED),
                   fixedrange=True),
    ))
    return fig


def donut_fig(n):
    mm = n.metrics["minutes"]
    vals = [mm[g] for g in LANES]
    fig = go.Figure(go.Pie(
        labels=LANES, values=vals, hole=.72, sort=False, direction="clockwise",
        marker=dict(colors=[ui.STAGE_COLORS[g] for g in LANES], line=dict(color=ui.BG, width=3)),
        textinfo="none", hovertemplate="<b>%{label}</b><br>%{value:.0f} min · %{percent}<extra></extra>",
    ))
    fig.update_layout(**ui.plot_layout(
        height=300, margin=dict(l=10, r=10, t=10, b=10), showlegend=True,
        legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center", font=dict(color=ui.TEXT)),
        annotations=[dict(text=f"<b style='font-size:26px;color:{ui.TEXT}'>{ui.fmt_dur(n.metrics['tst'])}</b>"
                             f"<br><span style='color:{ui.MUTED}'>asleep</span>",
                          showarrow=False, font=dict(size=13))],
    ))
    return fig


STAGE_LEVEL = {"Awake": 3, "REM": 2, "Light": 1, "Deep": 0}


def overlay_hypnogram_fig(pairs, height=330):
    """Hypnograms of several nights on one axis: hours since falling asleep."""
    fig = go.Figure()
    for (n, color, name) in pairs:
        mm = n.metrics
        period = n.hyp[mm["first_epoch"]:mm["last_epoch"] + 1]
        hours = np.arange(len(period) + 1) * EPOCH_SEC / 3600
        groups = [CODE_TO_GROUP[int(c)] for c in period] + [CODE_TO_GROUP[int(period[-1])]]
        clocks = [clock(n.epoch_time(mm["first_epoch"] + i)) for i in range(len(groups))]
        fig.add_trace(go.Scatter(
            x=hours, y=[STAGE_LEVEL[g] for g in groups], mode="lines", line_shape="hv",
            line=dict(color=color, width=2), name=name,
            customdata=np.stack([groups, clocks], axis=-1),
            hovertemplate=f"<b>{name}</b> · %{{customdata[0]}} · %{{customdata[1]}}<extra></extra>"))
    fig.update_layout(**ui.plot_layout(
        height=height, showlegend=True, hovermode="x unified", dragmode="zoom",
        legend=dict(orientation="h", y=-0.22, font=dict(color=ui.TEXT)),
        xaxis=dict(title="hours since falling asleep", showgrid=True, gridcolor="rgba(255,255,255,.05)",
                   rangeslider=dict(visible=True, thickness=.06, bgcolor="rgba(255,255,255,.03)")),
        yaxis=dict(tickvals=list(STAGE_LEVEL.values()), ticktext=list(STAGE_LEVEL.keys()),
                   range=[-0.4, 3.4], fixedrange=True, tickfont=dict(size=13, color=ui.TEXT))))
    return fig


def radar_fig(series, height=380):
    """series: list of (contributors dict name -> score, color, label)."""
    fig = go.Figure()
    for contribs, color, name in series:
        cats = list(contribs)
        vals = [contribs[c] for c in cats]
        fig.add_trace(go.Scatterpolar(
            r=vals + vals[:1], theta=cats + cats[:1], fill="toself", name=name,
            line=dict(color=color, width=2), opacity=.85, hovertemplate=f"<b>{name}</b><br>%{{theta}} · %{{r:.0f}}/100<extra></extra>"))
    fig.update_layout(**ui.plot_layout(
        height=height, showlegend=True, margin=dict(l=40, r=40, t=30, b=30),
        legend=dict(orientation="h", y=-0.08, font=dict(color=ui.TEXT)),
        polar=dict(bgcolor="rgba(0,0,0,0)",
                   radialaxis=dict(range=[0, 100], gridcolor="rgba(255,255,255,.08)",
                                   tickfont=dict(color=ui.FAINT, size=10), angle=90, showline=False),
                   angularaxis=dict(gridcolor="rgba(255,255,255,.08)", tickfont=dict(color=ui.TEXT, size=12)))))
    return fig


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def headline(score):
    return {"Optimal": "Your sleep was optimal",
            "Good": "You slept well",
            "Pay attention": "Your sleep needs attention"}[rating(score)]


def insight_text(mm):
    c = mm["contributors"]
    weakest = min(c, key=lambda k: c[k][0])
    strongest = max(c, key=lambda k: c[k][0])
    first = f"Your strongest contributor was <b>{strongest.lower()}</b>"
    if c[weakest][0] < 85:
        advice = {
            "Total sleep": "aim for 7–9 hours by moving bedtime a little earlier",
            "Efficiency": "keep the bed for sleep and get up if you can't drift off",
            "Restfulness": "a cool, dark, quiet room helps reduce wake-ups",
            "REM sleep": "REM concentrates late in the night, so a full night protects it",
            "Deep sleep": "regular exercise and less late caffeine support deep sleep",
            "Timing": "a consistent schedule near the middle of the night helps",
        }[weakest]
        return f"{first}, while <b>{weakest.lower()}</b> has the most room to grow — {advice}."
    return f"{first}, and every contributor is in a healthy range. Keep it up."


def score_colors(score):
    return {"Optimal": ("#E2FFF4", "#79D9B8"), "Good": ("#E3EAFF", "#8FA6FF"),
            "Pay attention": ("#FFE7D6", "#F0A274")}[rating(score)]


def average_metrics(ns):
    """Average the numbers of several nights into a metrics-like dict."""
    mean = lambda f: float(np.mean([f(n.metrics) for n in ns]))
    names = list(ns[0].metrics["contributors"])
    return {
        "score": round(mean(lambda x: x["score"])),
        "tst": mean(lambda x: x["tst"]),
        "efficiency": mean(lambda x: x["efficiency"]),
        "awakenings": mean(lambda x: x["awakenings"]),
        "waso": mean(lambda x: x["waso"]),
        "minutes": {g: mean(lambda x, g=g: x["minutes"][g]) for g in LANES},
        "contributors": {k: (mean(lambda x, k=k: x["contributors"][k][0]), "") for k in names},
        "cycles": mean(lambda x: x["cycles"]),
    }


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

tab_today, tab_sleep, tab_brain, tab_trends, tab_compare, tab_mine = st.tabs(
    ["Today", "Sleep", "Brain waves", "Trends", "Compare", "Your data"])

# ---------------------------- Today ---------------------------------------
with tab_today:
    ui.header(f"Sleep · {m['wake_time'].strftime('%A, %B %d')}", headline(m["score"]),
              f"{clock(m['bedtime'])} – {clock(m['wake_time'])}  ·  {night.label}")
    st.write("")
    tst_h = m["tst"] / 60
    ui.rings([
        dict(value=m["score"], display=str(m["score"]), unit="SCORE", name="Sleep score",
             tag=rating(m["score"]), colors=score_colors(m["score"]), desc=EXPLAIN["Sleep score"]),
        dict(value=min(tst_h / 8, 1) * 100, display=ui.fmt_dur(m["tst"]).replace(" ", ""),
             unit="TOTAL SLEEP", name="Total sleep", tag=rating(m["contributors"]["Total sleep"][0]),
             colors=("#E9E2FF", "#A98BFF"), desc=EXPLAIN["Total sleep"]),
        dict(value=m["efficiency"], display=f"{m['efficiency']:.0f}%", unit="EFFICIENCY",
             name="Efficiency", tag=rating(m["contributors"]["Efficiency"][0]),
             colors=("#DFF6FF", "#6FC3F0"), desc=EXPLAIN["Efficiency"]),
    ])
    st.write("")
    ui.insight("✦", insight_text(m))

    ui.section("Contributors", "Each scored 0–100")
    ui.note("These six pieces add up to your sleep score. Total sleep counts for 30%, "
            "efficiency, restfulness, REM and deep sleep 15% each, and timing 10%.")
    ui.contributors(m["contributors"], rating, CONTRIB_EXPLAIN)

    ui.section("Sleep stages", "Hover for times · drag to zoom · double-click to reset")
    ui.note("Your night moves through stages in cycles of roughly 90 minutes. "
            "Deep sleep usually comes early and REM gets longer toward morning.")
    ui.legend()
    ui.chart(hypnogram_fig(night, height=250), key="hyp_today")

# ---------------------------- Sleep ---------------------------------------
with tab_sleep:
    ui.header("Sleep details", ui.fmt_dur(m["tst"]) + " of sleep",
              f"{m['cycles']} sleep cycles · {m['awakenings']} awakenings")
    st.write("")
    ui.tiles([
        ("Total sleep", ui.fmt_dur(m["tst"]), "", "Time asleep in light, deep and REM sleep"),
        ("Time in bed", ui.fmt_dur(m["time_in_bed"]), "", "From first falling asleep to final wake-up"),
        ("Efficiency", f"{m['efficiency']:.0f}", "%", "Share of that time asleep. 85%+ is healthy"),
        ("Awake (WASO)", f"{m['waso']:.0f}", "min", "Wake After Sleep Onset: minutes awake once asleep"),
        ("Restorative", f"{m['restorative_pct']:.0f}", "%", "Deep + REM share, where most recovery happens"),
        ("REM latency", f"{m['rem_latency']:.0f}" if m["rem_latency"] is not None else "–", "min",
         "Time from falling asleep to first dream (REM) period"),
    ])

    ui.section("Hypnogram", "Drag to zoom · use the slider below to scroll")
    ui.note("A hypnogram is a map of your night. Each block is the stage you were in, scored by a "
            "sleep technologist from 30-second slices of brain, eye and muscle activity.")
    mode = st.segmented_control("Stage view", ["Simple", "Clinical (AASM)"], default="Simple",
                                label_visibility="collapsed", key="hyp_mode")
    clinical = mode == "Clinical (AASM)"
    if clinical:
        ui.note("The clinical view splits light sleep into <b>N1</b> (drowsy transition) and "
                "<b>N2</b> (stable light sleep); <b>N3</b> is deep sleep.")
    else:
        ui.legend()
    fig = hypnogram_fig(night, clinical=clinical, height=360)
    fig.update_layout(xaxis_rangeslider=dict(visible=True, thickness=.07, bgcolor="rgba(255,255,255,.03)"))
    ui.chart(fig, key="hyp_detail")

    ui.section("Time in each stage", "Click a legend item to hide it")
    left, right = st.columns([3, 2], gap="large")
    with left:
        ui.stage_breakdown(m["minutes"], m["time_in_bed"])
        st.write("")
        ui.note("<br>".join(f"<b>{g}</b> — {STAGE_EXPLAIN[g]}" for g in LANES))
        with st.expander("Clinical breakdown (AASM stages)"):
            cm = m["clinical_minutes"]
            for c in [0, 1, 2, 3, 4]:
                st.markdown(f"**{CLINICAL_LABELS[c]}** — {cm[c]:.1f} min "
                            f"({cm[c] / m['time_in_bed'] * 100:.1f}%)")
    with right:
        ui.chart(donut_fig(night), key="donut")

# ---------------------------- Brain waves ---------------------------------
with tab_brain:
    ui.header("EEG · Fpz-Cz", "Brain waves by stage",
              "Each sleep stage has a distinct electrical signature")
    st.write("")
    ui.note("The EEG records tiny voltages from the brain through electrodes on the forehead "
            "(Fpz) and the top of the head (Cz). Sleep experts read its rhythm and size to tell "
            "the stages apart, and this page shows what they look at.")
    load_eeg = night.demo or st.session_state.get(f"eeg_{night.key}", False)
    if night.mine and not night.psg_path:
        load_eeg = False
        st.info("This is one of your uploaded nights with sleep stages only. To see its brain "
                "waves, re-upload it on the **Your data** tab together with the raw recording "
                "(PSG .edf).")
    elif not load_eeg:
        st.info("Loading the raw EEG reads the full overnight recording and takes a few seconds"
                + ("." if os.path.exists(night.psg_path or "") else
                   " (the first time, it also downloads about 50 MB from PhysioNet)."))
        if st.button("Load EEG for this night", type="primary"):
            st.session_state[f"eeg_{night.key}"] = True
            st.rerun()
    else:
        with st.spinner("Downloading and reading EEG…" if not night.demo
                        and not os.path.exists(night.psg_path or "") else "Reading EEG and computing spectra…"):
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
            ui.section(f"30-second example · {CLINICAL_LABELS[pick]}", "Drag to zoom into a wave")
            ui.note({0: "Awake: fast, low-amplitude activity. With eyes closed, a steady "
                        "<b>alpha rhythm</b> (8–12 Hz) often shows up.",
                     1: "N1: the alpha rhythm fades and slower <b>theta</b> waves (4–8 Hz) take over "
                        "as you drift off.",
                     2: "N2: look for <b>sleep spindles</b> (short bursts around 13 Hz) and "
                        "<b>K-complexes</b> (single big dips), which help keep you asleep.",
                     3: "N3: large, slow <b>delta waves</b> (0.5–4 Hz). This is the deepest, hardest "
                        "to wake from sleep.",
                     4: "REM: mixed, low-amplitude activity that looks almost awake, even though "
                        "the body's muscles are relaxed."}[pick])
            ui.chart(trace_fig, key="eeg_trace")

            ui.section("Power spectrum", "Click legend items to toggle stages")
            ui.note("This shows how much of each frequency the brain produced, averaged over many "
                    "30-second epochs of each stage. " + BAND_EXPLAIN)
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
                    hovertemplate=f"<b>{CLINICAL_LABELS[c]}</b> · %{{y:.2f}} µV²/Hz<extra></extra>"))
            psd.update_layout(**ui.plot_layout(
                height=340, showlegend=True, hovermode="x unified",
                legend=dict(orientation="h", y=-0.18, font=dict(color=ui.TEXT)),
                xaxis=dict(title="Hz", range=[0.5, 30], showgrid=False),
                yaxis=dict(title="µV²/Hz", type="log")))
            ui.chart(psd, key="psd")

            ui.section("Relative band power", "Click a band in the legend to hide it")
            ui.note("The same spectrum split into bands, as a share of total power. Notice delta "
                    "climbing from Wake to N3, then dropping again in REM.")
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
            ui.chart(bp, key="bandpower")

            # ---- epoch explorer
            ui.section("Walk through the night", "Click the timeline or drag the slider")
            ui.note("Pick any moment of the night to see the actual 30 seconds of EEG recorded "
                    "then, and the stage the scorer gave it.")
            first, last = m["first_epoch"], m["last_epoch"]
            epochs = list(range(first, last + 1))
            if "pending_epoch" in st.session_state:
                st.session_state.epoch_pick = st.session_state.pop("pending_epoch")
            if st.session_state.get("epoch_pick") not in epochs:
                st.session_state.epoch_pick = epochs[len(epochs) // 3]
            ep = st.session_state.epoch_pick

            tl = go.Figure()
            sub = night.hyp[first:last + 1]
            times = [night.epoch_time(i) for i in epochs]
            groups = [CODE_TO_GROUP[int(c)] for c in sub]
            tl.add_trace(go.Scatter(
                x=times, y=[STAGE_LEVEL[g] for g in groups], mode="lines+markers", line_shape="hv",
                line=dict(color="rgba(185,204,255,.55)", width=1.5),
                marker=dict(size=7, color=[ui.STAGE_COLORS[g] for g in groups], opacity=.0001),
                customdata=np.stack([epochs, groups, [clock(x) for x in times]], axis=-1),
                hovertemplate="<b>%{customdata[1]}</b> · %{customdata[2]}<br>click to view<extra></extra>"))
            tl.add_shape(type="line", x0=night.epoch_time(ep), x1=night.epoch_time(ep), y0=-0.4, y1=3.4,
                         line=dict(color="#FFFFFF", width=2))
            tl.update_layout(**ui.plot_layout(
                height=200, hovermode="closest", clickmode="event+select", dragmode=False,
                xaxis=dict(type="date", tickformat="%I %p", fixedrange=True),
                yaxis=dict(tickvals=list(STAGE_LEVEL.values()), ticktext=list(STAGE_LEVEL.keys()),
                           range=[-0.4, 3.4], fixedrange=True, showgrid=False,
                           tickfont=dict(color=ui.TEXT))))
            tev = ui.chart(tl, key="epoch_timeline", on_select="rerun", selection_mode="points")
            try:
                tpts = tev.selection.points if tev else []
            except AttributeError:
                tpts = []
            if tpts:
                cd = tpts[0].get("customdata")
                clicked = int(cd[0]) if cd else epochs[tpts[0]["point_index"]]
                if clicked != ep:
                    st.session_state.pending_epoch = clicked
                    st.session_state.pop("epoch_timeline", None)
                    st.rerun()

            st.select_slider("Moment", options=epochs, key="epoch_pick", label_visibility="collapsed",
                             format_func=lambda i: f"{clock(night.epoch_time(i))} · "
                                                   f"{CLINICAL_LABELS[int(night.hyp[i])]}")
            code = int(night.hyp[ep])
            if night.demo:
                seg, fs = synthetic_trace(code, seed=ep), 100.0
            else:
                sig = cached_signal(night, night.key)
                seg, fs = epoch_trace(sig, ep), sig[1]
            if seg is None:
                st.caption("No EEG was recorded at that moment.")
            else:
                col = ui.CLINICAL_COLORS[code] if code != 3 else "#6F86F0"
                ef = go.Figure(go.Scatter(
                    x=np.arange(len(seg)) / fs, y=seg, mode="lines", line=dict(color=col, width=1.2),
                    hovertemplate="%{x:.2f}s · %{y:.1f} µV<extra></extra>"))
                ef.update_layout(**ui.plot_layout(
                    height=240, title=dict(text=f"{clock(night.epoch_time(ep))} · {CLINICAL_LABELS[code]}",
                                           font=dict(color=ui.TEXT, size=14), x=0.01),
                    margin=dict(l=12, r=12, t=40, b=10),
                    xaxis=dict(title="seconds", showgrid=True, gridcolor="rgba(255,255,255,.04)"),
                    yaxis=dict(title="µV")))
                ui.chart(ef, key="epoch_trace")

# ---------------------------- Trends --------------------------------------
with tab_trends:
    ui.header("Trends", f"{len(nights)} nights", "Click any bar to open that night")
    st.write("")

    subj_ids = sorted({n.subject for n in nights if n.subject is not None}, key=lambda x: (x != YOU, x))
    shown = nights
    if len(subj_ids) > 1:
        chosen = st.multiselect("Subjects", subj_ids, default=subj_ids, key="trend_subjects",
                                format_func=subject_name,
                                help="Pick which people's nights to include.")
        shown = [n for n in nights if n.subject is None or n.subject in chosen] or nights

    scores = [n.metrics["score"] for n in shown]
    avg = lambda f: float(np.mean([f(n.metrics) for n in shown]))
    ui.tiles([
        ("Average score", f"{np.mean(scores):.0f}", "", rating(np.mean(scores))),
        ("Average sleep", ui.fmt_dur(avg(lambda x: x["tst"])), "", "per night, 7–9 h is the target"),
        ("Avg efficiency", f"{avg(lambda x: x['efficiency']):.0f}", "%", "85%+ is healthy"),
        ("Avg awakenings", f"{avg(lambda x: x['awakenings']):.1f}", "", "per night"),
    ])

    METRICS = {
        "Sleep score": (lambda x: x["score"], "", "%{y:.0f}", "Your overall 0–100 score for each night."),
        "Total sleep": (lambda x: x["tst"] / 60, "hours", "%{y:.1f} h",
                        "Hours actually asleep. The shaded band is the healthy 7–9 hour range."),
        "Efficiency": (lambda x: x["efficiency"], "%", "%{y:.0f}%",
                       "Share of the night spent asleep. 85% and above is healthy."),
        "Deep sleep": (lambda x: x["minutes"]["Deep"], "minutes", "%{y:.0f} min",
                       "Minutes of slow-wave sleep, the most physically restorative stage."),
        "REM sleep": (lambda x: x["minutes"]["REM"], "minutes", "%{y:.0f} min",
                      "Minutes of dreaming sleep, which supports memory and mood."),
        "Awakenings": (lambda x: x["awakenings"], "", "%{y:.0f}",
                       "Times you woke up after first falling asleep. Fewer means more consolidated sleep."),
    }
    ui.section("Night by night", "Hover for values · click a bar to open that night")
    metric = st.segmented_control("Metric", list(METRICS), default="Sleep score",
                                  label_visibility="collapsed", key="trend_metric") or "Sleep score"
    fn, unit, fmt, desc = METRICS[metric]
    ui.note(desc + " The dashed line is the average.")
    labels = [n.short for n in shown]
    vals = [fn(n.metrics) for n in shown]
    sfig = go.Figure(go.Bar(
        x=labels, y=vals, customdata=[[n.key, n.label] for n in shown],
        marker=dict(color=[ui.RATING_COLORS[rating(n.metrics["score"])] for n in shown], cornerradius=8,
                    line=dict(width=[3 if n.key == night.key else 0 for n in shown], color="#FFFFFF")),
        hovertemplate=f"<b>%{{customdata[1]}}</b><br>{metric}: {fmt}<extra></extra>"))
    sfig.add_hline(y=float(np.mean(vals)), line=dict(color="rgba(255,255,255,.45)", dash="dash", width=1.5),
                   annotation_text=f"avg {np.mean(vals):.1f}", annotation_font=dict(color=ui.MUTED))
    if metric == "Total sleep":
        sfig.add_hrect(y0=7, y1=9, fillcolor="rgba(158,230,207,.08)", line_width=0)
    sfig.update_layout(**ui.plot_layout(height=320, yaxis=dict(title=unit, showgrid=True),
                                        xaxis=dict(type="category"), clickmode="event+select",
                                        bargap=0.65 if len(shown) < 5 else 0.3))
    ev = ui.chart(sfig, key="score_chart", on_select="rerun", selection_mode="points")
    try:
        pts = ev.selection.points if ev else []
    except AttributeError:
        pts = []
    if pts:
        cd = pts[0].get("customdata")
        clicked = cd[0] if cd else shown[pts[0]["point_index"]].key
        if clicked != night.key:
            st.session_state.pending_night = clicked
            st.session_state.pop("score_chart", None)
            st.rerun()
    st.caption("Bar colour shows each night's score rating: green optimal, blue good, orange needs attention.")

    ui.section("Stages per night", "Click a stage in the legend to hide it")
    ui.note("How each night was split between stages. Hide <b>Light</b> to compare deep and REM "
            "sleep more easily.")
    stk = go.Figure()
    for g in ["Deep", "Light", "REM", "Awake"]:
        stk.add_trace(go.Bar(x=labels, y=[n.metrics["minutes"][g] / 60 for n in shown], name=g,
                             marker=dict(color=ui.STAGE_COLORS[g]),
                             customdata=[n.label for n in shown],
                             hovertemplate=f"<b>{g}</b> · %{{y:.1f}} h<extra></extra>"))
    stk.update_layout(**ui.plot_layout(barmode="stack", height=340, showlegend=True, hovermode="x unified",
                                       legend=dict(orientation="h", y=-0.2, font=dict(color=ui.TEXT)),
                                       xaxis=dict(type="category"), yaxis=dict(title="hours")))
    ui.chart(stk, key="stack")

    ui.section("Deep sleep vs. total sleep", "Each dot is a night · hover for details")
    ui.note("Do longer nights bring more deep sleep? Points higher up had more deep sleep, and "
            "points further right were longer nights.")
    sc = go.Figure()
    groups_by_subj = {}
    for n in shown:
        groups_by_subj.setdefault(n.subject or "Demo", []).append(n)
    palette = ["#B9CCFF", "#C9A2FF", "#9EE6CF", "#F4B998", "#8FB6FF", "#F0A2C8",
               "#E9E6F2", "#6FC3F0", "#FFD98A", "#A98BFF"]
    for i, (sid, ns) in enumerate(sorted(groups_by_subj.items())):
        sc.add_trace(go.Scatter(
            x=[n.metrics["tst"] / 60 for n in ns], y=[n.metrics["minutes"]["Deep"] for n in ns],
            mode="markers", name=subject_name(sid) if sid != "Demo" else "Demo nights",
            marker=dict(size=13, color=palette[i % len(palette)], line=dict(color=ui.BG, width=1.5)),
            customdata=[[n.label, n.metrics["score"]] for n in ns],
            hovertemplate="<b>%{customdata[0]}</b><br>%{x:.1f} h asleep · %{y:.0f} min deep"
                          "<br>score %{customdata[1]}<extra></extra>"))
    sc.update_layout(**ui.plot_layout(height=360, showlegend=len(groups_by_subj) > 1,
                                      legend=dict(orientation="h", y=-0.2, font=dict(color=ui.TEXT)),
                                      xaxis=dict(title="hours asleep", showgrid=True,
                                                 gridcolor="rgba(255,255,255,.05)"),
                                      yaxis=dict(title="deep sleep (min)")))
    ui.chart(sc, key="scatter")

# ---------------------------- Compare -------------------------------------
with tab_compare:
    ui.header("Compare", "Put two nights side by side",
              "See exactly what changed between nights, or against your average")
    st.write("")
    if len(nights) < 2:
        st.caption("Add another night to compare.")
    else:
        if not my_count:
            ui.note("Want to see how <b>your</b> sleep stacks up? Upload a night on the "
                    "<b>Your data</b> tab and it will appear here as Night A.")
        cmp_mode = st.segmented_control("Compare with", ["Another night", "Average of all nights"],
                                        default="Another night", label_visibility="collapsed",
                                        key="cmp_mode") or "Another night"
        ca, cb = st.columns(2)
        k1 = ca.selectbox("Night A", keys, index=keys.index(night.key),
                          format_func=lambda k: by_key[k].label, key=f"cmp_a_{night.key}")
        A = by_key[k1]
        if cmp_mode == "Another night":
            sibling = next((n.key for n in nights if n.subject is not None and n.subject == A.subject
                            and n.key != A.key), None)
            default_b = sibling or keys[(keys.index(k1) - 1) % len(keys)]
            k2 = cb.selectbox("Night B", keys, index=keys.index(default_b),
                              format_func=lambda k: by_key[k].label, key=f"cmp_b_{k1}")
            B = by_key[k2]
            mA, mB, nameA, nameB = A.metrics, B.metrics, A.short, B.short
        else:
            cb.selectbox("Night B", ["Average of all nights"], disabled=True, key="cmp_b_avg")
            B = None
            mA, mB, nameA, nameB = A.metrics, average_metrics(nights), A.short, "Average"

        # One-sentence summary of the biggest differences
        diffs = [
            ("deep sleep", mA["minutes"]["Deep"] - mB["minutes"]["Deep"], "min"),
            ("REM sleep", mA["minutes"]["REM"] - mB["minutes"]["REM"], "min"),
            ("total sleep", mA["tst"] - mB["tst"], "min"),
            ("time awake", mA["waso"] - mB["waso"], "min"),
        ]
        big = sorted(diffs, key=lambda d: -abs(d[1]))[:2]
        parts = [f"<b>{abs(d):.0f} {u} {'more' if d > 0 else 'less'}</b> {nm}" for nm, d, u in big if abs(d) >= 1]
        score_d = mA["score"] - mB["score"]
        summary = (f"<b>{nameA}</b> scored <b>{abs(score_d)} point{'s' if abs(score_d) != 1 else ''} "
                   f"{'higher' if score_d > 0 else 'lower'}</b> than {nameB}" if score_d else
                   f"<b>{nameA}</b> scored the same as {nameB}")
        if parts:
            summary += ", with " + " and ".join(parts) + "."
        else:
            summary += "."
        ui.insight("⇄", summary)
        st.write("")

        with ca:
            ui.rings([dict(value=mA["score"], display=str(mA["score"]), unit="SCORE",
                           name=A.label, tag=rating(mA["score"]), colors=score_colors(mA["score"]))])
        with cb:
            ui.rings([dict(value=mB["score"], display=str(mB["score"]), unit="SCORE",
                           name=B.label if B else f"Average of {len(nights)} nights",
                           tag=rating(mB["score"]), colors=score_colors(mB["score"]))])

        ui.section("Score contributors", "Hover a point · click the legend to hide a night")
        ui.note("The further out a point reaches, the better that part of the night scored. "
                "Where the shapes differ is where the two nights differ.")
        ui.chart(radar_fig([({k: v[0] for k, v in mA["contributors"].items()}, COMPARE_COLORS[0], nameA),
                            ({k: v[0] for k, v in mB["contributors"].items()}, COMPARE_COLORS[1], nameB)]),
                 key="cmp_radar")

        if B is not None:
            ui.section("Hypnograms, lined up", "Drag to zoom · hover to read both nights")
            ui.note("Both nights start at the moment of falling asleep, so you can see whether "
                    "the cycles, deep sleep and REM lined up or drifted apart.")
            ui.chart(overlay_hypnogram_fig([(A, COMPARE_COLORS[0], nameA), (B, COMPARE_COLORS[1], nameB)]),
                     key="cmp_overlay")

        ui.section("Time in each stage", "Click the legend to hide a night")
        cmp = go.Figure()
        for mm, col, nm in [(mA, COMPARE_COLORS[0], nameA), (mB, COMPARE_COLORS[1], nameB)]:
            cmp.add_trace(go.Bar(x=LANES, y=[mm["minutes"][g] for g in LANES], name=nm,
                                 marker=dict(color=col, cornerradius=6),
                                 hovertemplate=f"<b>{nm}</b> · %{{y:.0f}} min<extra></extra>"))
        cmp.update_layout(**ui.plot_layout(barmode="group", height=320, showlegend=True,
                                           hovermode="x unified",
                                           legend=dict(orientation="h", y=-0.15, font=dict(color=ui.TEXT)),
                                           yaxis=dict(title="minutes")))
        ui.chart(cmp, key="cmp")

        def delta(a, b, fmt, better_high=True):
            d = a - b
            if abs(d) < 1e-9:
                return f"<span style='color:{ui.MUTED}'>• same</span>"
            good = (d > 0) == better_high
            arrow = "▲" if d > 0 else "▼"
            col = ui.RATING_COLORS["Optimal"] if good else ui.RATING_COLORS["Pay attention"]
            return f"<span style='color:{col}'>{arrow} {fmt(abs(d))}</span>"

        rows = [
            ("Sleep score", mA["score"], mB["score"], lambda v: f"{v:.0f}", True,
             "Overall 0–100 rating of the night."),
            ("Total sleep", mA["tst"], mB["tst"], ui.fmt_dur, True,
             "Time actually asleep. 7–9 hours is the target."),
            ("Efficiency", mA["efficiency"], mB["efficiency"], lambda v: f"{v:.0f}%", True,
             "Share of the night spent asleep."),
            ("Awakenings", mA["awakenings"], mB["awakenings"], lambda v: f"{v:.0f}", False,
             "Times woken up after first falling asleep. Fewer is better."),
            ("Time awake (WASO)", mA["waso"], mB["waso"], lambda v: f"{v:.0f} min", False,
             "Minutes spent awake after first falling asleep. Less is better."),
            ("Deep sleep", mA["minutes"]["Deep"], mB["minutes"]["Deep"], ui.fmt_dur, True,
             "Slow-wave sleep, when the body recovers."),
            ("REM sleep", mA["minutes"]["REM"], mB["minutes"]["REM"], ui.fmt_dur, True,
             "Dreaming sleep that supports memory and mood."),
            ("Light sleep", mA["minutes"]["Light"], mB["minutes"]["Light"], ui.fmt_dur, None,
             "N1 + N2. Normal, but not as restorative as deep or REM."),
        ]

        def cell_delta(a, b, f, hi):
            if hi is None:
                d = a - b
                return f"<span style='color:{ui.MUTED}'>{'▲' if d > 0 else '▼' if d < 0 else '•'} {f(abs(d))}</span>"
            return delta(a, b, f, hi)

        body = "".join(
            f"<tr><td class='m'><b>{n}</b><div>{why}</div></td>"
            f"<td class='v'>{f(a)}</td><td class='v'>{f(b)}</td><td class='v'>{cell_delta(a, b, f, hi)}</td></tr>"
            for n, a, b, f, hi, why in rows)
        ui.section("The numbers", "Green means A did better, orange means B did")
        ui.show(f"<div class='o-card o-fade'><table class='o-ctable'><tr><th>Metric</th>"
                f"<th>{nameA}</th><th>{nameB}</th><th>Difference</th></tr>{body}</table></div>")

        with st.expander("How the sleep score is calculated"):
            st.markdown(
                "- **Total sleep** (30%) — 100 between 7 and 9 h, −22 per hour short, −15 per hour over\n"
                "- **Efficiency** (15%) — 100 at ≥ 90 %, −3.5 per point below\n"
                "- **Restfulness** (15%) — −3 per awakening beyond 2, −0.6 per WASO minute beyond 10\n"
                "- **REM sleep** (15%) — 100 at 20–25 % of sleep, −4.5 per point outside\n"
                "- **Deep sleep** (15%) — 100 at 13–23 % of sleep, −4.5 per point outside\n"
                "- **Timing** (10%) — 100 when the midpoint is 2–4 AM, −25 per hour outside\n\n"
                f"The original project's simpler quality score for night A is "
                f"**{A.metrics['classic_score']}/100**: it starts at 100 and subtracts penalties for "
                "under 7 h of sleep, more than 5 awakenings and more than 30 minutes awake.")

# ---------------------------- Your data -----------------------------------
with tab_mine:
    ui.header("Your data", "Add your own nights",
              "Upload a night of sleep, then compare it with any other night or the dataset average")
    st.write("")
    ui.note("Most sleep trackers and apps can export your sleep stages. Any of these work:<br>"
            "• <b>CSV with start and end times</b> for each stage, the layout most tracker and "
            "Apple Health exports use<br>"
            "• <b>CSV with a time and a stage on each row</b>, for example one row every 30 seconds<br>"
            "• <b>A plain list</b> with one stage per line, every 30 seconds<br>"
            "• <b>A hypnogram .edf</b> from a sleep lab, in the same format as the Sleep-EDF files<br>"
            "Stages can be called Wake/Awake, N1, N2, N3 and REM, or Light/Core, Deep and REM.")

    sample = next((n for n in nights if not n.mine), None)
    if sample is not None:
        st.download_button("Download a sample file", template_csv(sample), "sample-night.csv",
                           "text/csv", help="A real night in the CSV layout, to use as a template.")

    with st.form("upload_form", clear_on_submit=True, border=False):
        ui.section("Upload a night")
        name = st.text_input("Name this night", placeholder="e.g. Saturday, After workout")
        up_stages = st.file_uploader("Sleep stages", type=["csv", "txt", "tsv", "edf"],
                                     help="CSV/TXT export from a tracker, or a hypnogram .edf")
        up_psg = st.file_uploader("Raw recording (optional)", type=["edf"],
                                  help="A PSG .edf with EEG lets you see this night's brain waves.")
        ui.note("Only needed if your file has no times: when did you go to bed?")
        c1, c2 = st.columns(2)
        bed_date = c1.date_input("Bedtime date", value=dt.date.today() - dt.timedelta(days=1))
        bed_time = c2.time_input("Bedtime", value=dt.time(23, 0))
        submitted = st.form_submit_button("Add night", type="primary")

    if submitted:
        if not up_stages:
            st.warning("Choose a sleep stages file first.")
        else:
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            key = "you-" + dt.datetime.now().strftime("%Y%m%d%H%M%S%f")
            ext = os.path.splitext(up_stages.name)[1].lower() or ".csv"
            hyp_path = os.path.join(UPLOAD_DIR, f"{key}-stages{ext}")
            with open(hyp_path, "wb") as f:
                f.write(up_stages.getbuffer())
            psg_path = ""
            if up_psg:
                psg_path = os.path.join(UPLOAD_DIR, f"{key}-PSG.edf")
                with open(psg_path, "wb") as f:
                    f.write(up_psg.getbuffer())
            clean = re.sub(r"\s+", " ", name or "").strip()[:40]
            entry = {"name": clean or up_stages.name.rsplit(".", 1)[0][:40], "hyp": hyp_path,
                     "psg": psg_path, "start": dt.datetime.combine(bed_date, bed_time).isoformat(),
                     "added": dt.datetime.now().isoformat()}
            problem = None
            try:
                load_uploaded_night(key, entry)
                if psg_path:
                    import mne
                    mne.io.read_raw_edf(psg_path, preload=False, verbose="ERROR")
            except Exception as e:
                problem = str(e) or e.__class__.__name__
            if problem:
                for pth in (hyp_path, psg_path):
                    if pth and os.path.exists(pth):
                        os.remove(pth)
                st.error(f"That file couldn't be read: {problem}")
            else:
                db = load_uploads()
                db[key] = entry
                save_uploads(db)
                st.session_state.pending_night = key
                st.session_state.just_added = key
                st.rerun()

    mine = [n for n in nights if n.mine]
    added = st.session_state.pop("just_added", None)
    if added in by_key:
        n = by_key[added]
        st.success(f"Added **{n.label}**. It's now selected at the top of the page. Open the "
                   "**Compare** tab to see how it stacks up.")

    ui.section("Your nights", f"{len(mine)} uploaded" if mine else "")
    if not mine:
        ui.note("You haven't uploaded any nights yet. Once you do, they'll appear here, at the top "
                "of the night picker and as <b>You</b> on the Trends charts.")
    else:
        if len(mine) > 1:
            ui.note("Tip: on the Compare tab pick two of your own nights to see what changed, or "
                    "choose <b>Average of all nights</b> to compare with everyone.")
        for n in mine:
            mm = n.metrics
            c_info, c_open, c_del = st.columns([6, 1.3, 1.3], vertical_alignment="center")
            c_info.markdown(f"**{n.label}**  \n"
                            f"Score **{mm['score']}** ({rating(mm['score'])}) · {ui.fmt_dur(mm['tst'])} asleep · "
                            f"{mm['efficiency']:.0f}% efficiency"
                            + (" · EEG included" if n.psg_path else ""))
            if c_open.button("Open", key=f"open_{n.key}", width="stretch"):
                st.session_state.pending_night = n.key
                st.rerun()
            if c_del.button("Remove", key=f"del_{n.key}", width="stretch"):
                db = load_uploads()
                entry = db.pop(n.key, {})
                for pth in (entry.get("hyp"), entry.get("psg")):
                    if pth and os.path.exists(pth) and os.path.dirname(os.path.abspath(pth)) == UPLOAD_DIR:
                        os.remove(pth)
                save_uploads(db)
                st.rerun()
