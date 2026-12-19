import streamlit as st

from staylink import ai, views
from staylink.actions import process
from staylink.data import build_world
from staylink.transport import poll

st.set_page_config(page_title="StayLink", page_icon="🧭", layout="wide")

PAGES = {
    "Command center": views.command_center,
    "Traveler side": views.traveler_view,
    "Hotel side": views.hotel_view,
    "Disruption lab": views.disruption_lab,
    "Guest assistant": views.guest_assistant,
    "Impact": views.impact_view,
}


def get_world():
    if "world" not in st.session_state:
        w = build_world()
        process(w)
        w.events.clear()
        st.session_state["world"] = w
    return st.session_state["world"]


w = get_world()
with st.sidebar:
    st.markdown("## StayLink")
    st.caption("Where the journey meets the stay")
    page = st.radio("Navigate", list(PAGES), label_visibility="collapsed")
    st.divider()
    st.caption(f"Simulated clock: {w.now:%a %d %b, %H:%M}")
    if st.button("Poll live feeds (simulated)"):
        n0 = len(w.events)
        poll(w)
        process(w)
        st.toast(f"{len(w.events) - n0} update(s) detected")
    if st.button("Reset demo"):
        for k in list(st.session_state):
            del st.session_state[k]
        st.rerun()
    st.caption("AI: Gemini connected" if ai.has_key() else "AI: built-in rules (add GEMINI_API_KEY to use Gemini)")

PAGES[page](w)
