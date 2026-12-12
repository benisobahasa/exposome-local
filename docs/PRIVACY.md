# Privacy model

**Protected:** raw coordinates and sub-day timestamps. Parsing and computation run locally; `privacy.to_payload` is the only export path and builds output from an allow-list (`ALLOWED_TOP`, `ALLOWED_DAY`), so coordinates cannot be represented in it. `tests/test_all.py::test_payload_has_no_coordinates` enforces this.

**Not fully protected (known limits):**
- A daily exposure series correlates with where you live and travel. Use `--weekly`, review the file, and share only with projects you trust.
- `tz_offset_hours` is released and is itself a coarse location hint. Consider releasing UTC.
- Local files (Timeline.json) stay on your disk; protect your device.
- Inputs are parsed with the standard library; only open files you exported yourself.

**Design rule for contributors:** any new output field must be added to the allow-list deliberately, with a test.
