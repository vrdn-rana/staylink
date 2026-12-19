from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from . import ai, knowledge, noshow
from .actions import confirm_plan, process, release_booking
from .allocator import spare_rooms, why
from .data import HOTEL
from .metrics import affected, impact
from .models import fmt_time, is_late
from .replan import auto_votes, evaluate, generate_plans, tally
from .transport import apply_disruption


def _hm(w, dt):
    return fmt_time(dt, w.now)


def _pick(w, key):
    opts = [b for b in w.bookings.values() if not b.released]
    sel = st.selectbox("Group", [b.id for b in opts], key=key,
                       format_func=lambda i: f"{w.bookings[i].group} ({w.journeys[w.bookings[i].journey_id].number})")
    return w.bookings[sel]


# ------------------------------------------------------------ command center
def command_center(w):
    st.title("Command center")
    st.caption(f"{HOTEL}. One live view where the traveler's journey meets the hotel's operations.")
    act = [b for b in w.bookings.values() if not b.released]
    open_t = [t for t in w.tasks if t["status"] == "Open"]
    c = st.columns(5)
    c[0].metric("Groups arriving", len(act))
    c[1].metric("Disruptions active", sum(affected(w, b) for b in act))
    c[2].metric("Open staff tasks", len(open_t))
    c[3].metric("Spare rooms tonight", len(spare_rooms(w)))
    c[4].metric("Avg no-show risk", f"{sum(b.risk for b in act) / len(act):.0%}" if act else "-")

    rows = []
    for b in w.bookings.values():
        j = w.journeys[b.journey_id]
        rows.append({"Group": b.group, "Journey": f"{j.mode} {j.number} from {j.origin}",
                     "Booked arrival": _hm(w, j.sched_arr), "Live ETA": _hm(w, w.eta(b)) if not b.released else "-",
                     "Status": b.status, "Rooms": ", ".join(b.rooms) or ", ".join(b.rooms_released) or "-",
                     "No-show risk": 0 if b.released else round(b.risk * 100)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, column_config={
        "No-show risk": st.column_config.ProgressColumn(format="%d%%", min_value=0, max_value=100)})

    st.subheader("Booked arrival vs live ETA")
    tl = [{"Group": b.group, "Booked": w.journeys[b.journey_id].sched_arr, "ETA": w.eta(b), "Status": b.status}
          for b in act if w.eta(b)]
    if tl:
        df = pd.DataFrame(tl)
        y = alt.Y("Group:N", sort=None, title=None)
        base = alt.Chart(df)
        chart = (base.mark_rule(strokeWidth=3, color="#94a3b8").encode(y=y, x=alt.X("Booked:T", title="Time"), x2="ETA:T")
                 + base.mark_point(filled=True, size=60, color="#94a3b8").encode(y=y, x="Booked:T")
                 + base.mark_point(filled=True, size=110).encode(y=y, x="ETA:T", color=alt.Color("Status:N", legend=None),
                                                                 tooltip=["Group", "Status"]))
        st.altair_chart(chart.properties(height=280))
    st.subheader("Live event feed")
    if w.events:
        st.dataframe(pd.DataFrame(w.events[-14:][::-1])[["time", "side", "group", "text"]], hide_index=True)
    else:
        st.info("Nothing yet. Poll the live feeds from the sidebar or open the Disruption lab.")


# ------------------------------------------------------------ traveler side
def traveler_view(w):
    st.title("Traveler side: group trip recovery")
    b = _pick(w, "trav_pick")
    j = w.journeys[b.journey_id]
    eta, shift = w.eta(b), w.shift_min(b)
    c = st.columns(4)
    c[0].metric("Journey", f"{j.mode} {j.number}", f"{j.origin} to {j.destination}", delta_color="off")
    c[1].metric("Status", j.status)
    c[2].metric("Live ETA", _hm(w, eta), f"{shift:+d} min" if shift is not None else None, delta_color="inverse")
    c[3].metric("No-show risk", f"{b.risk:.0%}")

    with st.expander(f"Group profile ({b.size} travelers)"):
        st.dataframe(pd.DataFrame([{"Name": m.name, "Diet": m.diet, "Mobility": m.mobility,
                                    "Extra budget (Rs)": m.budget, "Max lateness (h)": m.max_delay_h} for m in b.members]),
                     hide_index=True)

    plans = generate_plans(w, b)
    ev = {p.id: evaluate(w, b, p) for p in plans}
    names = {p.id: p.name for p in plans}
    if not affected(w, b):
        st.info("No disruption right now. These fallback plans are pre-computed so the group can act the moment something breaks.")
    st.subheader("Alternative plans")
    for p in plans:
        vetoes = sum(1 for m in b.members if ev[p.id][m.name][1])
        with st.container(border=True):
            a1, a2, a3, a4 = st.columns([3, 1, 1, 1])
            a1.markdown(f"**{p.name}**  \n{p.desc}")
            a2.metric("Arrival", _hm(w, p.arrival))
            a3.metric("Extra cost / person", f"Rs {p.cost_pp:,}")
            a4.metric("Members with a veto", vetoes)
            with st.expander("Why members would object"):
                rows = [{"Member": m.name, "Fit score": ev[p.id][m.name][0],
                         "Objection": "; ".join(ev[p.id][m.name][1]) or "None"} for m in b.members]
                st.dataframe(pd.DataFrame(rows), hide_index=True)

    st.subheader("Group vote")
    votes = w.votes.setdefault(b.id, {})
    sig = "-".join(p.id for p in plans)
    vkey = lambda m: f"v_{b.id}_{m.name}_{sig}"
    if st.button("Auto-vote from each member's constraints", key=f"auto_{b.id}"):
        votes.update(auto_votes(b, plans, ev))
        for m in b.members:
            st.session_state[vkey(m)] = votes[m.name]
        st.rerun()
    with st.form(f"vote_form_{b.id}"):
        cols = st.columns(min(4, b.size))
        opts = ["-"] + [p.id for p in plans]
        picks = {}
        for i, m in enumerate(b.members):
            cur = votes.get(m.name, "-")
            st.session_state.setdefault(vkey(m), cur if cur in opts else "-")
            picks[m.name] = cols[i % len(cols)].selectbox(
                m.name, opts, format_func=lambda x: "-" if x == "-" else names[x], key=vkey(m))
        if st.form_submit_button("Submit votes"):
            votes.update({k: v for k, v in picks.items() if v != "-"})
            st.rerun()
    rows, win, label = tally(b, plans, votes, ev)
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.success(f"Leading plan: {win.name}. {label}.") if votes else st.caption("Cast votes or use auto-vote to see consensus.")
    if st.button("Confirm plan and notify hotel", type="primary", disabled=not votes, key=f"confirm_{b.id}"):
        confirm_plan(w, b, win)
        st.rerun()

    if b.plan_id:
        st.success(f"Confirmed: {b.plan_name}. Hotel plan updated to arrival {_hm(w, w.eta(b))}.")
        mine = [t for t in w.tasks if t["bid"] == b.id and t["status"] == "Open"]
        if mine:
            st.markdown("**What the hotel is doing because of this**")
            for t in mine:
                st.markdown(f"- {t['dept']}: {t['text']}")
        fb = (f"Hello {b.members[0].name}, your group's plan is confirmed: {b.plan_name}. "
              f"Expected arrival is {_hm(w, w.eta(b))}. We will have rooms {', '.join(b.rooms) or 'ready'} prepared for you.")
        if st.button("Draft guest message", key=f"msg_{b.id}"):
            st.write(ai.generate(f"Rewrite as a warm, brief hotel WhatsApp message to the guest:\n{fb}", fb))


# ------------------------------------------------------------ hotel side
def _room_grid(w):
    owner = {n: b for b in w.bookings.values() if not b.released for n in b.rooms}
    colors = {"occ": "rgba(239,68,68,.28)", "book": "rgba(15,118,110,.30)",
              "spare": "rgba(148,163,184,.25)", "walk": "rgba(59,130,246,.30)"}
    for f in (4, 3, 2, 1):
        cols = st.columns(8)
        for i in range(1, 9):
            r = w.rooms[f"{f}0{i}"]
            if r.occupied:
                kind, label = "occ", "In-house"
            elif r.number in owner and not (owner[r.number].deferred and r.number in w.walkin_rooms):
                b = owner[r.number]
                kind, label = "book", b.group.split()[0] + (" (tomorrow)" if b.deferred else "")
            elif r.number in w.walkin_rooms:
                kind, label = "walk", "Walk-in sold"
            else:
                kind, label = "spare", "Spare"
            icons = ("♿" if r.accessible else "") + ("🛗" if r.near_lift else "") + ("🤫" if r.quiet else "")
            cols[i - 1].markdown(
                f"<div style='background:{colors[kind]};border-radius:6px;padding:6px 8px;font-size:12px;line-height:1.3'>"
                f"<b>{r.number}</b> {icons}<br>{label}<br><span style='opacity:.7'>{r.type}</span></div>",
                unsafe_allow_html=True)
    st.caption("♿ accessible, 🛗 next to lift, 🤫 quiet side. Teal = booked, red = in-house, blue = walk-in sold, grey = spare.")


def hotel_view(w):
    st.title("Hotel side: arrival intelligence")
    t1, t2, t3, t4 = st.tabs(["Arrival board", "Rooms", "Staff tasks", "Risk and revenue"])
    act = [b for b in w.bookings.values() if not b.released]

    with t1:
        rows = []
        for b in sorted(act, key=lambda b: (w.eta(b) is None, w.eta(b))):
            needs = ", ".join(filter(None, [f"{b.limited} mobility" if b.limited else "",
                                            "late arrival" if b.late_flag else "",
                                            ", ".join(f"{c} {d}" for d, c in b.diets.items() if d != "non-veg")]))
            rows.append({"Live ETA": _hm(w, w.eta(b)), "Group": b.group, "Guests": b.size, "Status": b.status,
                         "Rooms": ", ".join(b.rooms), "Why these rooms": why(w, b) if b.rooms else "-",
                         "Needs": needs or "-"})
        st.dataframe(pd.DataFrame(rows), hide_index=True)

    with t2:
        _room_grid(w)

    with t3:
        dept = st.radio("Department", ["All", "Front desk", "Housekeeping", "Kitchen", "Revenue"], horizontal=True)
        open_t = [t for t in w.tasks if t["status"] == "Open" and dept in ("All", t["dept"])]
        if not open_t:
            st.success("No open tasks.")
        else:
            order = {"High": 0, "Medium": 1, "Low": 2}
            open_t.sort(key=lambda t: order[t["priority"]])
            df = pd.DataFrame([{"Done": False, "ID": t["id"], "Dept": t["dept"], "Group": t["booking"],
                                "Task": t["text"], "Priority": t["priority"], "Due": t["due"]} for t in open_t])
            ed = st.data_editor(df, hide_index=True, key=f"tasks_{dept}",
                                disabled=["ID", "Dept", "Group", "Task", "Priority", "Due"])
            done = set(ed.loc[ed["Done"], "ID"])
            if done:
                for t in w.tasks:
                    if t["id"] in done:
                        t["status"] = "Done"
                st.rerun()
            if st.button("AI shift briefing"):
                txt = "\n".join(f"- [{t['priority']}] {t['dept']} / {t['booking']}: {t['text']}" for t in open_t[:25])
                st.markdown(ai.generate("You are a hotel duty manager. Summarise these tasks as a 6-bullet shift briefing, "
                                        "most urgent first:\n" + txt, "**Most urgent first**\n" + txt))

    with t4:
        _, auc = noshow.get_model()
        st.caption(f"No-show model: logistic regression, hold-out AUC {auc:.2f} (trained on synthetic history for the demo).")
        rows = []
        for b in act:
            eta, s = w.eta(b), w.shift_min(b)
            d = noshow.drivers(b, min(max(s or 0, 0), 480), eta is None and not b.plan_id,
                               0.0 if b.plan_id else w.journeys[b.journey_id].weather_risk, is_late(eta))
            rows.append({"Group": b.group, "Risk": round(b.risk * 100),
                         "Main drivers": ", ".join(f"{n} ({'+' if v > 0 else '-'})" for n, v in d)})
        st.dataframe(pd.DataFrame(rows).sort_values("Risk", ascending=False), hide_index=True, column_config={
            "Risk": st.column_config.ProgressColumn(format="%d%%", min_value=0, max_value=100)})
        c1, c2, c3 = st.columns(3)
        c1.metric("Revenue recovered", f"Rs {w.revenue:,}")
        c2.metric("Spare rooms tonight", len(spare_rooms(w)))
        c3.metric("Waitlist requests", sum(e["status"] == "Waiting" for e in w.waitlist))
        st.markdown("**Release rooms (hotel approves, nothing is automatic)**")
        sel = st.selectbox("Booking to release", [b.id for b in act], key="rel",
                           format_func=lambda i: f"{w.bookings[i].group} (risk {w.bookings[i].risk:.0%})")
        if st.button("Release rooms and offer to waitlist"):
            release_booking(w, w.bookings[sel])
            st.rerun()
        st.dataframe(pd.DataFrame(w.waitlist)[["name", "rooms", "type", "offer", "status", "assigned"]], hide_index=True)


# ------------------------------------------------------------ disruption lab
PRESETS = [
    ("Iyer Pilgrimage train 3 h late", "B3", "delay", 180),
    ("TechNova flight cancelled", "B2", "cancel", 0),
    ("Storm delays Verma Friends by 90 min", "B4", "weather", 90),
    ("Mehta Wedding Party small delay (40 min)", "B6", "delay", 40),
]


def _run(w, b, kind, minutes):
    n0, before = len(w.events), (w.eta(b), b.status, b.risk)
    apply_disruption(w, b, kind, minutes)
    process(w)
    st.session_state["lab"] = dict(bid=b.id, events=w.events[n0:], before=before)


def disruption_lab(w):
    st.title("Disruption lab")
    st.caption("Inject a disruption on the traveler side and watch the hotel side react.")
    cols = st.columns(len(PRESETS))
    for col, (label, bid, kind, mins) in zip(cols, PRESETS):
        if col.button(label, key=f"pre_{bid}_{kind}"):
            _run(w, w.bookings[bid], kind, mins)
    with st.form("lab_form"):
        b = _pick(w, "lab_pick")
        kind = st.radio("Disruption", ["delay", "cancel", "weather", "recover"], horizontal=True,
                        format_func={"delay": "Delay", "cancel": "Cancellation", "weather": "Weather", "recover": "Clear disruption"}.get)
        mins = st.slider("Delay (minutes)", 0, 480, 60, step=15)
        if st.form_submit_button("Apply disruption", type="primary"):
            _run(w, b, kind, mins)
    res = st.session_state.get("lab")
    if res:
        b = w.bookings[res["bid"]]
        eta0, st0, r0 = res["before"]
        st.subheader(f"Cascade for {b.group}")
        c = st.columns(3)
        c[0].metric("Live ETA", _hm(w, w.eta(b)), f"was {_hm(w, eta0)}", delta_color="off")
        c[1].metric("Status", b.status, f"was {st0}", delta_color="off")
        c[2].metric("No-show risk", f"{b.risk:.0%}", f"{(b.risk - r0) * 100:+.0f} pts", delta_color="inverse")
        if res["events"]:
            st.dataframe(pd.DataFrame(res["events"])[["side", "kind", "text"]], hide_index=True)
        else:
            st.info("No hotel action was needed for this change.")
        st.caption("Next: open Traveler side so the group can pick a recovery plan.")


# ------------------------------------------------------------ guest assistant
def guest_assistant(w):
    st.title("Guest assistant")
    st.caption("Answers from the hotel's own policies (retrieval over a policy knowledge base).")
    b = _pick(w, "chat_pick")
    ctx = f"{b.group}, expected arrival {_hm(w, w.eta(b))}, rooms {', '.join(b.rooms) or 'to be assigned'}."
    hist = st.session_state.setdefault("chat", [])
    for role, text in hist:
        st.chat_message(role).write(text)
    q = st.chat_input("Ask about check-in, late arrival, food, accessibility...")
    if q:
        hist.append(("user", q))
        reply, hits = knowledge.answer(q, ctx)
        if any(k in q.lower() for k in ("my room", "arrival", "eta", "when")):
            reply = f"Your current plan: {ctx}\n\n{reply}"
        hist.append(("assistant", reply))
        st.session_state["hits"] = hits
        st.rerun()
    if st.session_state.get("hits"):
        with st.expander("Policy sources used"):
            for t, x, s in st.session_state["hits"]:
                st.markdown(f"**{t}** (match {s:.2f}): {x}")


# ------------------------------------------------------------ impact
ARCH = """digraph G { rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#e6f4f1", fontname="Helvetica"];
 T [label="Journey feeds\\n(train, flight, weather)"]; D [label="Disruption detection"]; R [label="Group re-planning\\n+ voting"];
 O [label="Orchestrator"]; A [label="Room allocator"]; N [label="No-show model"]; S [label="Staff tasks\\n(desk, housekeeping, kitchen)"];
 V [label="Resale to waitlist"]; G [label="Guest assistant\\n(policy retrieval)"];
 T -> D -> R -> O; D -> O; O -> A; O -> N; O -> S; N -> V; A -> S; G -> O [style=dashed]; }"""


def impact_view(w):
    st.title("Impact")
    m = impact(w)
    base_min = st.slider("Assumed manual replanning time without StayLink (minutes)", 15, 240, 90, step=15)
    c = st.columns(4)
    c[0].metric("Group replan time", f"{m['replan_median']:.0f} s" if m["replan_median"] is not None else "Run a replan",
                f"vs about {base_min} min manual", delta_color="off")
    c[1].metric("Advance warning to hotel", f"{m['lead_h']:.1f} h", "vs 0 h (learn at desk)", delta_color="off")
    c[2].metric("Revenue recovered", f"Rs {m['revenue']:,}", f"{m['sold']} waitlist sale(s)", delta_color="off")
    c[3].metric("Room mismatches", m["smart_mm"], f"{m['naive_mm']} with first-free-room", delta_color="off")
    st.caption("Replan time is measured in this session from disruption to confirmed plan, so it reflects demo speed; "
               "the manual baseline is an assumption you can change. Mismatches compare the smart allocator with a "
               "first-free-room baseline against the same live arrival times.")
    st.dataframe(pd.DataFrame({
        "Measure from the problem statement": [
            "Time for a group to replan after a disruption", "Late arrivals the hotel anticipated",
            "Rooms left unsold or mismatched", "Complaint drivers caused by no pre-arrival preparation"],
        "Without a link": [f"about {base_min} min", f"0 of {m['disrupted']}", f"{m['naive_mm']} mismatches", f"{m['naive_mm']}"],
        "With StayLink": [f"{m['replan_median']:.0f} s measured" if m["replan_median"] is not None else "run a replan",
                          f"{m['disrupted']} of {m['disrupted']}", f"{m['smart_mm']} mismatches, {m['spare']} spare", f"{m['smart_mm']}"]}),
        hide_index=True)
    st.subheader("Architecture")
    st.graphviz_chart(ARCH)
