"""Group re-planning: alternative plans, per-member constraints, voting and consensus."""
from __future__ import annotations

import math
from datetime import timedelta

from .data import ROUTES
from .models import Booking, Plan, World


def generate_plans(w: World, b: Booking) -> list[Plan]:
    j = w.journeys[b.journey_id]
    r = ROUTES[j.origin]
    dur = j.sched_arr - j.sched_dep
    plans = []
    if not j.cancelled:
        plans.append(Plan("wait", f"Wait for {j.number}", "Stay on the booked service; arrival moves with the delay.",
                          j.eta, 0, 0.55, True))
    nxt = max(j.sched_dep + timedelta(hours=j.next_gap_h), w.now + timedelta(minutes=45))
    fee = 300 if j.mode == "Train" else 2200
    plans.append(Plan("next", f"Rebook next {j.mode.lower()}",
                      f"Next {j.mode.lower()} leaves {nxt:%H:%M}. Change fee or fare difference applies.",
                      nxt + dur, fee, 0.70, True))
    cabs = math.ceil(b.size / 4)
    plans.append(Plan("road", "Shared road transfer", f"{cabs} cab(s), about {r['road_h']:g} h on the road.",
                      w.now + timedelta(minutes=40 + int(r["road_h"] * 60)),
                      int(cabs * r["km"] * 14 / b.size), 0.8 if r["road_h"] <= 4 else 0.4, r["road_h"] <= 6))
    tomorrow = (w.now + timedelta(days=1)).replace(hour=11, minute=0)
    plans.append(Plan("defer", "Travel tomorrow, hotel shifts the booking",
                      "Stay put tonight and arrive next day. Hotel moves the stay and frees tonight's rooms.",
                      tomorrow, 1800, 0.75, True))
    return plans


def evaluate(w: World, b: Booking, plan: Plan) -> dict:
    """Per member: (utility, [veto reasons])."""
    j = w.journeys[b.journey_id]
    delay_h = max(0.0, (plan.arrival - j.sched_arr).total_seconds() / 3600)
    out = {}
    for m in b.members:
        veto = []
        if plan.cost_pp > m.budget:
            veto.append(f"cost Rs {plan.cost_pp} is over budget Rs {m.budget}")
        if delay_h > m.max_delay_h:
            veto.append(f"{delay_h:.1f} h late, limit is {m.max_delay_h:g} h")
        if m.mobility == "limited" and not plan.mobility_ok:
            veto.append("long road trip not suitable for mobility needs")
        u = (0.5 * (1 - min(delay_h / 12, 1)) + 0.3 * (1 - min(plan.cost_pp / max(m.budget, 1), 1))
             + 0.2 * plan.comfort)
        out[m.name] = (round(u - (1 if veto else 0), 3), veto)
    return out


def auto_votes(b: Booking, plans: list[Plan], ev: dict) -> dict:
    return {m.name: max(plans, key=lambda p: ev[p.id][m.name][0]).id for m in b.members}


def tally(b: Booking, plans: list[Plan], votes: dict, ev: dict):
    rows, stats = [], {}
    for p in plans:
        n = sum(1 for v in votes.values() if v == p.id)
        vetoes = sum(1 for m in b.members if ev[p.id][m.name][1])
        total = round(sum(ev[p.id][m.name][0] for m in b.members), 2)
        stats[p.id] = (n, vetoes, total)
        rows.append({"Plan": p.name, "Votes": n, "Members with a veto": vetoes, "Group score": total})
    clean = [p for p in plans if stats[p.id][1] == 0]
    if clean:
        win = max(clean, key=lambda p: (stats[p.id][0], stats[p.id][2]))
    else:
        win = min(plans, key=lambda p: (stats[p.id][1], -stats[p.id][0], -stats[p.id][2]))
    n, vetoes, _ = stats[win.id]
    if not votes:
        label = "No votes yet"
    elif n == b.size:
        label = "Unanimous"
    elif n > b.size / 2:
        label = "Majority"
    else:
        label = "Split vote"
    if vetoes:
        label += f", but {vetoes} member(s) have a veto, so discuss before confirming"
    return rows, win, label
