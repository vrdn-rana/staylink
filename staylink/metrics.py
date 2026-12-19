"""Impact numbers that map one-to-one to the measurable points in the problem statement."""
from __future__ import annotations

from statistics import median

from .allocator import mismatches, spare_rooms
from .models import World, is_late


def affected(w: World, b) -> bool:
    s = w.shift_min(b)
    return s is None or abs(s) >= 30 or bool(b.plan_id)


def impact(w: World) -> dict:
    act = [b for b in w.bookings.values() if not b.released]
    hit = [b for b in act if affected(w, b)]
    leads = [(w.eta(b) - w.now).total_seconds() / 3600 for b in hit if w.eta(b)]
    with_eta = [b for b in act if w.eta(b)]
    smart = sum(len(mismatches(w, b, b.rooms, is_late(w.eta(b)))) for b in with_eta)
    naive = sum(len(mismatches(w, b, w.naive[b.id], is_late(w.eta(b)))) for b in with_eta)
    return dict(
        disrupted=len(hit), total=len(act),
        lead_h=(sum(leads) / len(leads)) if leads else 0.0,
        replans=len(w.replan_secs), replan_median=median(w.replan_secs) if w.replan_secs else None,
        revenue=w.revenue, sold=sum(1 for e in w.waitlist if e["status"] == "Sold"),
        spare=len(spare_rooms(w)), smart_mm=smart, naive_mm=naive,
    )
