from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

TYPE_RANK = {"Standard": 0, "Deluxe": 1, "Suite": 2}


def is_late(eta: datetime | None) -> bool:
    """A night arrival: between 23:00 and 06:00."""
    return eta is not None and (eta.hour >= 23 or eta.hour < 6)


def fmt_time(dt: datetime | None, ref: datetime) -> str:
    if dt is None:
        return "-"
    days = (dt.date() - ref.date()).days
    return dt.strftime("%H:%M") + (f" (+{days}d)" if days > 0 else "")


@dataclass
class Member:
    name: str
    budget: int                 # max extra spend per person when re-routing (INR)
    mobility: str = "normal"    # normal | limited
    diet: str = "veg"           # veg | jain | non-veg
    max_delay_h: float = 8.0    # how late this person can tolerate arriving


@dataclass
class Journey:
    id: str
    mode: str                   # Train | Flight
    number: str
    origin: str
    destination: str
    sched_dep: datetime
    sched_arr: datetime
    next_gap_h: float = 3.0     # hours until the next service on this route
    delay_min: int = 0
    cancelled: bool = False
    weather_risk: float = 0.0

    @property
    def eta(self) -> datetime:
        return self.sched_arr + timedelta(minutes=self.delay_min)

    @property
    def status(self) -> str:
        if self.cancelled:
            return "Cancelled"
        if self.delay_min >= 15:
            return f"Delayed {self.delay_min} min"
        return "On time"


@dataclass
class Room:
    number: str
    floor: int
    type: str
    rate: int
    near_lift: bool
    quiet: bool
    accessible: bool
    connects: str
    occupied: bool = False


@dataclass
class Booking:
    id: str
    group: str
    members: list
    journey_id: str
    room_type: str
    rooms_needed: int
    purpose: str
    prepaid: bool
    advance_days: int
    past_noshows: int = 0
    rooms: list = field(default_factory=list)
    rooms_released: list = field(default_factory=list)
    plan_id: str = ""
    plan_name: str = ""
    plan_eta: datetime | None = None
    deferred: bool = False
    released: bool = False
    late_flag: bool = False
    status: str = "🟢 On track"
    risk: float = 0.0
    last_key: object = None

    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def limited(self) -> int:
        return sum(m.mobility == "limited" for m in self.members)

    @property
    def diets(self) -> Counter:
        return Counter(m.diet for m in self.members)


@dataclass
class Plan:
    id: str
    name: str
    desc: str
    arrival: datetime
    cost_pp: int
    comfort: float
    mobility_ok: bool


@dataclass
class World:
    now: datetime
    rooms: dict
    journeys: dict
    bookings: dict
    waitlist: list
    naive: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    tasks: list = field(default_factory=list)
    task_index: dict = field(default_factory=dict)
    votes: dict = field(default_factory=dict)
    walkin_rooms: dict = field(default_factory=dict)
    revenue: int = 0
    disrupted_at: dict = field(default_factory=dict)
    replan_secs: list = field(default_factory=list)
    rng: np.random.Generator = field(default_factory=lambda: np.random.default_rng(11))

    def eta(self, b: Booking) -> datetime | None:
        """The arrival time the hotel should plan around (None = journey cancelled, no plan)."""
        if b.plan_eta:
            return b.plan_eta
        j = self.journeys[b.journey_id]
        return None if j.cancelled else j.eta

    def shift_min(self, b: Booking) -> int | None:
        e = self.eta(b)
        if e is None:
            return None
        return int((e - self.journeys[b.journey_id].sched_arr).total_seconds() // 60)

    def log(self, side: str, b: Booking | None, kind: str, text: str) -> None:
        self.events.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "side": side,
            "group": b.group if b else "-",
            "kind": kind,
            "text": text,
        })
