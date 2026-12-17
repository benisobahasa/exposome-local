"""The only code path that produces data meant to leave the device.

Guarantee: the payload is built from an allow-list of keys. Coordinates and
timestamps finer than a day are never representable in it.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict

from .exposure import DayRecord

ALLOWED_TOP = {"schema", "pollutant", "units", "threshold", "granularity", "tz_offset_hours", "days", "generator"}
ALLOWED_DAY = {"date", "mean", "max", "hours_over", "location_coverage", "field_coverage", "confidence_share",
               "mean_stay", "mean_travel", "hours_travel", "low_accuracy_share"}


def _avg(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def weekly(days: list[DayRecord]) -> list[DayRecord]:
    """Coarser release: less fingerprinting risk than daily series."""
    groups: dict[str, list[DayRecord]] = {}
    for d in days:
        y, w, _ = dt.date.fromisoformat(d.date).isocalendar()
        groups.setdefault(f"{y}-W{w:02d}", []).append(d)
    out = []
    for k, g in sorted(groups.items()):
        g = [d for d in g if d.mean is not None]
        if not g:
            continue
        shares: dict[str, float] = {}
        for d in g:
            for c, s in d.confidence_share.items():
                shares[c] = shares.get(c, 0) + s / len(g)
        out.append(DayRecord(k, sum(d.mean for d in g) / len(g), max(d.max for d in g),
                             sum(d.hours_over for d in g) if all(d.hours_over is not None for d in g) else None,
                             sum(d.location_coverage for d in g) / len(g),
                             sum(d.field_coverage for d in g) / len(g), shares,
                             _avg([d.mean_stay for d in g]), _avg([d.mean_travel for d in g]),
                             sum(d.hours_travel for d in g if d.hours_travel is not None) if any(d.hours_travel is not None for d in g) else None,
                             _avg([d.low_accuracy_share for d in g])))
    return out


def assert_safe(p: dict) -> None:
    if set(p) - ALLOWED_TOP:
        raise ValueError(f"unexpected top-level keys: {set(p) - ALLOWED_TOP}")
    for d in p["days"]:
        if set(d) - ALLOWED_DAY:
            raise ValueError(f"unexpected day keys: {set(d) - ALLOWED_DAY}")


def to_payload(days: list[DayRecord], pollutant: str, units: str, threshold: float | None = None,
               tz_offset_hours: float = 0.0, granularity: str = "day", min_location_coverage: float = 0.5) -> dict:
    kept = [d for d in (weekly(days) if granularity == "week" else days)
            if d.mean is not None and d.location_coverage >= min_location_coverage]
    rows = []
    for d in kept:
        r = asdict(d)
        for k in ("mean", "max", "hours_over", "mean_stay", "mean_travel", "hours_travel"):
            r[k] = None if r[k] is None else round(r[k], 1)
        r["location_coverage"], r["field_coverage"] = round(r["location_coverage"], 2), round(r["field_coverage"], 2)
        r["low_accuracy_share"] = None if r["low_accuracy_share"] is None else round(r["low_accuracy_share"], 2)
        r["confidence_share"] = {k: round(v, 2) for k, v in r["confidence_share"].items()}
        rows.append(r)
    p = {"schema": "exposome-local/1", "pollutant": pollutant, "units": units, "threshold": threshold,
         "granularity": granularity, "tz_offset_hours": tz_offset_hours, "days": rows, "generator": "exposome-local 0.3.0"}
    assert_safe(p)
    return p
