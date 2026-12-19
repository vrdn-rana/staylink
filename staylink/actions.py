"""Orchestrator: turns every traveler-side change into hotel-side actions."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from . import noshow
from .allocator import allocate_all, spare_rooms
from .models import TYPE_RANK, Booking, Plan, World, fmt_time, is_late


# ---------------------------------------------------------------- staff tasks
def upsert_task(w: World, b: Booking, dept: str, kind: str, text: str, priority: str = "Medium", due: str = "-") -> None:
    key = (b.id, kind)
    cur = w.task_index.get(key)
    if cur and cur["text"] == text and cur["status"] != "Resolved":
        return
    if cur and cur["status"] == "Open":
        cur["status"] = "Superseded"
    t = dict(id=len(w.tasks) + 1, dept=dept, booking=b.group, bid=b.id, kind=kind,
             text=text, priority=priority, due=due, status="Open")
    w.tasks.append(t)
    w.task_index[key] = t
    w.log("Hotel", b, "task", f"[{dept}] {text}")


def clear_task(w: World, b: Booking, kind: str) -> None:
    cur = w.task_index.pop((b.id, kind), None)
    if cur and cur["status"] == "Open":
        cur["status"] = "Resolved"


# ---------------------------------------------------------------- rooms
def reoptimise(w: World) -> None:
    movable = [b for b in w.bookings.values() if not b.released and not b.deferred]
    before = {b.id: list(b.rooms) for b in movable}
    flipped = {b.id: b.late_flag != is_late(w.eta(b)) for b in movable}
    for b in movable:
        b.late_flag = is_late(w.eta(b))
    for b in w.bookings.values():
        if b.deferred:
            b.late_flag = False
    allocate_all(w)
    for b in movable:
        if before[b.id] and b.rooms != before[b.id]:
            reason = ("arrival is now a late-night arrival" if flipped[b.id] and b.late_flag
                      else "arrival is no longer late-night" if flipped[b.id]
                      else "to make room for a higher-priority need")
            w.log("Hotel", b, "room", f"Rooms {', '.join(before[b.id])} changed to {', '.join(b.rooms)} ({reason})")


def match_waitlist(w: World) -> None:
    spare = spare_rooms(w)
    for e in sorted(w.waitlist, key=lambda e: -e["offer"]):
        if e["status"] != "Waiting" or len(spare) < e["rooms"]:
            continue
        pick = sorted(spare, key=lambda r: (abs(TYPE_RANK[r.type] - TYPE_RANK[e["type"]]), r.number))[: e["rooms"]]
        for r in pick:
            w.walkin_rooms[r.number] = e["id"]
            spare.remove(r)
        e["status"], e["assigned"] = "Sold", ", ".join(r.number for r in pick)
        w.revenue += e["offer"] * e["rooms"]
        w.log("Hotel", None, "resale", f"Sold {e['rooms']} room(s) ({e['assigned']}) to {e['name']} for Rs {e['offer'] * e['rooms']:,}")


def release_booking(w: World, b: Booking) -> None:
    b.rooms_released, b.rooms, b.released = list(b.rooms), [], True
    b.status = "⚪ Released"
    for key in [k for k in w.task_index if k[0] == b.id]:
        t = w.task_index.pop(key)
        if t["status"] == "Open":
            t["status"] = "Cancelled (rooms released)"
    w.log("Hotel", b, "release", f"Rooms {', '.join(b.rooms_released)} released back to inventory")
    match_waitlist(w)


# ---------------------------------------------------------------- group plan
def confirm_plan(w: World, b: Booking, plan: Plan) -> None:
    b.plan_id, b.plan_name = plan.id, plan.name
    b.plan_eta = None if plan.id == "wait" else plan.arrival
    b.deferred = plan.id == "defer"
    t0 = w.disrupted_at.pop(b.id, None)
    if t0:
        w.replan_secs.append(time.time() - t0)
    w.log("Traveler", b, "plan", f"Group confirmed '{plan.name}', arrival {fmt_time(plan.arrival, w.now)}")
    reoptimise(w)
    process(w)


# ---------------------------------------------------------------- main loop
def process(w: World) -> None:
    movable = [b for b in w.bookings.values() if not b.released and not b.deferred]
    if any(b.late_flag != is_late(w.eta(b)) for b in movable):
        reoptimise(w)
    for b in w.bookings.values():
        if not b.released:
            _refresh(w, b)
    match_waitlist(w)


def _status(w: World, b: Booking) -> str:
    j = w.journeys[b.journey_id]
    if b.deferred:
        return "🔵 Deferred to next day"
    if b.plan_id:
        return "🔵 Replanned"
    if j.cancelled:
        return "🔴 Cancelled, no plan"
    s = w.shift_min(b) or 0
    return "🔴 Major delay" if s >= 120 else "🟡 Delayed" if s >= 30 else "🟢 On track"


def _refresh(w: World, b: Booking) -> None:
    j = w.journeys[b.journey_id]
    eta, shift = w.eta(b), w.shift_min(b)
    late = is_late(eta)
    key = "cancelled" if eta is None else shift
    if b.last_key is not None and key != b.last_key:
        if eta is None:
            msg = f"{j.mode} {j.number} cancelled. Hotel alerted, rooms kept provisional."
        else:
            msg = f"{j.number} now {shift:+d} min vs schedule, ETA {fmt_time(eta, w.now)}. Hotel plan updated."
        w.log("Traveler", b, "detect", msg)
    b.last_key = key
    sm = min(max(shift or 0, 0), 480)
    b.risk = noshow.predict(b, sm, eta is None and not b.plan_id, 0.0 if b.plan_id else j.weather_risk, late)
    b.status = _status(w, b)
    _tasks(w, b, j, eta, shift, late)


def _tasks(w: World, b: Booking, j, eta: datetime | None, shift: int | None, late: bool) -> None:
    rooms = ", ".join(b.rooms) or "unallocated"
    if eta is None:
        upsert_task(w, b, "Front desk", "cancel",
                    f"Journey cancelled and no plan yet. Contact {b.group}; keep rooms {rooms} provisional.", "High")
        for k in ("eta", "night", "meal", "prep", "assist"):
            clear_task(w, b, k)
    else:
        clear_task(w, b, "cancel")
        booked = fmt_time(j.sched_arr, w.now)
        if abs(shift) >= 30:
            upsert_task(w, b, "Front desk", "eta",
                        f"Expected arrival is now {fmt_time(eta, w.now)} ({shift:+d} min vs booked {booked}).",
                        "High" if shift >= 120 else "Medium")
        else:
            clear_task(w, b, "eta")
        if late:
            upsert_task(w, b, "Front desk", "night",
                        f"Night desk: keys for {rooms} ready, check-in at {fmt_time(eta, w.now)}.", "Medium")
        else:
            clear_task(w, b, "night")
        if eta.hour >= 22 or eta.hour < 6:
            mix = ", ".join(f"{c} {d}" for d, c in b.diets.items())
            upsert_task(w, b, "Kitchen", "meal", f"Pack {b.size} late-night meals ({mix}).", "Medium",
                        fmt_time(eta - timedelta(minutes=30), w.now))
        else:
            clear_task(w, b, "meal")
        due = fmt_time(eta - timedelta(minutes=60), w.now)
        if shift >= 120:
            upsert_task(w, b, "Housekeeping", "prep",
                        f"Postpone prep of {rooms} until {due}. Prepare earlier arrivals first.", "Low", due)
        else:
            upsert_task(w, b, "Housekeeping", "prep", f"Prepare {rooms} by {due}.", "Medium", due)
        if b.limited:
            upsert_task(w, b, "Front desk", "assist",
                        f"Wheelchair and porch assistance ready for {b.limited} guest(s).", "Medium")
    if b.deferred:
        upsert_task(w, b, "Revenue", "risk",
                    f"{b.group} deferred to next day. Tonight's rooms ({rooms}) can be resold.", "Medium")
    elif b.risk >= 0.55 and not b.plan_id:
        upsert_task(w, b, "Revenue", "risk",
                    f"No-show risk {b.risk:.0%}. Keep rooms provisional and prepare to resell if the guest cancels.", "High")
    else:
        clear_task(w, b, "risk")
