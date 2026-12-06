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

On first launch the app downloads the hypnograms of the first 10 Sleep-EDF subjects
(20 nights, a few KB each) from PhysioNet, so it opens with real data. Each night's EEG
recording (about 50 MB) is downloaded the first time you open it on the **Brain waves** tab.
If there's no internet connection, the app falls back to **demo mode** with seven synthetic nights.

## Use the real data

1. Download the Sleep-EDF Expanded database from PhysioNet (link above, under *Files*).
   For a quick start, the first 10 subjects (20 nights, about 1 GB) are enough:

   ```bash
   mkdir -p sleep-edf-database-expanded-1.0.0/sleep-cassette && cd $_
   base=https://physionet-open.s3.amazonaws.com/sleep-edfx/1.0.0/sleep-cassette
   for f in $(curl -sL https://physionet.org/files/sleep-edfx/1.0.0/sleep-cassette/ \
              | grep -oE 'SC40[0-9]{2}[A-Z0-9]{2}-(PSG|Hypnogram)\.edf' | sort -u); do
     curl -sfL -o "$f" "$base/$f"
   done
   ```

2. Unzip it into this project folder (so `sleep-edf-database-expanded-1.0.0/sleep-cassette` exists),
   **or** set `SLEEP_EDF_DIR=/path/to/sleep-cassette`, **or** paste the folder path into the sidebar.
3. You can also upload your own PSG + Hypnogram `.edf` pair from the sidebar (**Add a night**).

## Screens

| Tab | What it shows |
| --- | --- |
| **Today** | A personal greeting, sleep score, total sleep and efficiency rings, a personalised insight, six contributor bars and the night's hypnogram |
| **Sleep** | Detailed stats, a zoomable hypnogram (Simple: Awake/REM/Light/Deep, or Clinical: W/N1/N2/N3/REM), time in each stage and a donut |
| **Brain waves** | A 30-second example of the Fpz-Cz EEG for each stage, the power spectrum with frequency bands, relative band power, and a timeline you can click to see the raw EEG at any moment of the night |
| **Trends** | Pick a metric to chart night by night (click a bar to open that night), filter by subject, stage hours per night and deep sleep vs. total sleep |
| **Compare** | Any two nights (or one night vs. the average): score rings, a contributor radar, lined-up hypnograms, stage minutes and a table of differences |

## Files

- `app.py`: Streamlit interface
- `ui.py`: theme (CSS) and HTML components such as rings, contributor bars and tiles
- `sleep_core.py`: hypnogram building, metrics, scoring, EEG features and demo data
- `analysis.py`: original analysis helpers (file validation, loading, metrics)
- `main.py`: original stand-alone matplotlib analysis script
