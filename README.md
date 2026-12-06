# Sleep EEG Analysis Dashboard

An interactive sleep-tracker-style dashboard for the
[Sleep-EDF Expanded](https://physionet.org/content/sleep-edfx/1.0.0/) polysomnography database.
It has a dark, ring-based interface with a sleep score, contributors, a hypnogram,
EEG brain-wave spectra, nightly trends and side-by-side comparisons.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

With no dataset, the app opens in **demo mode** with seven synthetic nights so you can explore every screen.

## Use the real data

1. Download the Sleep-EDF Expanded database from PhysioNet (link above, under *Files*).
2. Unzip it into this project folder (so `sleep-edf-database-expanded-1.0.0/sleep-cassette` exists),
   **or** set `SLEEP_EDF_DIR=/path/to/sleep-cassette`, **or** paste the folder path into the sidebar.
3. You can also upload your own PSG + Hypnogram `.edf` pair from the sidebar (**Add a night**).

## Screens

| Tab | What it shows |
| --- | --- |
| **Today** | Sleep score, total sleep and efficiency rings, a personalised insight, six contributor bars and the night's hypnogram |
| **Sleep** | Detailed stats, a zoomable hypnogram (Simple: Awake/REM/Light/Deep, or Clinical: W/N1/N2/N3/REM), time in each stage and a donut |
| **Brain waves** | A 30-second example of the Fpz-Cz EEG for each stage, the power spectrum with frequency bands, and relative band power |
| **Trends** | Score per night (click a bar to open that night), stage hours per night and a two-night comparison |
| **Learn** | What every metric means and exactly how the score is calculated |

## Files

- `app.py`: Streamlit interface
- `ui.py`: theme (CSS) and HTML components such as rings, contributor bars and tiles
- `sleep_core.py`: hypnogram building, metrics, scoring, EEG features and demo data
- `analysis.py`: original analysis helpers (file validation, loading, metrics)
- `main.py`: original stand-alone matplotlib analysis script
