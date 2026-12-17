"""Generate a SYNTHETIC demo dataset in the real on-device Timeline format.

Everything here is fake: a made-up place at (0, 0), invented stations, invented sleep.
A lag-1 effect of PM2.5 on sleep is planted so the whole pipeline can be exercised end to end.
"""
from __future__ import annotations

import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME, WORK, TZ = (0.0, 0.0), (0.05, 0.03), 7  # WORK is about 6 km from HOME


def _ll(p):
    return f"{p[0]:.6f}°, {p[1]:.6f}°"


def _iso(local):
    return local.strftime("%Y-%m-%dT%H:%M:%S.000") + f"+{TZ:02d}:00"


def _where(local: datetime):
    h = local.hour + local.minute / 60
    if 8 <= h < 8.5 or 17 <= h < 17.5:
        f = ((h - 8) if h < 12 else (h - 17)) / 0.5
        a, b = (HOME, WORK) if h < 12 else (WORK, HOME)
        return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])), "travel"
    return (HOME if (h < 8 or h >= 17.5) else WORK), "stay"


def make_demo(out_dir: str, days: int = 60, seed: int = 0) -> dict:
    rng = random.Random(seed)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 11, 1)
    segs, raw = [], []
    for d in range(days):
        day = start + timedelta(days=d)
        plan = [(0, 8, "visit", HOME), (8, 8.5, "go", None), (8.5, 17, "visit", WORK),
                (17, 17.5, "back", None), (17.5, 24, "visit", HOME)]
        for h0, h1, kind, place in plan:
            t0, t1 = day + timedelta(hours=h0), day + timedelta(hours=h1)
            seg = {"startTime": _iso(t0), "endTime": _iso(t1), "startTimeTimezoneUtcOffsetMinutes": TZ * 60,
                   "endTimeTimezoneUtcOffsetMinutes": TZ * 60}
            if kind == "visit":
                seg["visit"] = {"topCandidate": {"placeLocation": {"latLng": _ll(place)}}}
                segs.append(seg)
            else:
                a, b = (HOME, WORK) if kind == "go" else (WORK, HOME)
                segs.append({**seg, "activity": {"start": {"latLng": _ll(a)}, "end": {"latLng": _ll(b)}}})
                segs.append({**seg, "timelinePath": [
                    {"point": _ll(_where(t0 + timedelta(minutes=m))[0]), "time": _iso(t0 + timedelta(minutes=m))}
                    for m in range(2, 29, 5)]})
        for m in range(0, 24 * 60, 10):
            tl = day + timedelta(minutes=m)
            (lat, lon), _ = _where(tl)
            acc = 5000 if rng.random() < 0.02 else rng.randint(10, 80)
            raw.append({"position": {"LatLng": _ll((lat, lon)), "accuracyMeters": acc, "source": "GPS",
                                     "timestamp": _iso(tl)}})
            if rng.random() < 0.3:
                raw.append({"wifiScan": {"deliveryTime": _iso(tl)}})
    (out / "Timeline.json").write_text(json.dumps({"semanticSegments": segs, "rawSignals": raw, "userLocationProfile": {}}))

    hours = (days + 1) * 24
    t0 = (start - timedelta(hours=TZ)).replace(tzinfo=timezone.utc)
    stations = []
    for (lat, lon), bias, name in (((0.01, 0.0), 0.0, "demo-A"), ((0.06, 0.04), 3.0, "demo-B")):
        ser, noise = {}, 0.0
        for h in range(hours):
            t = t0 + timedelta(hours=h)
            loc_h = (t.hour + TZ) % 24
            noise = 0.8 * noise + rng.gauss(0, 3)
            smoke = 35 if 10 <= (h // 24) % 20 <= 12 else 0
            ser[t.strftime("%Y-%m-%dT%H")] = round(max(2.0, 18 + bias + 8 * math.sin(2 * math.pi * (loc_h - 6) / 24) + noise + smoke), 1)
        stations.append({"lat": lat, "lon": lon, "name": name, "series": ser})
    (out / "field.json").write_text(json.dumps({"type": "stations", "pollutant": "pm25", "units": "ug/m3", "threshold": 15,
                                                "stations": stations, "source": "SYNTHETIC"}))
    daily = {}
    for k, v in stations[0]["series"].items():
        daily.setdefault((datetime.fromisoformat(k + ":00") + timedelta(hours=TZ)).date().isoformat(), []).append(v)
    means = {d: sum(v) / len(v) for d, v in daily.items()}
    lines = ["date,value"]
    for d in range(1, days):
        prev = (start + timedelta(days=d - 1)).date().isoformat()
        lines.append(f"{(start + timedelta(days=d)).date()},{7.6 - 0.05 * means[prev] + rng.gauss(0, 0.25):.2f}")
    (out / "sleep.csv").write_text("\n".join(lines) + "\n")
    (out / "README.txt").write_text("SYNTHETIC demo data (fake place, invented stations and sleep). Not real measurements.\n")
    return {"days": days, "dir": str(out)}
