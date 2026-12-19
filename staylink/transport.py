"""Journey feed. The simulated provider stands in for real train / flight status APIs.

To go live, implement `TransportProvider.refresh` against your data source (for example a
flight-status API or a rail-status feed) and update `Journey.delay_min`, `.cancelled` and
`.weather_risk`. Nothing downstream needs to change.
"""
from __future__ import annotations

import time

from .models import Booking, World


class TransportProvider:
    def refresh(self, w: World) -> None:
        raise NotImplementedError


class SimulatedProvider(TransportProvider):
    def refresh(self, w: World) -> None:
        for j in w.journeys.values():
            if j.cancelled:
                continue
            r = w.rng.random()
            if r < 0.03:
                j.cancelled = True
            elif r < 0.40:
                j.delay_min += int(w.rng.choice([10, 15, 25, 40, 60, 90]))
            if w.rng.random() < 0.10:
                j.weather_risk = min(1.0, j.weather_risk + 0.3)


def poll(w: World, provider: TransportProvider | None = None) -> None:
    (provider or SimulatedProvider()).refresh(w)


def apply_disruption(w: World, b: Booking, kind: str, minutes: int = 0) -> None:
    j = w.journeys[b.journey_id]
    if kind == "delay":
        j.delay_min += minutes
    elif kind == "cancel":
        j.cancelled = True
    elif kind == "weather":
        j.weather_risk = 0.9
        j.delay_min += minutes
    elif kind == "recover":
        j.delay_min, j.cancelled, j.weather_risk = 0, False, 0.0
    b.plan_id, b.plan_name, b.plan_eta, b.deferred = "", "", None, False
    w.votes.pop(b.id, None)
    if kind != "recover":
        w.disrupted_at[b.id] = time.time()
