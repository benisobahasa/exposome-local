"""Turn a location trace + an environmental field into daily exposure records.

Beyond a plain daily mean this separates time spent *staying* from time spent *travelling*
(commute exposure), interpolates positions along short movement segments instead of freezing
them, and reports how much of the day rests on low-accuracy positions.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import timedelta

from .parsers import Point


@dataclass
class DayRecord:
    date: str
    mean: float | None
    max: float | None
    hours_over: float | None
    location_coverage: float  # share of the day with a usable location
    field_coverage: float  # share of located time for which the field had a value
    confidence_share: dict = field(default_factory=dict)  # share of sampled hours per tier
    mean_stay: float | None = None  # mean while staying at a place
    mean_travel: float | None = None  # mean while moving between places
    hours_travel: float | None = None
    low_accuracy_share: float | None = None  # share of located time resting on positions worse than low_accuracy_m


def _mean(v):
    return sum(v) / len(v) if v else None


def _locate(points, times, dwells, dwell_starts, t, gap, interp_gap):
    """-> (lat, lon, ctx, accuracy_m) or None. Known stays win; short movement gaps are interpolated."""
    j = bisect_right(dwell_starts, t) - 1
    if j >= 0 and t < dwells[j].hold_until:  # a stay covers [start, end): the end instant belongs to what follows
        d = dwells[j]
        return d.lat, d.lon, "stay", d.accuracy_m
    i = bisect_right(times, t) - 1
    if i < 0:
        return None
    p = points[i]
    if t - p.t > gap:
        return None
    if i + 1 < len(points) and not p.hold_until:
        q = points[i + 1]
        span = q.t - p.t
        if timedelta(0) < span <= interp_gap:
            f = (t - p.t) / span
            ctx = "travel" if "travel" in (p.ctx, q.ctx) else p.ctx
            accs = [x for x in (p.accuracy_m, q.accuracy_m) if x is not None]
            return p.lat + f * (q.lat - p.lat), p.lon + f * (q.lon - p.lon), ctx, max(accs) if accs else None
    return p.lat, p.lon, p.ctx, p.accuracy_m


def compute_daily(points: list[Point], fld, tz_offset_hours: float = 0.0, step_hours: float = 1.0,
                  max_gap_hours: float = 3.0, threshold: float | None = None,
                  interp_max_gap_hours: float = 0.5, low_accuracy_m: float = 1000.0) -> list[DayRecord]:
    if not points:
        return []
    times = [p.t for p in points]
    dwells = [p for p in points if p.hold_until]
    dwell_starts = [p.t for p in dwells]
    gap, step, ig = timedelta(hours=max_gap_hours), timedelta(hours=step_hours), timedelta(hours=interp_max_gap_hours)
    t = times[0].replace(minute=0, second=0, microsecond=0)
    acc: dict[str, dict] = {}
    while t <= times[-1]:
        day = (t + timedelta(hours=tz_offset_hours)).date().isoformat()
        a = acc.setdefault(day, {"located": 0, "vals": [], "conf": {}, "stay": [], "travel": [], "tsteps": 0, "low": 0})
        loc = _locate(points, times, dwells, dwell_starts, t, gap, ig)
        if loc is not None:
            lat, lon, ctx, am = loc
            a["located"] += 1
            a["tsteps"] += ctx == "travel"
            a["low"] += am is not None and am > low_accuracy_m
            s = fld.sample(lat, lon, t)
            if s:
                a["vals"].append(s.value)
                a["conf"][s.confidence] = a["conf"].get(s.confidence, 0) + 1
                if ctx in ("stay", "travel"):
                    a[ctx].append(s.value)
        t += step
    per_day = 24 / step_hours
    out = []
    for day, a in sorted(acc.items()):
        v, n, loc_n = a["vals"], len(a["vals"]), a["located"]
        out.append(DayRecord(
            date=day,
            mean=_mean(v),
            max=max(v) if n else None,
            hours_over=(sum(x > threshold for x in v) * step_hours) if (n and threshold is not None) else None,
            location_coverage=min(1.0, loc_n / per_day),
            field_coverage=n / loc_n if loc_n else 0.0,
            confidence_share={k: c / n for k, c in a["conf"].items()},
            mean_stay=_mean(a["stay"]),
            mean_travel=_mean(a["travel"]),
            hours_travel=a["tsteps"] * step_hours if loc_n else None,
            low_accuracy_share=a["low"] / loc_n if loc_n else None,
        ))
    return out
