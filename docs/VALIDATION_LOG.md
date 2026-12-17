# Validation log

Aggregate results only; no coordinates or place names are recorded here.

## 2026-12-12: first real export (Android, on-device Timeline)
- Format `semanticSegments`; 17 segments (6 path, 6 visit, 5 activity); 0 failed, 0 empty.
- 66 points spanning about 11 hours (07:50 to 18:46 local); UTC offset 420 minutes detected from the file.
- The file also holds `rawSignals` (positions, Wi-Fi scans, activity records), not yet used.
- Location coverage for the day: about 0.46, because recording began that morning and the day was unfinished. A full day is needed before exposure can be computed.
- Bugs found and fixed: timestamp ties and path points inside a stay (see CHANGELOG).
- Not yet done: OpenAQ fetch with a real key, a full day or month of exposure, hand-check against station values, iOS export.

## 2026-12-17: same export, `rawSignals` (aggregates only)
- 3,949 raw positions over 31 local days (about 10-minute median spacing); 28 of 31 days reach at least 90% location coverage, so a month of exposure is computable once station data is available.
- About 86% of positions come from Wi-Fi with typical accuracy of 100 m: coarse, but small next to typical station spacing.
- The export's `speedMetersPerSecond` was 0.0 in every record, so stay/travel is derived from displacement instead.
- Only 2 of the 31 days contain travel; the rest are almost entirely one place. Exposure variation in this month is therefore mostly temporal, not spatial; commute-exposure analysis needs a more mobile period.
- Still not done: OpenAQ data for these dates, hand-check against station values, iOS export. Unknown: how long the device keeps raw signals, so export again soon.
