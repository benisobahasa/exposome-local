"""Environmental fields with an explicit confidence tier on every sample.

The key design choice: a value is never returned without saying how far the
nearest observation was (stations) or that it is model-derived (grids).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

CONF_RANK = {"high": 0, "model": 1, "medium": 2, "low": 3}


@dataclass(frozen=True)
class Sample:
    value: float
    confidence: str  # high | medium | low (stations by distance) | model (gridded)
    distance_km: float | None = None


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def hour_key(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")


class StationField:
    """Inverse-distance weighting over monitoring stations.

    stations: [{"lat": .., "lon": .., "series": {"2026-01-01T00": value, ...}}]
    Confidence is set by the distance to the NEAREST reporting station:
    <=10 km high, <=50 km medium, otherwise low. Beyond max_km: no value.
    """

    def __init__(self, stations, power: float = 2.0, max_km: float = 100.0):
        self.stations, self.power, self.max_km = stations, power, max_km

    def sample(self, lat, lon, t):
        k, cands = hour_key(t), []
        for s in self.stations:
            v = s["series"].get(k)
            if v is None:
                continue
            d = haversine_km(lat, lon, s["lat"], s["lon"])
            if d <= self.max_km:
                cands.append((d, v))
        if not cands:
            return None
        cands.sort()
        d0 = cands[0][0]
        if d0 < 0.05:
            val = cands[0][1]
        else:
            w = [1 / d**self.power for d, _ in cands]
            val = sum(wi * v for wi, (_, v) in zip(w, cands)) / sum(w)
        return Sample(val, "high" if d0 <= 10 else "medium" if d0 <= 50 else "low", d0)


class GridField:
    """Regular lat/lon grid (e.g. coarse reanalysis). values[hour_key] -> 2-D list [i_lat][j_lon]."""

    def __init__(self, lat0: float, lon0: float, step_deg: float, values: dict):
        self.lat0, self.lon0, self.step, self.values = lat0, lon0, step_deg, values

    def sample(self, lat, lon, t):
        g = self.values.get(hour_key(t))
        if g is None:
            return None
        fi, fj = (lat - self.lat0) / self.step, (lon - self.lon0) / self.step
        i, j = math.floor(fi), math.floor(fj)
        if i < 0 or j < 0 or i + 1 >= len(g) or j + 1 >= len(g[0]):
            return None
        a, b = fi - i, fj - j
        v = g[i][j] * (1 - a) * (1 - b) + g[i + 1][j] * a * (1 - b) + g[i][j + 1] * (1 - a) * b + g[i + 1][j + 1] * a * b
        return Sample(v, "model", self.step * 111.0)


def apparent_temperature(ta_c: float, rh_pct: float, wind_ms: float) -> float:
    """Steadman-type apparent temperature (shade): AT = Ta + 0.33 e - 0.70 ws - 4.00."""
    e = rh_pct / 100 * 6.105 * math.exp(17.27 * ta_c / (237.7 + ta_c))
    return ta_c + 0.33 * e - 0.70 * wind_ms - 4.0


class ApparentTempField:
    """Combines temperature, humidity and wind fields; confidence is the worst of the three."""

    def __init__(self, temp, rh, wind):
        self.parts = (temp, rh, wind)

    def sample(self, lat, lon, t):
        s = [f.sample(lat, lon, t) for f in self.parts]
        if not all(s):
            return None
        worst = max(s, key=lambda x: CONF_RANK[x.confidence]).confidence
        dists = [x.distance_km for x in s if x.distance_km is not None]
        return Sample(apparent_temperature(s[0].value, s[1].value, s[2].value), worst, max(dists) if dists else None)
