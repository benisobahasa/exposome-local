"""Turn a location trace + an environmental field into daily exposure records."""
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


def compute_daily(points: list[Point], fld, tz_offset_hours: float = 0.0, step_hours: float = 1.0,
                  max_gap_hours: float = 3.0, threshold: float | None = None) -> list[DayRecord]:
    """Last-observation-carried-forward location, capped at max_gap_hours (no guessing across long gaps)."""
    if not points:
        return []
    times = [p.t for p in points]
    dwells = [p for p in points if p.hold_until]  # known stays, e.g. a visit from 10:50 to 11:42
    dwell_starts = [p.t for p in dwells]
    gap, step = timedelta(hours=max_gap_hours), timedelta(hours=step_hours)
    t = times[0].replace(minute=0, second=0, microsecond=0)
    acc: dict[str, dict] = {}
    while t <= times[-1]:
        day = (t + timedelta(hours=tz_offset_hours)).date().isoformat()
        a = acc.setdefault(day, {"located": 0, "vals": [], "conf": {}})
        j = bisect_right(dwell_starts, t) - 1
        i = bisect_right(times, t) - 1
        if j >= 0 and t <= dwells[j].hold_until:
            loc = dwells[j]  # inside a known stay: trust it even if a path point was logged later
        elif i >= 0 and t - times[i] <= gap:
            loc = points[i]
        else:
            loc = None
        if loc is not None:
            a["located"] += 1
            s = fld.sample(loc.lat, loc.lon, t)
            if s:
                a["vals"].append(s.value)
                a["conf"][s.confidence] = a["conf"].get(s.confidence, 0) + 1
        t += step
    per_day = 24 / step_hours
    out = []
    for day, a in sorted(acc.items()):
        v, n = a["vals"], len(a["vals"])
        out.append(DayRecord(
            date=day,
            mean=sum(v) / n if n else None,
            max=max(v) if n else None,
            hours_over=(sum(x > threshold for x in v) * step_hours) if (n and threshold is not None) else None,
            location_coverage=min(1.0, a["located"] / per_day),
            field_coverage=n / a["located"] if a["located"] else 0.0,
            confidence_share={k: c / n for k, c in a["conf"].items()},
        ))
    return out
