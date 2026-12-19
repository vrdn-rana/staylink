"""Smart room allocation: scores every free room against the guest's real needs."""
from __future__ import annotations

from .models import TYPE_RANK, Booking, Room, World, is_late


def used_rooms(w: World, exclude: Booking | None = None) -> set:
    used = set(w.walkin_rooms)
    for b in w.bookings.values():
        if b is not exclude and not b.released:
            used.update(b.rooms)
    return used


def free_rooms(w: World, exclude: Booking | None = None) -> list[Room]:
    used = used_rooms(w, exclude)
    return [r for r in w.rooms.values() if not r.occupied and r.number not in used]


def spare_rooms(w: World) -> list[Room]:
    """Rooms that can be sold tonight (deferred groups arrive tomorrow, so theirs count)."""
    used = set(w.walkin_rooms)
    for b in w.bookings.values():
        if not b.released and not b.deferred:
            used.update(b.rooms)
    return [r for r in w.rooms.values() if not r.occupied and r.number not in used]


def score(room: Room, b: Booking, late: bool, pick: int, chosen: list[Room], keep=frozenset()) -> float:
    s = 10.0 if room.number in keep else 0.0     # stability: avoid moving guests needlessly
    acc_needed = min(b.limited, b.rooms_needed)
    if pick < acc_needed:
        s += 60 if room.accessible else -80
    elif room.accessible and b.limited == 0:
        s -= 6                                   # keep accessible rooms for those who need them
    if late:
        s += 10 if room.floor <= 2 else -6       # low floor, short walk at night
        s += 6 if room.near_lift else 0
        s += 4 if room.quiet else 0
    d = TYPE_RANK[room.type] - TYPE_RANK[b.room_type]
    s += 15 if d == 0 else (-12 * abs(d) if d < 0 else -5 * d)
    if chosen:
        if b.purpose == "Family" and any(c.connects == room.number for c in chosen):
            s += 12                              # connecting rooms for families
        if any(c.floor == room.floor for c in chosen):
            s += 3                               # keep groups together
    return s


def allocate(w: World, b: Booking, late: bool, keep=frozenset()) -> list[str]:
    pool = free_rooms(w, exclude=b)
    chosen: list[Room] = []
    for i in range(b.rooms_needed):
        if not pool:
            break
        best = max(pool, key=lambda r: score(r, b, late, i, chosen, keep))
        chosen.append(best)
        pool.remove(best)
    return [r.number for r in chosen]


def allocate_all(w: World) -> None:
    movable = [b for b in w.bookings.values() if not b.released and not b.deferred]
    prev = {b.id: frozenset(b.rooms) for b in movable}
    for b in movable:
        b.rooms = []
    order = sorted(movable, key=lambda b: (-(b.limited > 0), -int(b.late_flag),
                                           w.eta(b) or w.journeys[b.journey_id].sched_arr))
    for b in order:
        b.rooms = allocate(w, b, b.late_flag, prev[b.id])


def naive_allocate(w: World) -> None:
    """Baseline: what a PMS with no guest context does - first free rooms by number."""
    pool = [r for r in w.rooms.values() if not r.occupied]
    for b in w.bookings.values():
        take, pool = pool[: b.rooms_needed], pool[b.rooms_needed:]
        w.naive[b.id] = [r.number for r in take]


def mismatches(w: World, b: Booking, numbers: list[str], late: bool) -> list[str]:
    rs = [w.rooms[n] for n in numbers if n in w.rooms]
    if not rs:
        return []
    out = []
    if b.limited and sum(r.accessible for r in rs) < min(b.limited, b.rooms_needed):
        out.append("accessibility")
    if late and any(r.floor > 2 for r in rs):
        out.append("late-arrival floor")
    if b.purpose == "Family" and len(rs) > 1 and not any(a.connects == c.number for a in rs for c in rs if a is not c):
        out.append("no connecting rooms")
    if any(TYPE_RANK[r.type] < TYPE_RANK[b.room_type] for r in rs):
        out.append("room-type downgrade")
    return out


def why(w: World, b: Booking) -> str:
    """Plain-language reasons for a booking's current allocation."""
    rs = [w.rooms[n] for n in b.rooms]
    bits = []
    if b.limited and any(r.accessible for r in rs):
        bits.append("accessible room")
    if b.late_flag and all(r.floor <= 2 for r in rs):
        bits.append("low floor for late arrival")
    if any(a.connects == c.number for a in rs for c in rs if a is not c):
        bits.append("connecting rooms")
    if all(r.type == b.room_type for r in rs):
        bits.append("preferred room type")
    return ", ".join(bits) or "best available"
