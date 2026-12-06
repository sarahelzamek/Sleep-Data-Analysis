"""
Data loading, sleep metrics and scoring for the dashboard.

Works with Sleep-EDF (PSG + Hypnogram .edf pairs). When no dataset is
available, `demo_nights()` produces realistic synthetic nights so the
interface can still be explored.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass, field

import numpy as np

EPOCH_SEC = 30

# Raw Sleep-EDF stage codes -> internal codes (same as analysis.py)
STAGE_MAP = {
    "Sleep stage W": 0,
    "Sleep stage 1": 1,
    "Sleep stage 2": 2,
    "Sleep stage 3": 3,
    "Sleep stage 4": 3,
    "Sleep stage R": 4,
}

YOU = "You"     # subject id given to nights the user uploads

# Consumer-style grouping used throughout the UI
#   Awake = W, Light = N1 + N2, Deep = N3, REM = R
GROUPS = ["Awake", "REM", "Light", "Deep"]
CODE_TO_GROUP = {0: "Awake", 1: "Light", 2: "Light", 3: "Deep", 4: "REM"}
CLINICAL_LABELS = {0: "Wake", 1: "N1", 2: "N2", 3: "N3", 4: "REM"}


# --------------------------------------------------------------------------
# Night container
# --------------------------------------------------------------------------

@dataclass
class Night:
    key: str
    label: str
    start: dt.datetime            # clock time of hypnogram epoch 0
    hyp: np.ndarray               # stage code per 30 s epoch (0..4)
    psg_path: str | None = None
    hyp_path: str | None = None
    demo: bool = False
    subject: str | None = None    # e.g. "00" for SC4001
    night_no: int | None = None   # 1 or 2 in Sleep-EDF cassette
    nick: str | None = None       # short name for the user's own uploads
    metrics: dict = field(default_factory=dict)

    @property
    def mine(self) -> bool:
        return self.subject == YOU

    @property
    def short(self) -> str:
        """Compact label for chart axes."""
        if self.nick:
            return self.nick
        if self.subject is not None:
            return f"S{self.subject}·N{self.night_no}"
        return self.label

    def epoch_time(self, i: int) -> dt.datetime:
        return self.start + dt.timedelta(seconds=EPOCH_SEC * int(i))


# --------------------------------------------------------------------------
# Hypnogram construction
# --------------------------------------------------------------------------

def edf_start_time(path):
    """Read the recording start (date + time) straight from an EDF header."""
    try:
        with open(path, "rb") as f:
            head = f.read(184).decode("ascii", errors="ignore")
        d, t = head[168:176], head[176:184]
        day, mon, yy = (int(x) for x in d.split("."))
        hh, mi, ss = (int(x) for x in t.split("."))
        year = 1900 + yy if yy >= 85 else 2000 + yy
        return dt.datetime(year, mon, day, hh, mi, ss)
    except (OSError, ValueError):
        return None


def hypnogram_from_annotations(annotations, fallback_start=None):
    """Place stages by onset so gaps / 'Sleep stage ?' / movement keep
    the timeline aligned. Unknown epochs are treated as Wake."""
    onsets = np.asarray(annotations.onset, dtype=float)
    durs = np.asarray(annotations.duration, dtype=float)
    t0 = float(onsets.min()) if len(onsets) else 0.0
    total = int(np.ceil((onsets + durs).max() - t0) // EPOCH_SEC) if len(onsets) else 0
    hyp = np.zeros(max(total, 0), dtype=int)
    for desc, on, du in zip(annotations.description, onsets, durs):
        code = STAGE_MAP.get(desc, 0)
        a = int((on - t0) // EPOCH_SEC)
        b = a + int(du // EPOCH_SEC)
        hyp[a:b] = code

    start = annotations.orig_time or fallback_start
    if start is None:
        start = dt.datetime(2000, 1, 1, 22, 0)
    start = start.replace(tzinfo=None) + dt.timedelta(seconds=t0)
    return hyp, start


def parse_sleep_edf_key(key):
    """'SC4012' -> ('01', 2). Returns (None, None) for other names."""
    m = re.fullmatch(r"S[CT]\d(\d{2})(\d)", key)
    if not m:
        return None, None
    return m.group(1), int(m.group(2))


def load_night_from_hypnogram(key, psg_path, hyp_path):
    import mne
    mne.set_log_level("WARNING")
    ann = mne.read_annotations(hyp_path)
    hyp, start = hypnogram_from_annotations(ann, edf_start_time(hyp_path))
    subject, night_no = parse_sleep_edf_key(key)
    night = Night(key=key, label=key, start=start, hyp=hyp,
                  psg_path=psg_path, hyp_path=hyp_path,
                  subject=subject, night_no=night_no)
    night.metrics = compute_metrics(night)
    date = night.metrics["wake_time"].strftime("%b %d")
    if subject is not None:
        night.label = f"Subject {subject} · Night {night_no} · {date}"
    else:
        night.label = f"{key} · {date}"
    return night


# --------------------------------------------------------------------------
# The user's own uploads (hypnogram as EDF or CSV, optional PSG)
# --------------------------------------------------------------------------

# Stage names used by Sleep-EDF, AASM scoring and common sleep trackers / apps
STAGE_ALIASES = {
    "w": 0, "wake": 0, "awake": 0, "sleep stage w": 0, "inbed": 0, "in bed": 0, "0": 0,
    "n1": 1, "s1": 1, "stage 1": 1, "sleep stage 1": 1, "1": 1,
    "n2": 2, "s2": 2, "stage 2": 2, "sleep stage 2": 2, "2": 2,
    "light": 2, "core": 2, "asleep": 2, "asleepcore": 2, "asleepunspecified": 2,
    "n3": 3, "s3": 3, "s4": 3, "stage 3": 3, "stage 4": 3, "sleep stage 3": 3,
    "sleep stage 4": 3, "deep": 3, "asleepdeep": 3, "sws": 3, "3": 3, "4": 3,
    "rem": 4, "r": 4, "sleep stage r": 4, "asleeprem": 4, "5": 4,
}


def parse_stage(value):
    """Map a stage label to 0=Wake, 1=N1, 2=N2, 3=N3, 4=REM (None if unknown)."""
    v = str(value).strip().lower()
    for prefix in ("hkcategoryvaluesleepanalysis", "sleep_stage_", "stage_"):
        if v.startswith(prefix):
            v = v[len(prefix):]
    if v.endswith(".0"):
        v = v[:-2]
    return STAGE_ALIASES.get(v)


def _find(cols, *names):
    return next((c for c in cols if c in names), None)


def hypnogram_from_table(df, fallback_start, epoch_sec=EPOCH_SEC):
    """Build a 30 s hypnogram from a table of sleep stages.

    Understands three layouts:
      * stage segments with start + end times (most tracker exports)
      * one row per epoch with a time column (each row lasts until the next)
      * one row per 30 s epoch with no times (starts at `fallback_start`)
    """
    import pandas as pd

    df = df.rename(columns=lambda c: str(c).strip().lower().replace("_", " "))
    cols = list(df.columns)
    stage_col = _find(cols, "stage", "sleep stage", "sleepstage", "value", "label",
                      "level", "annotation", "description", "hypnogram")
    if stage_col is None:
        if len(cols) == 1:
            stage_col = cols[0]
        else:
            raise ValueError("Couldn't find a stage column. Name it 'stage'.")
    codes = [parse_stage(v) for v in df[stage_col]]
    unknown = sum(c is None for c in codes)
    if unknown > len(codes) / 2:
        raise ValueError("Most stage labels weren't recognised. Use Wake, N1, N2, N3 and REM "
                         "(or Awake, Light, Deep and REM).")
    codes = [0 if c is None else c for c in codes]

    start_col = _find(cols, "start", "start time", "starttime", "startdate", "begin", "from")
    end_col = _find(cols, "end", "end time", "endtime", "enddate", "stop", "to")
    time_col = _find(cols, "time", "timestamp", "datetime", "date time", "epoch time", "clock")

    def to_time(series):
        t = pd.to_datetime(series, errors="coerce")
        if t.isna().mean() > .5:
            raise ValueError(f"Couldn't read the times in '{series.name}'.")
        try:
            t = t.dt.tz_localize(None)
        except TypeError:
            pass
        return t

    if start_col and end_col:
        starts, ends = to_time(df[start_col]), to_time(df[end_col])
    elif time_col or start_col:
        starts = to_time(df[time_col or start_col])
        step = starts.diff().dt.total_seconds().median()
        step = step if step and step > 0 else epoch_sec
        ends = starts.shift(-1)
        ends.iloc[-1] = starts.iloc[-1] + pd.Timedelta(seconds=step)
    else:
        hyp = np.array(codes, dtype=int)
        return hyp, fallback_start

    keep = ~(starts.isna() | ends.isna())
    starts, ends = starts[keep], ends[keep]
    codes = [c for c, k in zip(codes, keep) if k]
    order = np.argsort(starts.values)
    t0 = starts.min()
    total = int(np.ceil((ends.max() - t0).total_seconds() / epoch_sec))
    if total <= 0 or total > 7 * 24 * 120:
        raise ValueError("The times in this file don't look like a single night.")
    hyp = np.zeros(total, dtype=int)
    for i in order:
        a = int((starts.iloc[i] - t0).total_seconds() // epoch_sec)
        b = max(a + 1, int(round((ends.iloc[i] - t0).total_seconds() / epoch_sec)))
        hyp[a:b] = codes[i]
    return hyp, t0.to_pydatetime()


def read_stage_table(path):
    import pandas as pd
    with open(path, encoding="utf-8-sig", errors="ignore") as f:
        first = f.readline()
    sep = next((d for d in (",", "\t", ";", "|") if d in first), None)
    if sep is None:          # one stage per line
        header = None if parse_stage(first) is not None else "infer"
        df = pd.read_csv(path, header=0 if header else None, encoding="utf-8-sig")
        df.columns = ["stage"]
        return df
    return pd.read_csv(path, sep=sep, encoding="utf-8-sig")


def load_uploaded_night(key, entry):
    """entry: {"name", "hyp", "psg" (optional), "start" (ISO, for CSVs without times)}."""
    hyp_path = entry["hyp"]
    fallback = dt.datetime.fromisoformat(entry["start"]) if entry.get("start") else None
    if hyp_path.lower().endswith(".edf"):
        import mne
        mne.set_log_level("WARNING")
        ann = mne.read_annotations(hyp_path)
        hyp, start = hypnogram_from_annotations(ann, edf_start_time(hyp_path) or fallback)
    else:
        hyp, start = hypnogram_from_table(read_stage_table(hyp_path),
                                          fallback or dt.datetime(2000, 1, 1, 23, 0))
    psg = entry.get("psg") or None
    night = Night(key=key, label=key, start=start, hyp=hyp, psg_path=psg, hyp_path=hyp_path,
                  subject=YOU, nick=f"You·{entry['name']}"[:18])
    night.metrics = compute_metrics(night)
    night.label = f"You · {entry['name']} · {night.metrics['wake_time'].strftime('%b %d')}"
    return night


def template_csv(night):
    """A sample stage file (one row per 30 s epoch) users can copy."""
    names = {0: "Wake", 1: "N1", 2: "N2", 3: "N3", 4: "REM"}
    rows = ["time,stage"]
    for i, c in enumerate(night.hyp):
        rows.append(f"{night.epoch_time(i):%Y-%m-%d %H:%M:%S},{names[int(c)]}")
    return "\n".join(rows) + "\n"


# --------------------------------------------------------------------------
# Dataset discovery
# --------------------------------------------------------------------------

def discover_subjects(folder: str) -> dict:
    """Return {subject: {"psg": path, "hyp": path}} for a Sleep-EDF folder.

    A night only needs its hypnogram to be listed; the PSG path is filled in
    with the standard Sleep-EDF name even if that file hasn't been downloaded
    yet (it is fetched on demand for the EEG views)."""
    subjects = {}
    if not folder or not os.path.isdir(folder):
        return subjects
    files = os.listdir(folder)
    psgs = sorted(f for f in files if f.endswith("-PSG.edf") and os.path.getsize(os.path.join(folder, f)))
    hyps = sorted(f for f in files if f.endswith("-Hypnogram.edf")
                  and os.path.getsize(os.path.join(folder, f)))
    for hyp in hyps:
        subject = hyp[:6]
        psg = next((p for p in psgs if p.startswith(subject)), f"{hyp[:7]}0-PSG.edf")
        subjects[subject] = {
            "psg": os.path.join(folder, psg),
            "hyp": os.path.join(folder, hyp),
        }
    return subjects


# --------------------------------------------------------------------------
# Download from PhysioNet (the dataset is too large to keep in git)
# --------------------------------------------------------------------------

PHYSIONET_INDEX = "https://physionet.org/files/sleep-edfx/1.0.0/sleep-cassette/"
PHYSIONET_FILES = "https://physionet-open.s3.amazonaws.com/sleep-edfx/1.0.0/sleep-cassette/"


def _download(url, dest):
    """Download to a temporary name first so a failed transfer never leaves
    a half-written file behind."""
    import urllib.request
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "sleep-dashboard"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(tmp, dest)


def fetch_hypnograms(folder, n_subjects=10):
    """Download the hypnograms (a few KB each) of the first Sleep-EDF
    cassette subjects. Returns the number of files now present."""
    import urllib.request
    os.makedirs(folder, exist_ok=True)
    req = urllib.request.Request(PHYSIONET_INDEX, headers={"User-Agent": "sleep-dashboard"})
    with urllib.request.urlopen(req, timeout=60) as r:
        listing = r.read().decode("utf-8", errors="ignore")
    wanted = {f"{i:02d}" for i in range(n_subjects)}
    names = sorted({f for f in re.findall(r"SC4\d{3}[A-Z0-9]{2}-Hypnogram\.edf", listing)
                    if f[3:5] in wanted})
    for name in names:
        dest = os.path.join(folder, name)
        if not (os.path.exists(dest) and os.path.getsize(dest)):
            _download(PHYSIONET_FILES + name, dest)
    return len(names)


def ensure_psg(night):
    """Make sure the night's PSG recording is on disk, downloading it from
    PhysioNet if needed (about 50 MB)."""
    path = night.psg_path
    if not path or night.mine or (os.path.exists(path) and os.path.getsize(path)):
        return path
    _download(PHYSIONET_FILES + os.path.basename(path), path)
    return path


# --------------------------------------------------------------------------
# Metrics + scoring
# --------------------------------------------------------------------------

def clock(t: dt.datetime) -> str:
    """12-hour clock without a leading zero (portable across OSes)."""
    return t.strftime("%I:%M %p").lstrip("0")


def _clamp(v, lo=0.0, hi=100.0):
    return float(max(lo, min(hi, v)))


def rating(score: float) -> str:
    if score >= 85:
        return "Optimal"
    if score >= 70:
        return "Good"
    return "Pay attention"


def compute_metrics(night: Night) -> dict:
    hyp = night.hyp
    asleep = np.where(hyp > 0)[0]
    if len(asleep) == 0:
        raise ValueError("No sleep epochs in this hypnogram.")

    first, last = int(asleep[0]), int(asleep[-1])
    period = hyp[first:last + 1]

    minutes = {g: 0.0 for g in GROUPS}
    clinical = {c: 0.0 for c in CLINICAL_LABELS}
    for code in period:
        minutes[CODE_TO_GROUP[int(code)]] += EPOCH_SEC / 60
        clinical[int(code)] += EPOCH_SEC / 60

    tst = sum(minutes[g] for g in ("REM", "Light", "Deep"))
    period_min = len(period) * EPOCH_SEC / 60
    efficiency = tst / period_min * 100 if period_min else 0
    waso = minutes["Awake"]

    # Awakenings: wake runs of >= 1 epoch inside the sleep period
    awakenings = int(np.sum((period[1:] == 0) & (period[:-1] > 0)))

    # Latencies relative to sleep onset
    rem_idx = np.where(period == 4)[0]
    rem_latency = rem_idx[0] * EPOCH_SEC / 60 if len(rem_idx) else None
    deep_idx = np.where(period == 3)[0]
    deep_latency = deep_idx[0] * EPOCH_SEC / 60 if len(deep_idx) else None

    bedtime = night.epoch_time(first)
    wake_time = night.epoch_time(last + 1)
    midpoint = bedtime + (wake_time - bedtime) / 2

    rem_pct = minutes["REM"] / tst * 100 if tst else 0
    deep_pct = minutes["Deep"] / tst * 100 if tst else 0
    light_pct = minutes["Light"] / tst * 100 if tst else 0

    # ---- contributor scores (0-100) -----------------------------------
    hours = tst / 60
    if 7 <= hours <= 9:
        s_total = 100
    elif hours < 7:
        s_total = 100 - (7 - hours) * 22
    else:
        s_total = 100 - (hours - 9) * 15

    s_eff = 100 if efficiency >= 90 else 100 - (90 - efficiency) * 3.5
    s_rest = 100 - max(0, awakenings - 2) * 3 - max(0, waso - 10) * 0.6

    def band(pct, lo, hi, k=4.5):
        if lo <= pct <= hi:
            return 100
        return 100 - (lo - pct if pct < lo else pct - hi) * k

    s_rem = band(rem_pct, 20, 25)
    s_deep = band(deep_pct, 13, 23)

    # Timing: midpoint between 02:00 and 04:00 is ideal
    mid_h = midpoint.hour + midpoint.minute / 60
    if mid_h > 12:
        mid_h -= 24
    off = 0 if 2 <= mid_h <= 4 else min(abs(mid_h - 2), abs(mid_h - 4))
    s_timing = 100 - off * 25

    contributors = {
        "Total sleep": (_clamp(s_total), f"{int(hours)}h {int(round(tst % 60))}m"),
        "Efficiency": (_clamp(s_eff), f"{efficiency:.0f}%"),
        "Restfulness": (_clamp(s_rest), f"{awakenings} wake-ups"),
        "REM sleep": (_clamp(s_rem), f"{rem_pct:.0f}%"),
        "Deep sleep": (_clamp(s_deep), f"{deep_pct:.0f}%"),
        "Timing": (_clamp(s_timing), clock(midpoint)),
    }
    weights = {"Total sleep": .30, "Efficiency": .15, "Restfulness": .15,
               "REM sleep": .15, "Deep sleep": .15, "Timing": .10}
    score = round(sum(contributors[k][0] * w for k, w in weights.items()))

    # Original project's "custom quality score" (kept for reference)
    classic = 100
    classic -= 20 if hours < 6 else 10 if hours < 7 else 0
    classic -= 15 if awakenings > 10 else 5 if awakenings > 5 else 0
    classic -= 20 if waso > 60 else 10 if waso > 30 else 0

    restorative = minutes["REM"] + minutes["Deep"]

    return {
        "first_epoch": first,
        "last_epoch": last,
        "tst": tst,
        "time_in_bed": period_min,
        "efficiency": efficiency,
        "waso": waso,
        "awakenings": awakenings,
        "rem_latency": rem_latency,
        "deep_latency": deep_latency,
        "bedtime": bedtime,
        "wake_time": wake_time,
        "midpoint": midpoint,
        "minutes": minutes,
        "clinical_minutes": clinical,
        "pct": {"REM": rem_pct, "Deep": deep_pct, "Light": light_pct},
        "restorative": restorative,
        "restorative_pct": restorative / tst * 100 if tst else 0,
        "contributors": contributors,
        "score": int(_clamp(score)),
        "classic_score": max(classic, 0),
        "cycles": count_cycles(period),
    }


def count_cycles(period: np.ndarray) -> int:
    """Rough NREM-REM cycle count: number of REM bouts separated by >= 15 min."""
    rem = np.where(period == 4)[0]
    if len(rem) == 0:
        return 0
    gaps = np.diff(rem) > 30   # 30 epochs = 15 min
    return int(1 + gaps.sum())


def segments(hyp: np.ndarray, start_idx: int, end_idx: int):
    """Yield (group, start_epoch, end_epoch) runs in [start_idx, end_idx)."""
    out = []
    if end_idx <= start_idx:
        return out
    cur = CODE_TO_GROUP[int(hyp[start_idx])]
    s = start_idx
    for i in range(start_idx + 1, end_idx):
        g = CODE_TO_GROUP[int(hyp[i])]
        if g != cur:
            out.append((cur, s, i))
            cur, s = g, i
    out.append((cur, s, end_idx))
    return out


# --------------------------------------------------------------------------
# EEG features (needs the PSG file)
# --------------------------------------------------------------------------

BANDS = [
    ("Delta", 0.5, 4), ("Theta", 4, 8), ("Alpha", 8, 12),
    ("Sigma", 12, 15), ("Beta", 15, 30),
]


def load_eeg_signal(night: Night, channel="EEG Fpz-Cz"):
    """Read one EEG channel from the PSG file.

    Returns (data in µV, sampling rate, offset in seconds of hypnogram
    epoch 0 relative to the start of the PSG)."""
    import warnings

    import mne
    mne.set_log_level("WARNING")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        raw = mne.io.read_raw_edf(night.psg_path, preload=False)
    if channel not in raw.ch_names:
        channel = next((c for c in raw.ch_names if c.upper().startswith("EEG")), raw.ch_names[0])
    raw.pick([channel])
    fs = float(raw.info["sfreq"])
    data = raw.get_data()[0] * 1e6          # volts -> microvolts
    meas = raw.info["meas_date"]
    offset = 0.0
    if meas is not None:
        offset = (night.start - meas.replace(tzinfo=None)).total_seconds()
    return data, fs, offset


def epoch_trace(signal, i):
    """30 s of EEG for hypnogram epoch i, or None if outside the recording."""
    data, fs, offset = signal
    spe = int(EPOCH_SEC * fs)
    a = int((offset + i * EPOCH_SEC) * fs)
    if a < 0 or a + spe > len(data):
        return None
    return data[a:a + spe]


def eeg_features(night: Night, signal=None, max_epochs=60, seed=0):
    """Return example 30 s EEG trace and average PSD for each stage."""
    if night.demo or not night.psg_path:
        return synthetic_eeg_features(night, seed=seed)

    from scipy.signal import welch
    if signal is None:
        signal = load_eeg_signal(night)
    fs = signal[1]
    rng = np.random.default_rng(seed)
    out = {}
    for code in CLINICAL_LABELS:
        idx = np.where(night.hyp == code)[0]
        if code == 0:       # only use wake inside the sleep period
            m = night.metrics
            idx = idx[(idx >= m["first_epoch"]) & (idx <= m["last_epoch"])]
            if len(idx) == 0:
                idx = np.where(night.hyp == 0)[0]
        if len(idx) == 0:
            continue

        def seg(i):
            return epoch_trace(signal, i)

        example = seg(idx[len(idx) // 2])
        pick = rng.choice(idx, size=min(max_epochs, len(idx)), replace=False)
        segs = [s for s in (seg(i) for i in pick) if s is not None]
        if example is None or not segs:
            continue
        f, p = welch(np.vstack(segs), fs=fs, nperseg=int(4 * fs), axis=-1)
        keep = (f >= 0.5) & (f <= 30)
        out[code] = {
            "trace": example, "fs": fs,
            "freqs": f[keep], "psd": p.mean(axis=0)[keep],
        }
    return out


def synthetic_trace(code, seed=0):
    """One synthetic 30 s EEG epoch for a stage (demo mode)."""
    return _synthetic_maker(np.random.default_rng(seed))(code)


def synthetic_eeg_features(night: Night, seed=0):
    from scipy.signal import welch
    make = _synthetic_maker(np.random.default_rng(seed + len(night.hyp)))
    fs = 100.0
    out = {}
    for code in CLINICAL_LABELS:
        traces = [make(code) for _ in range(12)]
        f, p = welch(np.vstack(traces), fs=fs, nperseg=int(4 * fs), axis=-1)
        keep = (f >= 0.5) & (f <= 30)
        out[code] = {"trace": traces[0], "fs": fs,
                     "freqs": f[keep], "psd": p.mean(axis=0)[keep]}
    return out


def _synthetic_maker(rng):
    fs = 100.0
    t = np.arange(0, EPOCH_SEC, 1 / fs)

    def pink(n):
        x = np.fft.rfft(rng.standard_normal(n))
        f = np.fft.rfftfreq(n, 1 / fs)
        f[0] = 1
        return np.fft.irfft(x / np.sqrt(f), n)

    def osc(freq, amp, jitter=0.15):
        ph = np.cumsum(2 * np.pi * freq * (1 + jitter * pink(len(t)) / 4) / fs)
        return amp * np.sin(ph)

    def make(code):
        base = pink(len(t)) * 8
        if code == 0:
            return base + osc(10, 18) + rng.standard_normal(len(t)) * 6
        if code == 1:
            return base + osc(6, 14) + osc(10, 5)
        if code == 2:
            sig = base + osc(5, 12)
            for c in rng.uniform(2, 28, 3):            # spindles
                env = np.exp(-((t - c) ** 2) / 0.12)
                sig += env * 28 * np.sin(2 * np.pi * 13 * t)
            c = rng.uniform(5, 25)                     # K-complex
            sig += -70 * np.exp(-((t - c) ** 2) / 0.05) + 45 * np.exp(-((t - c - .45) ** 2) / 0.08)
            return sig
        if code == 3:
            return base * 1.4 + osc(1.2, 60, .3) + osc(0.8, 30, .3)
        if code == 4:
            saw = 18 * (2 * ((t * 3) % 1) - 1) * (rng.random() > .3)
            return base + osc(6, 12) + saw * np.exp(-((t - 15) ** 2) / 40)
        return base

    return make


# --------------------------------------------------------------------------
# Demo data
# --------------------------------------------------------------------------

def _synthetic_hypnogram(rng, quality=1.0):
    """Generate a plausible night: ~4-6 NREM/REM cycles with deep sleep
    front-loaded and REM back-loaded."""
    ep = []
    ep += [0] * int(rng.integers(20, 50))          # in bed, awake
    n_cycles = int(rng.integers(4, 7))
    for c in range(n_cycles):
        frac = c / max(n_cycles - 1, 1)
        ep += [1] * int(rng.integers(4, 12))
        ep += [2] * int(rng.integers(50, 80))
        deep = int(max(0, rng.normal(62 * (1 - frac) ** 1.4 + 4, 8) * quality))
        ep += [3] * deep
        ep += [2] * int(rng.integers(20, 40))
        rem = int(max(6, rng.normal(18 + 40 * frac, 6)))
        ep += [4] * rem
        n_wake = int(rng.poisson(2.2 / quality))
        for _ in range(n_wake):
            pos = int(rng.integers(len(ep) - 60, len(ep)))
            ep[pos:pos] = [0] * int(rng.integers(1, 6 if quality > .8 else 14))
    ep += [1] * 3 + [0] * int(rng.integers(10, 30))
    # Sprinkle N1 transitions
    hyp = np.array(ep)
    flips = rng.random(len(hyp)) < 0.02
    hyp[flips & (hyp == 2)] = 1
    return hyp


def demo_nights(n=7, seed=7) -> list[Night]:
    rng = np.random.default_rng(seed)
    today = dt.date(2026, 12, 6)
    nights = []
    for k in range(n):
        d = today - dt.timedelta(days=n - k)
        quality = float(rng.choice([0.7, 0.9, 1.0, 1.1, 1.2]))
        hyp = _synthetic_hypnogram(rng, quality)
        bed_h = float(rng.normal(23.0, 0.6))
        start = dt.datetime.combine(d, dt.time(0)) + dt.timedelta(hours=bed_h - 0.4)
        key = f"Demo night {k + 1}"
        night = Night(key=key, label=key, start=start, hyp=hyp, demo=True)
        night.metrics = compute_metrics(night)
        night.label = night.metrics["wake_time"].strftime("%a, %b %d")
        nights.append(night)
    return nights
