# StayLink: where the journey meets the stay

Smart travel and hospitality prototype for the problem statement
**"The Broken Link Between the Journey and the Stay"**.

Travel platforms know *when and how a guest is moving*. Hotels know *what they can offer*.
StayLink connects the two so a disruption detected on the traveler side triggers the right
action on the hotel side, before the guest reaches the front desk.

## What it does

| Area | Feature |
|---|---|
| Traveler side | Group profile (budget, diet, mobility, lateness tolerance), live journey status, 4 alternative plans, per-member veto reasons, one-tap group voting with consensus |
| Hotel side | Live arrival board, smart room allocation with reasons, staff tasks for front desk, housekeeping, kitchen and revenue, no-show risk with drivers, release and resale to a waitlist |
| Link between them | Orchestrator: every ETA change, cancellation or confirmed plan re-plans rooms, tasks and risk automatically |
| Disruption lab | Inject delays, cancellations and weather, then watch the cascade |
| Guest assistant | Retrieval over hotel policies (TF-IDF), optional Gemini phrasing |
| Impact | The four measurable points from the problem statement, with baselines |

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy on Streamlit Community Cloud

1. Push this folder to a GitHub repository (keep `app.py` and `requirements.txt` at the root).
2. Go to share.streamlit.io, choose **Create app**, select the repo, branch and `app.py`.
3. Optional Gemini: in **Advanced settings > Secrets** add `GEMINI_API_KEY = "your-key"`.
   Without it the app uses built-in rules and works fully.

## Structure

```
app.py                  navigation, session world, sidebar controls
staylink/models.py      dataclasses: Journey, Booking, Room, World
staylink/data.py        seed hotel (32 rooms) and 8 arriving groups
staylink/transport.py   journey feed (simulated) + disruption injection
staylink/actions.py     orchestrator: tasks, re-allocation, resale, plan confirmation
staylink/allocator.py   scoring-based room allocation + first-free-room baseline
staylink/noshow.py      NumPy logistic-regression no-show model
staylink/replan.py      alternative plans, member constraints, voting
staylink/knowledge.py   policy retrieval for the guest assistant
staylink/ai.py          optional Gemini calls with safe fallbacks
staylink/metrics.py     impact numbers
staylink/views.py       Streamlit pages
```

## Going from demo to real

- **Live journeys:** implement `TransportProvider.refresh` in `transport.py` against a flight or
  rail status API. Everything downstream already reads `delay_min`, `cancelled`, `weather_risk`.
- **Real hotel data:** replace `data.py` with reads from the hotel's PMS (rooms, bookings, guests).
- **No-show model:** retrain on the hotel's booking history using the same feature names in `noshow.py`.
- **Persistence:** state lives in the user's Streamlit session. Use SQLite or Postgres for a shared,
  multi-user deployment.

## Honest limits

Journey data, hotel data and the no-show training set are simulated. The replan time shown is measured
from the demo session, and the manual baseline is an assumption you can change on the Impact page.
Hotel policies in the assistant are demo text.
