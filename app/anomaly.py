"""Consumption math and anomaly rules. Pure functions: easy to test."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from statistics import median

# A refuel is suspicious when consumption is this much above the truck's baseline.
CONSUMPTION_THRESHOLD = 0.25  # 25 %
# Minimum previous refuels before a baseline is trusted.
MIN_HISTORY = 3
# Max distance between the station and the truck's GPS position at refuel time.
GPS_MAX_KM = 2.0


@dataclass
class Refuel:
    odometer_km: int
    liters: float
    loaded: bool


def l_per_100km(liters: float, km: float) -> float | None:
    if km <= 0:
        return None
    return liters / km * 100


def consumption_series(refuels: list[Refuel], loaded: bool) -> list[float]:
    """L/100km for each refuel, using the distance since the previous refuel."""
    ordered = sorted(refuels, key=lambda r: r.odometer_km)
    values = []
    for prev, cur in itertools.pairwise(ordered):
        if cur.loaded != loaded:
            continue
        value = l_per_100km(cur.liters, cur.odometer_km - prev.odometer_km)
        if value is not None:
            values.append(value)
    return values


def consumption_alert(history: list[Refuel], new: Refuel) -> str | None:
    """Compare the new refuel with the median of the same trip type (loaded/empty)."""
    if not history:
        return None
    previous = max((r for r in history if r.odometer_km < new.odometer_km),
                   key=lambda r: r.odometer_km, default=None)
    if previous is None:
        return "odometer lower than every previous refuel"
    current = l_per_100km(new.liters, new.odometer_km - previous.odometer_km)
    if current is None:
        return None
    baseline_values = consumption_series(history, new.loaded)
    if len(baseline_values) < MIN_HISTORY:
        return None
    baseline = median(baseline_values)
    if current > baseline * (1 + CONSUMPTION_THRESHOLD):
        trip = "loaded" if new.loaded else "empty"
        return (f"consumption {current:.1f} L/100km is {current / baseline - 1:.0%} "
                f"above the {trip} baseline of {baseline:.1f}")
    return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def gps_alert(station: tuple[float, float] | None,
              truck: tuple[float, float] | None) -> str | None:
    if station is None or truck is None:
        return None
    distance = haversine_km(*station, *truck)
    if distance > GPS_MAX_KM:
        return f"truck was {distance:.1f} km away from the station at refuel time"
    return None
