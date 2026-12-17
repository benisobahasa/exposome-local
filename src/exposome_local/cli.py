from __future__ import annotations

import argparse
import csv
import json
import sys

from . import openaq
from .exposure import compute_daily
from .fields import GridField, StationField
from .n_of_1 import lagged_association
from .parsers import detect_tz_offset, load_trace, parse_timeline_with_stats
from .privacy import to_payload


def load_field(spec: dict):
    if spec["type"] == "stations":
        return StationField(spec["stations"], max_km=spec.get("max_km", 100.0))
    if spec["type"] == "grid":
        return GridField(spec["lat0"], spec["lon0"], spec["step_deg"], spec["values"])
    raise ValueError(f"unknown field type {spec['type']!r}")


class _Null:
    def sample(self, *_):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="exposome-local", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="compute exposure locally; writes a coordinate-free file")
    r.add_argument("--trace", required=True, help="Timeline.json, a .gpx file, or a folder of .gpx files")
    r.add_argument("--field", required=True, help="field JSON (stations or grid)")
    r.add_argument("--tz-offset", type=float, default=None, help="hours from UTC; default: detected from the file, else 0")
    r.add_argument("--weekly", action="store_true", help="release weekly aggregates only")
    r.add_argument("--step-minutes", type=float, default=15.0, help="sampling step along your path")
    r.add_argument("--use-raw-signals", action="store_true", help="also use rawSignals positions (denser, with accuracy)")
    r.add_argument("--min-coverage", type=float, default=0.5)
    r.add_argument("--out", default="exposure.json")
    i = sub.add_parser("inspect", help="check how well your real export parses (prints no coordinates)")
    i.add_argument("--trace", required=True)
    i.add_argument("--use-raw-signals", action="store_true")
    i.add_argument("--tz-offset", type=float, default=None, help="hours from UTC; default: detected from the file, else 0")
    dm = sub.add_parser("demo", help="write a SYNTHETIC demo dataset (fake place) to try the whole pipeline")
    dm.add_argument("--out", default="demo")
    dm.add_argument("--days", type=int, default=60)
    f = sub.add_parser("fetch-openaq", help="download hourly PM2.5 from OpenAQ into field.json (uses the network)")
    f.add_argument("--trace", required=True)
    f.add_argument("--start", required=True, help="e.g. 2026-11-01")
    f.add_argument("--end", required=True, help="e.g. 2026-12-01")
    f.add_argument("--bbox", help="min_lon,min_lat,max_lon,max_lat; use a COARSE box (city/province)")
    f.add_argument("--max-stations", type=int, default=8)
    f.add_argument("--out", default="field.json")
    n = sub.add_parser("n1", help="lagged association with your own outcome series")
    n.add_argument("--exposure", required=True)
    n.add_argument("--outcome", required=True, help="CSV with columns date,value")
    n.add_argument("--max-lag", type=int, default=3)
    a = ap.parse_args(argv)

    if a.cmd == "demo":
        from .synth import make_demo
        make_demo(a.out, a.days)
        print(f"SYNTHETIC data written to {a.out}/. Try:\n  exposome-local run --trace {a.out}/Timeline.json "
              f"--field {a.out}/field.json --use-raw-signals --out {a.out}/exposure.json\n  exposome-local n1 "
              f"--exposure {a.out}/exposure.json --outcome {a.out}/sleep.csv --max-lag 3")
        return 0
    if a.cmd in ("inspect", "run"):
        if a.tz_offset is None:
            a.tz_offset = (detect_tz_offset(a.trace) if a.trace.lower().endswith(".json") else None) or 0.0
            print(f"using UTC offset {a.tz_offset:+g} h (detected from file, else 0)", file=sys.stderr)
    if a.cmd == "inspect":
        if a.trace.lower().endswith(".json"):
            pts, st = parse_timeline_with_stats(a.trace, use_raw=a.use_raw_signals)
        else:
            pts, st = load_trace(a.trace), {"format": "gpx (file or folder)"}
        days = compute_daily(pts, _Null(), a.tz_offset)
        good = [d for d in days if d.location_coverage >= 0.5]
        gaps, cover_end = [], None
        for pt in pts:
            if cover_end is not None and pt.t > cover_end:
                gaps.append((pt.t - cover_end).total_seconds() / 3600)
            cover_end = max(cover_end or pt.t, pt.hold_until or pt.t)
        print(json.dumps({**st, "points": len(pts), "first": pts[0].t.isoformat() if pts else None,
                          "last": pts[-1].t.isoformat() if pts else None, "days_in_span": len(days),
                          "days_with_>=50%_location_coverage": len(good),
                          "longest_gap_hours": round(max(gaps), 1) if gaps else None}, indent=1))
        return 0
    if a.cmd == "fetch-openaq":
        pts = load_trace(a.trace)
        bbox = tuple(float(x) for x in a.bbox.split(",")) if a.bbox else None
        if bbox is None:
            print("WARNING: no --bbox given; the box derived from your trace is sent to OpenAQ and reveals roughly "
                  "where you have been. Prefer a coarse --bbox.", file=sys.stderr)
        spec = openaq.build_field(pts, a.start + "T00:00:00Z", a.end + "T00:00:00Z", openaq.api_key(), bbox,
                                  max_stations=a.max_stations)
        json.dump(spec, open(a.out, "w", encoding="utf-8"))
        print(f"wrote {a.out}: {len(spec['stations'])} stations with data")
        return 0
    if a.cmd == "run":
        spec = json.load(open(a.field, encoding="utf-8"))
        pts = load_trace(a.trace, use_raw=a.use_raw_signals)
        days = compute_daily(pts, load_field(spec), a.tz_offset, step_hours=a.step_minutes / 60,
                             threshold=spec.get("threshold"))
        payload = to_payload(days, spec["pollutant"], spec["units"], spec.get("threshold"), a.tz_offset,
                             "week" if a.weekly else "day", a.min_coverage)
        json.dump(payload, open(a.out, "w", encoding="utf-8"), indent=1)
        print(f"wrote {a.out}: {len(payload['days'])} {payload['granularity']} records, no coordinates")
        rows = payload["days"]
        for d in rows:
            print(f"{d['date']}  mean {d['mean']:>6}  max {d['max']:>6}  over {d['hours_over']}h  "
                  f"cov {d['location_coverage']}/{d['field_coverage']}  stay {d['mean_stay']} travel {d['mean_travel']} "
                  f"({d['hours_travel']}h)  lowacc {d['low_accuracy_share']}  conf {d['confidence_share']}")
        thr = spec.get("threshold")
        if rows:
            over = sum(d["mean"] > thr for d in rows) if thr is not None and a.weekly is False else None
            print(f"SUMMARY: {len(rows)} of {len(days)} days kept; overall mean "
                  f"{sum(d['mean'] for d in rows) / len(rows):.1f} {payload['units']}; days above {thr}: {over}")
    else:
        p = json.load(open(a.exposure, encoding="utf-8"))
        if p["granularity"] != "day":
            sys.exit("n1 needs daily exposure (run without --weekly)")
        exp = {d["date"]: d["mean"] for d in p["days"]}
        out = {row["date"]: float(row["value"]) for row in csv.DictReader(open(a.outcome, encoding="utf-8"))}
        print(json.dumps(lagged_association(exp, out, a.max_lag), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
