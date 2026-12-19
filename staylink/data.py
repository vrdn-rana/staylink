"""Seed data: a 32-room hotel in Indore and eight groups arriving today."""
from __future__ import annotations

from datetime import datetime, timedelta

from .allocator import allocate_all, naive_allocate
from .models import Booking, Journey, Member, Room, World, is_late

HOTEL = "Hotel Rajwada Residency (demo)"

# Routes into Indore: km, scheduled hours by train / flight / road
ROUTES = {
    "Bhopal":    dict(km=195, train_h=3.5,  flight_h=None, road_h=3.8),
    "Mumbai":    dict(km=590, train_h=12.5, flight_h=1.4,  road_h=10.0),
    "Delhi":     dict(km=820, train_h=14.0, flight_h=1.8,  road_h=14.0),
    "Ahmedabad": dict(km=400, train_h=8.0,  flight_h=1.2,  road_h=7.5),
    "Pune":      dict(km=600, train_h=11.0, flight_h=1.5,  road_h=10.0),
    "Jaipur":    dict(km=640, train_h=10.5, flight_h=1.6,  road_h=11.0),
}
OCCUPIED = ["202", "203", "205", "207", "302", "304", "305", "307", "403", "404", "406", "408"]
RATES = {"Standard": 3200, "Deluxe": 4800, "Suite": 8500}


def _rooms() -> dict:
    rooms = {}
    for f in range(1, 5):
        for i in range(1, 9):
            if f == 1:
                t = "Standard" if i <= 4 else "Deluxe"
            elif f == 2:
                t = "Standard"
            elif f == 3:
                t = "Deluxe"
            else:
                t = "Suite" if i <= 2 else "Deluxe"
            num = f"{f}0{i}"
            partner = f"{f}0{i + 1}" if i % 2 else f"{f}0{i - 1}"
            rooms[num] = Room(num, f, t, RATES[t], near_lift=i in (1, 2), quiet=i >= 5,
                              accessible=(f == 1), connects=partner, occupied=num in OCCUPIED)
    return rooms


def _members(spec: str, budget: int, tol: float) -> list[Member]:
    """spec tokens: name[:diet[:L[:budget[:tolerance_h]]]]"""
    out = []
    for tok in spec.split(","):
        p = [x.strip() for x in tok.split(":")]
        out.append(Member(
            name=p[0],
            diet=p[1] if len(p) > 1 and p[1] else "veg",
            mobility="limited" if len(p) > 2 and p[2] == "L" else "normal",
            budget=int(p[3]) if len(p) > 3 and p[3] else budget,
            max_delay_h=float(p[4]) if len(p) > 4 and p[4] else tol,
        ))
    return out


def _journey(jid, mode, number, origin, hh, mm, day, gap, today) -> Journey:
    r = ROUTES[origin]
    dur = r["train_h"] if mode == "Train" else r["flight_h"]
    arr = today + timedelta(days=day, hours=hh, minutes=mm)
    return Journey(jid, mode, number, origin, "Indore", arr - timedelta(hours=dur), arr, gap)


def build_world() -> World:
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    js = [
        _journey("J1", "Train", "TRN-2041", "Bhopal", 18, 30, 0, 2.5, today),
        _journey("J2", "Flight", "FL-412", "Mumbai", 20, 10, 0, 3.0, today),
        _journey("J3", "Train", "TRN-1207", "Delhi", 22, 40, 0, 4.0, today),
        _journey("J4", "Train", "TRN-3310", "Ahmedabad", 23, 55, 0, 3.0, today),
        _journey("J5", "Flight", "FL-208", "Pune", 17, 45, 0, 4.0, today),
        _journey("J6", "Train", "TRN-5522", "Jaipur", 21, 15, 0, 5.0, today),
        _journey("J7", "Flight", "FL-305", "Delhi", 19, 30, 0, 3.0, today),
        _journey("J8", "Train", "TRN-1180", "Mumbai", 0, 40, 1, 6.0, today),
    ]
    B = Booking
    bs = [
        B("B1", "Sharma Family", _members("Rajesh,Sunita:jain,Dadaji:jain:L:2500:5,Aarav,Diya", 5000, 10),
          "J1", "Deluxe", 2, "Family", True, 21),
        B("B2", "TechNova Offsite", _members("Ananya:non-veg,Kabir:non-veg,Meera,Rohan:non-veg,Isha,Dev:non-veg", 8000, 5),
          "J2", "Deluxe", 3, "Corporate", True, 10),
        B("B3", "Iyer Pilgrimage Group", _members("Subramaniam:veg:L,Lakshmi:veg:L,Ravi,Kavya,Arun,Divya,Mohan:jain,Revathi:jain", 3500, 12),
          "J3", "Standard", 4, "Pilgrimage", False, 35),
        B("B4", "Verma Friends", _members("Vikram:non-veg,Neha,Karan:non-veg,Pooja", 4500, 6),
          "J4", "Standard", 2, "Leisure", False, 6),
        B("B5", "Khan Couple", _members("Zoya:non-veg,Imran:non-veg", 7000, 4),
          "J5", "Deluxe", 1, "Leisure", True, 45),
        B("B6", "Mehta Wedding Party", _members("Hitesh,Kiran,Mitali,Nilesh:jain,Ritu:jain,Sanjay,Tara,Uday,Vandana,Yash", 4000, 8),
          "J6", "Standard", 5, "Family", True, 60),
        B("B7", "Dr. Patel", _members("Dr. Patel:non-veg", 9000, 3),
          "J7", "Suite", 1, "Corporate", True, 3),
        B("B8", "Singh Reunion", _members("Gurpreet:non-veg,Harleen,Jaspal:non-veg,Manpreet:non-veg,Simran", 5000, 10),
          "J8", "Standard", 2, "Leisure", False, 14, past_noshows=1),
    ]
    waitlist = [
        dict(id="W1", name="Walk-in: Kapoor family", rooms=2, type="Standard", offer=3600, status="Waiting", assigned=""),
        dict(id="W2", name="Corporate overflow: Acme Ltd", rooms=3, type="Deluxe", offer=5200, status="Waiting", assigned=""),
        dict(id="W3", name="Walk-in: Joshi", rooms=1, type="Standard", offer=3400, status="Waiting", assigned=""),
    ]
    w = World(now=today + timedelta(hours=6), rooms=_rooms(),
              journeys={j.id: j for j in js}, bookings={b.id: b for b in bs}, waitlist=waitlist)
    for b in w.bookings.values():
        b.late_flag = is_late(w.eta(b))
    naive_allocate(w)
    allocate_all(w)
    return w
