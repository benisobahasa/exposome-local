# Changelog

## 0.3.0 – uses the whole real export

Driven by the first real Android export, which holds a month of `rawSignals` positions beyond the one day of Timeline segments.

### Added
- `--use-raw-signals`: dense positions with reported accuracy; inaccurate ones are skipped (default limit 2000 m).
- Stay vs travel: daily `mean_stay`, `mean_travel`, `hours_travel` (commute exposure). Raw positions are labelled from displacement between neighbours, because the export's own speed field was all zeros.
- Movement is interpolated along short gaps (<= 30 min) instead of frozen at the last point; sampling step is configurable (`--step-minutes`, default 15).
- `low_accuracy_share`: how much of a day rests on positions worse than 1 km.
- `exposome-local demo`: a SYNTHETIC 60-day dataset (fake place, invented stations, planted lag-1 effect on sleep) to try the whole pipeline.

### Changed
- A stay now covers [start, end): its end instant belongs to what follows. Timestamp ties are ordered deterministically (stay, then travel, then the point carrying a stay).
- Allow-listed payload fields extended with the four new aggregates (still no coordinates; tested).

### Tests
20 passing.

## 0.2.0 – first real-data validation

Validated the Timeline parser on one real on-device Android export (one day, 17 segments, 66 points, 0 failures).

### Fixed (found with the real export)
- Points sharing one timestamp (an activity ending exactly when the next visit starts) were ordered arbitrarily and could drop a known stay. Points that carry a stay now sort last.
- A path point logged shortly after a visit started could cancel that stay. A known stay now takes priority over later path points while the time is inside it.
- `inspect` reported a false 3-hour gap; it now measures gaps against the end of known stays.

### Added
- `inspect`: parse diagnostics for a real export (no coordinates printed).
- `fetch-openaq`: hourly PM2.5 from OpenAQ v3 into `field.json` (response shape not yet verified live; the bbox you send reveals your rough area, so use a coarse one).
- Folder-of-GPX input (e.g. one GPSLogger file per day) for `--trace`.
- UTC offset auto-detected from the Timeline file (`--tz-offset` is now optional).
- `run` prints a per-day table and a summary.
- Segment-level error reporting instead of aborting on the first bad segment.
- `docs/VALIDATION.md` (checklist) and `docs/VALIDATION_LOG.md` (first result).

### Tests
15 passing (synthetic fixtures plus mocked OpenAQ responses).

## 0.1.0
Initial prototype: parsers, confidence-tagged fields, daily/weekly engine, privacy allow-list, N-of-1 module, CLI.
