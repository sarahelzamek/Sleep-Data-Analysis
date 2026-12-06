# Sleep EEG Analysis Dashboard

An interactive sleep-tracker-style dashboard for the
[Sleep-EDF Expanded](https://physionet.org/content/sleep-edfx/1.0.0/) polysomnography database.
It has a dark, ring-based interface with a sleep score, contributors, a hypnogram,
EEG brain-wave spectra, nightly trends and side-by-side comparisons. Every chart is
interactive (hover, zoom, pan, legend toggles, PNG download), and each metric is explained
right where it appears.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

The Sleep-EDF data ships with the repository, so the app opens with real recordings
straight away, with no download step. The `sleep-edf-database-expanded-1.0.0/sleep-cassette/`
folder holds the first 10 subjects of the Sleep-EDF Expanded cassette study (20 nights):
each night's hypnogram and its full PSG recording (about 50 MB, used by the **Brain waves** tab).

To use a different Sleep-EDF folder, set `SLEEP_EDF_DIR=/path/to/sleep-cassette` or paste the
folder path into the sidebar. You can also upload your own nights on the **Your data** tab.

## Upload your own nights

Open the **Your data** tab, name the night and upload a sleep stages file. Accepted layouts:

- CSV with `start`/`end` times per stage (most tracker and Apple Health exports)
- CSV with a `time` and `stage` on each row
- A plain list with one stage per line, every 30 seconds
- A hypnogram `.edf` in the Sleep-EDF format

Stages can be named Wake/Awake, N1, N2, N3, REM, or Light/Core, Deep, REM. Adding the raw
PSG `.edf` as well unlocks the **Brain waves** tab for that night. Uploaded nights are labelled
**You**, appear first in the night picker and on the Trends charts, and can be compared with
any dataset night or the average. They're saved in `data/custom_subjects/` (not tracked by git).

## Screens

| Tab | What it shows |
| --- | --- |
| **Today** | A personal greeting, sleep score, total sleep and efficiency rings, a personalised insight, six contributor bars and the night's hypnogram |
| **Sleep** | Detailed stats, a zoomable hypnogram (Simple: Awake/REM/Light/Deep, or Clinical: W/N1/N2/N3/REM), time in each stage and a donut |
| **Brain waves** | A 30-second example of the Fpz-Cz EEG for each stage, the power spectrum with frequency bands, relative band power, and a timeline you can click to see the raw EEG at any moment of the night |
| **Trends** | Pick a metric to chart night by night (click a bar to open that night), filter by subject, stage hours per night and deep sleep vs. total sleep |
| **Compare** | Any two nights (or one night vs. the average): score rings, a contributor radar, lined-up hypnograms, stage minutes and a table of differences |
| **Your data** | Upload your own nights (tracker CSV or `.edf`), download a sample file, open or remove uploads |

## Files

- `app.py`: Streamlit interface
- `ui.py`: theme (CSS) and HTML components such as rings, contributor bars and tiles
- `sleep_core.py`: hypnogram building, metrics, scoring and EEG features
- `sleep-edf-database-expanded-1.0.0/`: the bundled Sleep-EDF recordings
- `analysis.py`: original analysis helpers (file validation, loading, metrics)
- `main.py`: original stand-alone matplotlib analysis script
