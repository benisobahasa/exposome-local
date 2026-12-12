# Validation checklist: one real month

Goal: confirm the parser works on **your real export** and compute one month of PM2.5 exposure from nearby stations.

1. **Export Timeline** (per Google's help page; Timeline must have been switched on, otherwise there is nothing to export).
   - Android: *Settings app* (not the Maps app) → Location → Location services → Timeline → **Export Timeline data** → Continue → choose where to save → Save.
   - iPhone: *Google Maps app* → profile picture → Settings → Location & Privacy → **Export Timeline data** → Save to Files (the file is named `location-history.json`).
   Move the file to your computer.
   No Timeline data? Log with an Android GPS logger app instead (e.g. GPSLogger) and point `--trace` at the .gpx file or at the folder of daily .gpx files. Keep it out of git (`*.json` is git-ignored) and never send the raw file to anyone; share only the output of `inspect`.
2. **Inspect:** `exposome-local inspect --trace Timeline.json --tz-offset 7`
   - `format` should be `semanticSegments`; `failed_segments` should be ~0; check `days_with_>=50%_location_coverage`.
   - If `failed_segments` is high, send the `errors` block (no coordinates in it) and the parser gets fixed.
3. **Get station data** (the only networked step). Create an OpenAQ API key, then:
   `export OPENAQ_API_KEY=...`
   `exposome-local fetch-openaq --trace Timeline.json --start 2026-11-01 --end 2026-12-01 --bbox MIN_LON,MIN_LAT,MAX_LON,MAX_LAT`
   Use a coarse bbox (whole city or province): the box and sensor IDs reveal roughly where you were. Check the licence of each provider whose data you use.
4. **Compute:** `exposome-local run --trace Timeline.json --field field.json --tz-offset 7 --out exposure.json`
   Read the per-day lines: `cov a/b` is location coverage / field coverage; `conf` is the confidence mix.
5. **Sanity-check** three days by hand: look up the station's values for that day and compare with `mean`. Note how far the station was (`confidence`).
6. **Record the result** (days kept, share of high-confidence hours, anything surprising) in the README or an issue. That is your evidence for the grant form.

Known unknowns: OpenAQ response field names (handled defensively, unverified live) and real Timeline quirks (iOS exports, device differences).
