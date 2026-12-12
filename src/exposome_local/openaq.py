"""Fetch hourly PM2.5 from OpenAQ v3 into a field.json for exposome-local. Standard library only.

STATUS: endpoints and parameters follow the OpenAQ v3 docs (X-API-Key header, /v3/locations?bbox=lon,lat,lon,lat
&parameters_id=2, /v3/sensors/{id}/hours). Response field names are handled defensively but have NOT been
verified against live responses. If it fails, run with --debug and open an issue with the first response.

PRIVACY: this is the one step that talks to the network. The bounding box and sensor IDs you request reveal
roughly where you have been. Use a deliberately coarse --bbox (a whole city or province).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .fields import haversine_km

BASE = "https://api.openaq.org"
PM25_ID = 2  # per OpenAQ docs: parameters_id 2 = PM2.5
PAGE = 1000


def _get(path: str, key: str, params: dict | None = None, retries: int = 4) -> dict:
    url = f"{BASE}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"X-API-Key": key, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(1.0)  # stay well under rate limits
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"OpenAQ HTTP {e.code} for {path}: {e.read()[:200]!r}") from e
    raise RuntimeError("unreachable")


def _pm25_sensor(loc: dict, key: str):
    sensors = loc.get("sensors") or _get(f"/v3/locations/{loc['id']}/sensors", key).get("results", [])
    for s in sensors:
        par = s.get("parameter") or {}
        if par.get("id") == PM25_ID or str(par.get("name", "")).lower() in ("pm25", "pm2.5"):
            return s["id"], par.get("units") or "µg/m³"
    return None


def _hour_key(r: dict) -> str | None:
    v = None
    for getter in (lambda: r["period"]["datetimeFrom"]["utc"], lambda: r["datetime"]["utc"]):
        try:
            v = getter()
            break
        except (KeyError, TypeError):
            continue
    if not v:
        return None
    return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H")


def fetch_station_series(sensor_id: int, key: str, start: str, end: str) -> dict[str, float]:
    out, page = {}, 1
    while True:
        res = _get(f"/v3/sensors/{sensor_id}/hours", key,
                   {"datetime_from": start, "datetime_to": end, "limit": PAGE, "page": page}).get("results", [])
        for r in res:
            k, v = _hour_key(r), r.get("value")
            if k and v is not None and v >= 0:  # drop sentinel negatives
                out[k] = float(v)
        if len(res) < PAGE:
            return out
        page += 1


def build_field(points, start: str, end: str, key: str, bbox=None, pad_deg: float = 0.3,
                max_stations: int = 8, threshold: float = 15.0) -> dict:
    lats, lons = sorted(p.lat for p in points), sorted(p.lon for p in points)
    if bbox is None:
        bbox = (lons[0] - pad_deg, lats[0] - pad_deg, lons[-1] + pad_deg, lats[-1] + pad_deg)
    mid = (lats[len(lats) // 2], lons[len(lons) // 2])  # computed locally, never sent
    res = _get("/v3/locations", key, {"bbox": ",".join(f"{x:.4f}" for x in bbox),
                                      "parameters_id": PM25_ID, "limit": PAGE}).get("results", [])
    cands = []
    for loc in res:
        c = loc.get("coordinates") or {}
        sensor = _pm25_sensor(loc, key)
        if sensor and "latitude" in c:
            cands.append((haversine_km(mid[0], mid[1], c["latitude"], c["longitude"]), loc, sensor))
    cands.sort(key=lambda x: x[0])
    stations, units = [], "µg/m³"
    for _, loc, (sid, u) in cands[:max_stations]:
        series = fetch_station_series(sid, key, start, end)
        if series:
            units = u
            stations.append({"lat": loc["coordinates"]["latitude"], "lon": loc["coordinates"]["longitude"],
                             "name": loc.get("name"), "openaq_location_id": loc["id"], "series": series})
    return {"type": "stations", "pollutant": "pm25", "units": units, "threshold": threshold, "stations": stations,
            "source": "OpenAQ v3 (check each provider's licence)", "bbox_used": list(bbox)}


def api_key() -> str:
    k = os.environ.get("OPENAQ_API_KEY")
    if not k:
        raise SystemExit("Set OPENAQ_API_KEY (create a key in your OpenAQ account; see docs.openaq.org 'API key').")
    return k
