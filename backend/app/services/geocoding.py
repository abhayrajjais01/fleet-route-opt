"""
geocoding.py - Address search for hubs and delivery points (Track A)

Turns an address someone typed ("Plot 45, MIDC, Andheri East, Mumbai") into map coordinates, so nobody has to type
latitude and longitude by hand (which is how a city trip turned into a 560-hour route).

Uses Nominatim (OpenStreetMap's geocoder), the same map data the road router follows. The public server's usage
policy is respected:
  - at most one request a second (callers wait their turn),
  - an identifying User-Agent,
  - results cached, so the same address is never asked twice within a day,
  - searches only when the user presses "Find" (no search-as-you-type).
Results are limited to the operating country and filtered to the service area. When the geocoder can't be reached
the caller gets GeocoderUnavailable, and the app tells the user to drop the pin on the map instead.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import List, Tuple

import httpx

from app.core.config import settings
from app.core.service_area import outside_reason

MIN_INTERVAL_S = 1.1          # public Nominatim: no more than one request a second
CACHE_TTL_S = 24 * 3600
CACHE_SIZE = 512
TIMEOUT_S = 6.0


class GeocoderUnavailable(Exception):
    """The geocoder could not be reached or answered with an error."""


@dataclass(frozen=True)
class Place:
    label: str
    latitude: float
    longitude: float


_cache: "OrderedDict[str, Tuple[float, List[Place]]]" = OrderedDict()
_lock = threading.Lock()          # one upstream request at a time, spaced by MIN_INTERVAL_S
_last_call = 0.0


def _normalise(query: str) -> str:
    return " ".join(query.lower().split())


def _fetch(query: str, limit: int) -> list:
    """One request to the geocoder. Kept separate so tests can replace it."""
    params = {"q": query, "format": "jsonv2", "limit": limit, "countrycodes": settings.GEOCODER_COUNTRIES,
              "addressdetails": 0, "accept-language": "en"}
    try:
        r = httpx.get(settings.GEOCODER_URL, params=params, timeout=TIMEOUT_S,
                      headers={"User-Agent": settings.GEOCODER_USER_AGENT})
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GeocoderUnavailable(str(exc)) from exc


def search(query: str, limit: int = 5) -> List[Place]:
    global _last_call
    key = f"{_normalise(query)}|{limit}"
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_TTL_S:
        _cache.move_to_end(key)
        return hit[1]

    with _lock:
        wait = MIN_INTERVAL_S - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            raw = _fetch(query, limit)
        finally:
            _last_call = time.monotonic()

    places: List[Place] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            lat, lon = float(item["lat"]), float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if outside_reason(lat, lon):
            continue
        places.append(Place(label=str(item.get("display_name", "")).strip() or query, latitude=lat, longitude=lon))

    _cache[key] = (time.monotonic(), places)
    _cache.move_to_end(key)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return places


def clear_cache() -> None:
    _cache.clear()
