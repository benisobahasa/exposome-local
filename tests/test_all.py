import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from exposome_local.exposure import compute_daily
from exposome_local.fields import StationField, apparent_temperature
from exposome_local.n_of_1 import lagged_association
from exposome_local.parsers import Point, parse_timeline
from exposome_local.privacy import ALLOWED_DAY, to_payload


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def series(day_start, value, hours=24):
    return {(day_start + timedelta(hours=h)).strftime("%Y-%m-%dT%H"): value for h in range(hours)}


def test_parse_semantic_segments(tmp_path):
    seg = {"semanticSegments": [
        {"startTime": "2026-03-01T00:00:00.000+07:00", "endTime": "2026-03-01T08:00:00.000+07:00",
         "visit": {"topCandidate": {"placeLocation": {"latLng": "-6.2°, 106.8°"}}}},
        {"startTime": "2026-03-01T08:00:00.000+07:00", "endTime": "2026-03-01T09:00:00.000+07:00",
         "timelinePath": [{"point": "-6.3°, 106.9°", "time": "2026-03-01T08:30:00.000+07:00"}]}]}
    f = tmp_path / "Timeline.json"
    f.write_text(json.dumps(seg))
    pts = parse_timeline(f)
    assert len(pts) == 3 and pts[0].t == utc(2026, 2, 28, 17) and pts[0].lat == -6.2


def test_parse_legacy_records(tmp_path):
    f = tmp_path / "Records.json"
    f.write_text(json.dumps({"locations": [{"latitudeE7": -62000000, "longitudeE7": 1068000000,
                                            "timestamp": "2020-01-01T00:00:00Z"}]}))
    assert parse_timeline(f)[0].lon == pytest.approx(106.8)


def test_time_weighting_across_two_places():
    day = utc(2026, 3, 1)
    stations = [{"lat": 0, "lon": 0, "series": series(day, 10)}, {"lat": 10, "lon": 10, "series": series(day, 30)}]
    pts = [Point(day, 0, 0), Point(day + timedelta(hours=12), 10, 10), Point(day + timedelta(hours=23), 10, 10)]
    d = compute_daily(pts, StationField(stations), max_gap_hours=13)[0]
    assert d.mean == pytest.approx(20) and d.location_coverage == 1.0 and d.confidence_share == {"high": 1.0}


def test_long_gap_is_not_guessed():
    day = utc(2026, 3, 1)
    stations = [{"lat": 0, "lon": 0, "series": series(day, 10)}]
    pts = [Point(day, 0, 0), Point(day + timedelta(hours=10), 0, 0)]
    d = compute_daily(pts, StationField(stations), max_gap_hours=3)[0]
    assert d.location_coverage < 0.5
    assert to_payload([d], "pm25", "ug/m3")["days"] == []  # dropped by min coverage


def test_far_station_is_flagged_low_confidence():
    day = utc(2026, 3, 1)
    stations = [{"lat": 0.72, "lon": 0, "series": series(day, 10)}]  # ~80 km away
    s = StationField(stations).sample(0, 0, day)
    assert s.confidence == "low" and 75 < s.distance_km < 85
    assert StationField(stations, max_km=50).sample(0, 0, day) is None


def test_payload_has_no_coordinates():
    day = utc(2026, 3, 1)
    stations = [{"lat": 5, "lon": 5, "series": series(day, 12.34)}]
    pts = [Point(day, 5, 5), Point(day + timedelta(hours=23), 5, 5)]
    for gran in ("day", "week"):
        p = to_payload(compute_daily(pts, StationField(stations), max_gap_hours=24), "pm25", "ug/m3", 15, granularity=gran)
        text = json.dumps(p)
        assert "lat" not in text and "lon" not in text
        assert all(set(d) <= ALLOWED_DAY for d in p["days"]) and p["days"]


def test_apparent_temperature_reference_value():
    assert apparent_temperature(30, 50, 0) == pytest.approx(32.98, abs=0.05)


def _dates(n):
    d0 = datetime(2026, 1, 1).date()
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def test_n1_recovers_planted_lag_and_guards_null():
    rng = np.random.default_rng(1)
    n, ds = 200, _dates(200)
    x = rng.normal(size=n)
    y = 0.5 * rng.normal(size=n)
    y[1:] += -0.6 * x[:-1]
    res = lagged_association(dict(zip(ds, x)), dict(zip(ds, y)), max_lag=3, n_boot=500)["results"]
    best = max(res, key=lambda r: abs(r["rho"]))
    assert best["lag"] == 1 and best["ci_high"] < 0
    null = lagged_association(dict(zip(ds, x)), dict(zip(ds, rng.normal(size=n))), max_lag=3, n_boot=500)["results"]
    assert all(r["ci_low"] <= 0 <= r["ci_high"] for r in null)


def test_n1_refuses_small_samples():
    ds = _dates(10)
    r = lagged_association({d: 1.0 * i for i, d in enumerate(ds)}, {d: 2.0 * i for i, d in enumerate(ds)}, max_lag=1)
    assert all("insufficient" in x["verdict"] for x in r["results"])


def test_known_dwell_is_covered_but_unknown_gap_is_not(tmp_path):
    seg = {"semanticSegments": [{"startTime": "2026-03-01T00:00:00Z", "endTime": "2026-03-01T23:00:00Z",
                                 "visit": {"topCandidate": {"placeLocation": {"latLng": "0.0°, 0.0°"}}}}]}
    f = tmp_path / "Timeline.json"
    f.write_text(json.dumps(seg))
    stations = [{"lat": 0, "lon": 0, "series": series(utc(2026, 3, 1), 10)}]
    d = compute_daily(parse_timeline(f), StationField(stations), max_gap_hours=3)[0]
    assert d.location_coverage == 1.0 and d.mean == pytest.approx(10)


def test_bad_segments_are_skipped_and_reported(tmp_path):
    from exposome_local.parsers import parse_timeline_with_stats
    good = {"startTime": "2026-03-01T00:00:00Z", "endTime": "2026-03-01T02:00:00Z",
            "visit": {"topCandidate": {"placeLocation": {"latLng": "1.0°, 2.0°"}}}}
    bad = {"startTime": "2026-03-01T03:00:00Z", "endTime": "2026-03-01T04:00:00Z", "visit": {"topCandidate": {}}}
    memory = {"startTime": "x", "endTime": "y", "timelineMemory": {"trip": {}}}
    f = tmp_path / "T.json"
    f.write_text(json.dumps({"semanticSegments": [good, bad, memory]}))
    pts, st = parse_timeline_with_stats(f)
    assert len(pts) == 2 and st["failed_segments"] == 1 and st["empty_segments"] == 1
    assert st["kinds"]["timelineMemory"] == 1


def test_openaq_fetch_with_mocked_http(monkeypatch):
    from exposome_local import openaq

    def fake_get(path, key, params=None, retries=4):
        assert key == "k"
        if path == "/v3/locations":
            assert params["parameters_id"] == 2 and params["bbox"].count(",") == 3
            return {"results": [
                {"id": 1, "name": "near", "coordinates": {"latitude": 0.01, "longitude": 0.0},
                 "sensors": [{"id": 11, "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"}}]},
                {"id": 2, "name": "no-pm25", "coordinates": {"latitude": 0.0, "longitude": 0.0},
                 "sensors": [{"id": 12, "parameter": {"id": 7, "name": "o3", "units": "ppb"}}]}]}
        assert path == "/v3/sensors/11/hours"
        rows = [{"value": 20.0, "period": {"datetimeFrom": {"utc": "2026-03-01T05:00:00Z"}}},
                {"value": -999, "period": {"datetimeFrom": {"utc": "2026-03-01T06:00:00Z"}}}]
        return {"results": rows if params["page"] == 1 else []}

    monkeypatch.setattr(openaq, "_get", fake_get)
    pts = [Point(utc(2026, 3, 1), 0.0, 0.0)]
    spec = openaq.build_field(pts, "2026-03-01T00:00:00Z", "2026-03-02T00:00:00Z", "k", bbox=(-1, -1, 1, 1))
    assert [s["name"] for s in spec["stations"]] == ["near"]
    assert spec["stations"][0]["series"] == {"2026-03-01T05": 20.0}  # negative sentinel dropped
    assert StationField(spec["stations"]).sample(0, 0, utc(2026, 3, 1, 5)).confidence == "high"


def test_folder_of_gpx_files_is_merged(tmp_path):
    from exposome_local.parsers import load_trace
    gpx = '<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{}</trkseg></trk></gpx>'
    pt = '<trkpt lat="-6.2" lon="106.8"><time>{}</time></trkpt>'
    (tmp_path / "20261213.gpx").write_text(gpx.format(pt.format("2026-12-13T01:00:00Z")))
    (tmp_path / "20261214.gpx").write_text(gpx.format(pt.format("2026-12-14T01:00:00Z") + pt.format("2026-12-14T02:00:00Z")))
    pts = load_trace(tmp_path)
    assert len(pts) == 3 and pts[0].t < pts[-1].t


def test_tie_at_same_timestamp_keeps_the_dwell(tmp_path):
    from exposome_local.parsers import detect_tz_offset
    act = {"startTime": "2026-03-01T09:00:00Z", "endTime": "2026-03-01T10:00:00Z", "startTimeTimezoneUtcOffsetMinutes": 420,
           "activity": {"start": {"latLng": "1.0°, 1.0°"}, "end": {"latLng": "2.0°, 2.0°"}}}
    vis = {"startTime": "2026-03-01T10:00:00Z", "endTime": "2026-03-01T14:00:00Z", "startTimeTimezoneUtcOffsetMinutes": 420,
           "visit": {"topCandidate": {"placeLocation": {"latLng": "2.0°, 2.0°"}}}}
    f = tmp_path / "T.json"
    f.write_text(json.dumps({"semanticSegments": [vis, act]}))
    at_tie = [p for p in parse_timeline(f) if p.t == utc(2026, 3, 1, 10)]
    assert at_tie[-1].hold_until is not None
    assert detect_tz_offset(f) == 7.0


def test_path_point_inside_a_stay_does_not_cancel_the_stay():
    day = utc(2026, 3, 1)
    stay = Point(day, 0, 0, hold_until=day + timedelta(hours=8))
    pts = [stay, Point(day + timedelta(minutes=1), 0, 0), Point(day + timedelta(hours=9), 0, 0)]
    d = compute_daily(pts, StationField([{"lat": 0, "lon": 0, "series": series(day, 10)}]), max_gap_hours=1)[0]
    assert d.location_coverage == pytest.approx(9 / 24, abs=0.01) and d.mean == pytest.approx(10)


def test_position_is_interpolated_along_short_movement_segments():
    day = utc(2026, 3, 1)
    # A at lat 0, B at lat 0.1 (~11 km); stations sit on each end so value reveals where we are
    stations = [{"lat": 0.0, "lon": 0, "series": series(day, 10)}, {"lat": 0.1, "lon": 0, "series": series(day, 30)}]
    pts = [Point(day, 0.0, 0, ctx="travel"), Point(day + timedelta(minutes=30), 0.1, 0, ctx="travel")]
    d = compute_daily(pts, StationField(stations, max_km=100), step_hours=0.1, interp_max_gap_hours=0.5)[0]
    assert 12 < d.mean < 28 and d.mean_travel == pytest.approx(d.mean)  # in between, not frozen at the start


def test_stay_and_travel_means_are_separated(tmp_path):
    from exposome_local.synth import make_demo
    make_demo(str(tmp_path), days=3)
    from exposome_local.parsers import load_trace
    f = json.loads((tmp_path / "field.json").read_text())
    days = compute_daily(load_trace(tmp_path / "Timeline.json", use_raw=True), StationField(f["stations"]),
                         tz_offset_hours=7, step_hours=0.25)
    d = next(x for x in days if x.location_coverage > 0.9)
    assert d.mean_stay is not None and d.mean_travel is not None and 0.9 < d.hours_travel < 1.1


def test_inaccurate_raw_positions_are_skipped(tmp_path):
    from exposome_local.parsers import parse_timeline_with_stats
    raw = [{"position": {"LatLng": "1.0°, 1.0°", "accuracyMeters": a, "timestamp": f"2026-03-01T0{i}:00:00Z"}}
           for i, a in enumerate((20, 5000, 50))]
    f = tmp_path / "T.json"
    f.write_text(json.dumps({"semanticSegments": [], "rawSignals": raw + [{"wifiScan": {}}]}))
    pts, st = parse_timeline_with_stats(f, use_raw=True, max_accuracy_m=2000)
    assert len(pts) == 2 and st["raw_skipped_inaccurate"] == 1 and parse_timeline_with_stats(f)[0] == []


def test_demo_pipeline_end_to_end_recovers_planted_lag(tmp_path):
    from exposome_local.cli import main
    main(["demo", "--out", str(tmp_path), "--days", "60"])
    main(["run", "--trace", str(tmp_path / "Timeline.json"), "--field", str(tmp_path / "field.json"),
          "--use-raw-signals", "--out", str(tmp_path / "exposure.json")])
    p = json.loads((tmp_path / "exposure.json").read_text())
    assert len(p["days"]) >= 55 and "lat" not in json.dumps(p) and p["days"][5]["mean_travel"] is not None
    exp = {d["date"]: d["mean"] for d in p["days"]}
    out = {l.split(",")[0]: float(l.split(",")[1]) for l in (tmp_path / "sleep.csv").read_text().splitlines()[1:]}
    res = lagged_association(exp, out, max_lag=3, n_boot=400)["results"]
    best = max((r for r in res if "rho" in r), key=lambda r: abs(r["rho"]))
    assert best["lag"] == 1 and best["rho"] < 0 and best["ci_high"] < 0


def test_raw_positions_are_labelled_from_displacement_not_the_speed_field(tmp_path):
    from exposome_local.parsers import parse_timeline_with_stats
    pos = [("00:00", "0.0°, 0.0°"), ("00:05", "0.05°, 0.0°"), ("00:10", "0.05°, 0.0001°")]  # ~5.5 km in 5 min, then still
    raw = [{"position": {"LatLng": ll, "accuracyMeters": 20, "speedMetersPerSecond": 0.0,
                         "timestamp": f"2026-03-01T{hm}:00Z"}} for hm, ll in pos]
    f = tmp_path / "T.json"
    f.write_text(json.dumps({"semanticSegments": [], "rawSignals": raw}))
    pts, _ = parse_timeline_with_stats(f, use_raw=True)
    assert [p.ctx for p in pts] == ["travel", "travel", "stay"]
