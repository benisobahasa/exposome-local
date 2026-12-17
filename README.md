# exposome-local

Personal environmental exposure from **your own** location history, computed **on your device**, with an honest confidence level on every number, ready to join with your health data on [Open Humans](https://www.openhumans.org).

> **Status: v0.3 research prototype.** The Timeline parser has been validated on one real Android export (one day, see [docs/VALIDATION_LOG.md](docs/VALIDATION_LOG.md)). Exposure computation is tested on synthetic data only (20 passing tests): it has **not** yet been checked against real station data over a full day or month, the OpenAQ fetcher has not been verified against live responses, and the Open Humans upload has **not** been tested against a live project. See [docs/ROADMAP.md](docs/ROADMAP.md).

## What is verified, and what is not

| Component | Status |
|---|---|
| Timeline.json parser (new on-device format) | Run on one real Android export; legacy formats and iOS exports untested on real files |
| GPX parser (file or folder) | Synthetic tests only |
| Exposure engine, confidence tiers, privacy allow-list, N-of-1 | Synthetic tests only |
| OpenAQ download (`fetch-openaq`) | Mocked tests only; never run against the live API |
| Open Humans upload | Never run against a live project |
| Accuracy of computed exposure | Not validated against any reference |

## What it does

```
Timeline.json / Records.json / .gpx  ──┐
                                        ├─► exposure engine (local) ─► exposure.json
stations or gridded open data  ─────────┘                              (daily or weekly, NO coordinates)
                                                                              │
your own sleep / activity series (CSV) ───────────────────────────────► n1: lagged association + honest CI
```

```bash
pip install -e ".[dev]" && pytest -q
exposome-local run --trace Timeline.json --field field.json --tz-offset 7 --out exposure.json
exposome-local n1 --exposure exposure.json --outcome sleep.csv --max-lag 3
```

`field.json` example: `{"type":"stations","pollutant":"pm25","units":"ug/m3","threshold":15,"stations":[{"lat":-6.2,"lon":106.8,"series":{"2026-03-01T00":21.4}}]}`. Library users can also use `GridField` and `ApparentTempField` (heat). The 15 µg/m³ example threshold follows the WHO 2021 24-hour PM2.5 guideline; verify before you rely on it.

## Validation log (real data)

- **2026-12-12:** first real Android Timeline export parsed (17 segments, 0 failed, 66 points, timezone auto-detected); two bugs found and fixed. Exposure over a full month is still pending. Details: [docs/VALIDATION_LOG.md](docs/VALIDATION_LOG.md).

## Try it without any real data

```bash
exposome-local demo --out demo          # SYNTHETIC: fake place, invented stations, planted effect
exposome-local run --trace demo/Timeline.json --field demo/field.json --use-raw-signals --out demo/exposure.json
exposome-local n1 --exposure demo/exposure.json --outcome demo/sleep.csv --max-lag 3
```

## Try it on real data

Follow [docs/VALIDATION.md](docs/VALIDATION.md): `inspect` your real export, `fetch-openaq` for nearby stations, `run`, then sanity-check by hand.

## The gap this project targets

Plain "location history + air quality" is **not** novel. Prior art found in Dec 2026:

| Prior art | What it does | What it lacks |
|---|---|---|
| Hystad et al. 2022 (Google Location History for environmental health research) | Academic use of location history for exposure | Research protocol, not an open tool for individuals |
| [ExpoApp](https://acuresearchbank.acu.edu.au/download/c1f43fec46a35ce08d3f7182b1cd215782952d13127676ee21c3e13897cd7fc1/1761388/OA_Donaire_Gonzalez_2019_ExpoApp_an_integrated_system_to_assess.pdf) | App + server exposure assessment | Server-side, study-oriented |
| [Air Aware Labs](https://mapsplatform.google.com/intl/en_in/resources/blog/air-aware-labs-charting-a-path-to-cleaner-air-with-the-air-quality-api/) | GPS + Google Air Quality API exposure over time | Closed, server-side, proprietary data |
| [google-maps-timeline-viewer](https://github.com/kurupted/google-maps-timeline-viewer) and similar | Local Timeline parsing/visualisation | No exposure computation |
| [OHDSI GIS](https://ohdsi.github.io/GIS/developer-architecture.html) | Privacy-aware exposure linkage | Clinical OMOP databases, not individuals |

The defensible gap is the **combination** (to our knowledge, as of Dec 2026; please re-check before claiming "first"):

1. **Local-first.** Raw locations never leave the device. Only an allow-listed, coordinate-free series can be exported (`privacy.py`, tested).
2. **Joined with the member's own health streams** on Open Humans, via `n_of_1.py`. Air apps and research tools don't hold your sleep/activity data in the same place.
3. **Uncertainty first.** Every sample carries a confidence tier (station distance or model-derived); long location gaps are *not* guessed; short or autocorrelated series are not over-interpreted (block bootstrap, effective n, Bonferroni across lags).
4. **A new, donatable data type**: coordinate-free exposure series for community studies.

## Privacy model and limits

See [docs/PRIVACY.md](docs/PRIVACY.md). Short version: an exposure series can still act as a weak fingerprint of where you live, so weekly release (`--weekly`) and a minimum-coverage filter are provided, and you should inspect `exposure.json` before sharing.

## Data sources

Use openly licensed data and check each licence yourself (e.g. Copernicus reanalysis/atmosphere services, OpenAQ). Avoid proprietary APIs: this project must stay open source.

## Not medical advice

Outputs are descriptive and personal. They are not diagnoses or health recommendations.

MIT licensed. Copyright (c) 2026 Indah Rohmayani.
