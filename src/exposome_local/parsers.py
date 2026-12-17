"""Location-trace parsers. Everything runs on the user's device; nothing is sent anywhere.

Formats are implemented from documentation and community knowledge of Google's
on-device Timeline export and legacy Takeout files. The new on-device format has been run on one real Android export
(one day); legacy and iOS formats are tested on synthetic fixtures only (see README).
"""
from __future__ import annotations

import json
import re
import warnings
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .fields import haversine_km


@dataclass(frozen=True)
class Point:
    t: datetime  # timezone-aware, UTC
    lat: float
    lon: float
    hold_until: datetime | None = None  # known dwell: location valid until this time
    accuracy_m: float | None = None  # reported horizontal accuracy (raw signals only)
    ctx: str | None = None  # "stay" | "travel" | None (unknown)


_DEG = re.compile(r"(-?\d+(?:\.\d+)?)\s*°?\s*,\s*(-?\d+(?:\.\d+)?)")


def _latlng(s: str) -> tuple[float, float]:
    m = _DEG.search(s)
    if not m:
        raise ValueError(f"unrecognised coordinate: {s!r}")
    return float(m.group(1)), float(m.group(2))


def _ts(v) -> datetime:
    if isinstance(v, (int, float)) or str(v).isdigit():
        v = float(v)
        v = v / 1000 if v > 1e11 else v
        return datetime.fromtimestamp(v, tz=timezone.utc)
    d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _from_segment(seg: dict) -> list[Point]:
    out = [Point(_ts(p["time"]), *_latlng(p["point"]), ctx="travel") for p in seg.get("timelinePath", [])]
    if seg.get("visit"):
        lat, lon = _latlng(seg["visit"]["topCandidate"]["placeLocation"]["latLng"])
        end = _ts(seg["endTime"])
        out += [Point(_ts(seg["startTime"]), lat, lon, hold_until=end, ctx="stay"), Point(end, lat, lon, ctx="stay")]
    if seg.get("activity"):
        for k, tk in (("start", "startTime"), ("end", "endTime")):
            out.append(Point(_ts(seg[tk]), *_latlng(seg["activity"][k]["latLng"]), ctx="travel"))
    return out


def _from_legacy_records(locs: list[dict]) -> list[Point]:
    return [
        Point(_ts(l.get("timestamp") or l["timestampMs"]), l["latitudeE7"] / 1e7, l["longitudeE7"] / 1e7)
        for l in locs
    ]


def _from_timeline_objects(objs: list[dict]) -> list[Point]:
    out = []
    for o in objs:
        if "placeVisit" in o:
            v = o["placeVisit"]
            loc, d = v["location"], v["duration"]
            end = _ts(d["endTimestamp"])
            lat, lon = loc["latitudeE7"] / 1e7, loc["longitudeE7"] / 1e7
            out += [Point(_ts(d["startTimestamp"]), lat, lon, hold_until=end, ctx="stay"), Point(end, lat, lon, ctx="stay")]
        elif "activitySegment" in o:
            a = o["activitySegment"]
            d, s, e = a["duration"], a["startLocation"], a["endLocation"]
            out.append(Point(_ts(d["startTimestamp"]), s["latitudeE7"] / 1e7, s["longitudeE7"] / 1e7, ctx="travel"))
            out.append(Point(_ts(d["endTimestamp"]), e["latitudeE7"] / 1e7, e["longitudeE7"] / 1e7, ctx="travel"))
    return out


def _classify_by_movement(pts: list[Point], max_dt_s: float = 900.0, travel_ms: float = 1.5) -> list[Point]:
    """Label raw positions stay/travel from displacement between neighbours.

    The export's own speed field was all zeros in the first real file, so it is not used.
    """
    def speed(a: Point, b: Point):
        dt = (b.t - a.t).total_seconds()
        return None if dt <= 0 or dt > max_dt_s else haversine_km(a.lat, a.lon, b.lat, b.lon) * 1000 / dt

    out = []
    for i, p in enumerate(pts):
        v = speed(pts[i - 1], p) if i else None
        if v is None and i + 1 < len(pts):
            v = speed(p, pts[i + 1])
        out.append(p if v is None else Point(p.t, p.lat, p.lon, p.hold_until, p.accuracy_m, "travel" if v > travel_ms else "stay"))
    return out


def _from_raw_signals(raw: list, max_accuracy_m: float) -> tuple[list[Point], int]:
    """rawSignals[].position entries; positions less accurate than max_accuracy_m are skipped."""
    out, skipped = [], 0
    for r in raw:
        pos = r.get("position") if isinstance(r, dict) else None
        if not pos:
            continue
        try:
            acc = pos.get("accuracyMeters")
            if acc is not None and acc > max_accuracy_m:
                skipped += 1
                continue
            out.append(Point(_ts(pos["timestamp"]), *_latlng(pos["LatLng"]), accuracy_m=acc))
        except (KeyError, ValueError, TypeError):
            skipped += 1
    return _classify_by_movement(sorted(out, key=lambda p: p.t)), skipped


def _sorted(pts: list[Point]) -> list[Point]:
    # Ties are common in real exports (an activity ends exactly when the next visit starts).
    # Put the point that carries a known dwell last, and travel after stay, so the later segment wins a tie.
    return sorted(set(pts), key=lambda p: (p.t, p.hold_until is not None, p.ctx == "travel"))


def detect_tz_offset(path) -> float | None:
    """Most common UTC offset (hours) recorded in a new-format Timeline export, if present."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    segs = data if isinstance(data, list) else data.get("semanticSegments", []) if isinstance(data, dict) else []
    offs: dict[int, int] = {}
    for s in segs:
        for k in ("startTimeTimezoneUtcOffsetMinutes", "endTimeTimezoneUtcOffsetMinutes"):
            if isinstance(s.get(k), int):
                offs[s[k]] = offs.get(s[k], 0) + 1
    return max(offs, key=offs.get) / 60 if offs else None


_KINDS = ("visit", "activity", "timelinePath", "timelineMemory")


def parse_timeline_with_stats(path, use_raw: bool = False, max_accuracy_m: float = 2000.0) -> tuple[list[Point], dict]:
    """Like parse_timeline, but never aborts on a bad segment and reports what it saw.

    Real exports differ by device and app version; the stats tell you what was skipped.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    stats = {"format": None, "segments": 0, "empty_segments": 0, "failed_segments": 0, "kinds": {}, "errors": {}}
    if isinstance(data, list):
        segs, stats["format"] = data, "segment list"
    elif "semanticSegments" in data:
        segs, stats["format"] = data["semanticSegments"], "semanticSegments"
    elif "locations" in data:
        stats["format"] = "legacy Records.json"
        return _sorted(_from_legacy_records(data["locations"])), stats
    elif "timelineObjects" in data:
        stats["format"] = "legacy timelineObjects"
        return _sorted(_from_timeline_objects(data["timelineObjects"])), stats
    else:
        raise ValueError(f"Unrecognised Timeline format; top-level keys: {sorted(data)[:10]}")
    pts: list[Point] = []
    for seg in segs:
        stats["segments"] += 1
        kind = "+".join(k for k in _KINDS if k in seg) or "other"
        stats["kinds"][kind] = stats["kinds"].get(kind, 0) + 1
        try:
            got = _from_segment(seg)
        except (KeyError, ValueError, TypeError) as e:
            stats["failed_segments"] += 1
            msg = f"{type(e).__name__}: {e}"[:80]
            stats["errors"][msg] = stats["errors"].get(msg, 0) + 1
            continue
        if not got:
            stats["empty_segments"] += 1
        pts += got
    if use_raw and isinstance(data, dict):
        raw, skipped = _from_raw_signals(data.get("rawSignals", []), max_accuracy_m)
        pts += raw
        stats["raw_used"], stats["raw_skipped_inaccurate"] = len(raw), skipped
    return _sorted(pts), stats


def parse_timeline(path, use_raw: bool = False) -> list[Point]:
    """New on-device Timeline.json (semanticSegments or bare list), legacy Records.json, legacy semantic files."""
    pts, stats = parse_timeline_with_stats(path, use_raw)
    if stats["failed_segments"]:
        warnings.warn(f"{stats['failed_segments']} segments could not be parsed: {stats['errors']}")
    return pts


def parse_gpx(path) -> list[Point]:
    pts = []
    for el in ET.parse(path).getroot().iter():  # local, user-owned file
        if el.tag.endswith("trkpt"):
            t = next((_ts(c.text.strip()) for c in el if c.tag.endswith("time") and c.text), None)
            if t:
                pts.append(Point(t, float(el.get("lat")), float(el.get("lon"))))
    return _sorted(pts)


def load_trace(path, use_raw: bool = False) -> list[Point]:
    """A Timeline JSON, a .gpx file, or a folder of .gpx files (e.g. one GPSLogger file per day)."""
    p = Path(path)
    if p.is_dir():
        files = sorted(p.glob("*.gpx"))
        if not files:
            raise ValueError(f"no .gpx files in {p}")
        return _sorted([pt for f in files for pt in parse_gpx(f)])
    return parse_gpx(p) if p.suffix.lower() == ".gpx" else parse_timeline(p, use_raw)
