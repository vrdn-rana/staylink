"""Guest assistant: retrieval over hotel policies (TF-IDF), optional Gemini for phrasing."""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np

from . import ai

STOP = set("a an and are as at be by can do for from have how i if in is it me my of on or our so that the "
           "their there they this to we what when where which who will with you your at any".split())

POLICIES = [
    ("Check-in and check-out", "Standard check-in is from 14:00 and check-out is at 11:00. Early check-in depends on room readiness; rooms are prepared by each guest's tracked arrival time."),
    ("Late arrival", "Late arrivals are welcome at any hour. The night desk is staffed all night and room keys are kept ready. Guests tracked in transit keep their room even if they arrive after midnight."),
    ("Delayed or cancelled journeys", "If a train or flight is delayed by more than 3 hours or cancelled, the booking can be shifted once at no charge. The hotel is alerted automatically when a disruption is detected."),
    ("Cancellation", "Free cancellation up to 24 hours before check-in. Inside 24 hours the first night is charged, unless the cancellation is caused by a tracked travel disruption."),
    ("No-show", "A room not claimed by 02:00 is treated as a no-show. Guests tracked in transit are held for longer. Rooms released after a confirmed cancellation may be resold."),
    ("Dining", "The restaurant serves from 07:00 to 22:30. Guests arriving later can have a packed meal ready at the front desk."),
    ("Dietary needs", "Vegetarian and Jain meals are available at every meal. Tell us in advance and the kitchen prepares them fresh, including packed late-night meals."),
    ("Accessibility", "All ground-floor rooms are wheelchair accessible and close to the lift and main entrance. Porch assistance and a wheelchair can be arranged before arrival."),
    ("Group bookings", "Families and groups can request connecting rooms or rooms on the same floor. Requests made before arrival are matched automatically where rooms allow."),
    ("Transfers", "Airport and railway station pickup can be arranged on request and is chargeable. Share your train or flight number so the driver tracks your live arrival."),
    ("Parking and Wi-Fi", "Free covered parking for in-house guests and complimentary Wi-Fi in rooms and public areas."),
    ("Children and extra beds", "Children under 6 stay free using existing bedding. An extra bed can be added to Standard and Deluxe rooms for an additional charge."),
]


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


@lru_cache(maxsize=1)
def _index():
    """TF-IDF matrix over the policy snippets (plain NumPy, no ML library needed)."""
    docs = [_tokens(f"{t}. {x}") for t, x in POLICIES]
    vocab = {w: i for i, w in enumerate(sorted({w for d in docs for w in d}))}
    df = np.zeros(len(vocab))
    for d in docs:
        for w in set(d):
            df[vocab[w]] += 1
    idf = np.log((1 + len(docs)) / (1 + df)) + 1
    return vocab, idf, np.array([_vec(d, vocab, idf) for d in docs])


def _vec(tokens, vocab, idf):
    v = np.zeros(len(vocab))
    for w in tokens:
        if w in vocab:
            v[vocab[w]] += 1
    v = v * idf
    n = np.linalg.norm(v)
    return v / n if n else v


def retrieve(q: str, k: int = 2):
    vocab, idf, mat = _index()
    sims = mat @ _vec(_tokens(q), vocab, idf)
    order = sims.argsort()[::-1][:k]
    return [(POLICIES[i][0], POLICIES[i][1], float(sims[i])) for i in order if sims[i] > 0.05]


def answer(q: str, context: str = "") -> tuple[str, list]:
    hits = retrieve(q)
    if not hits:
        return "I could not find that in the hotel policies. Please contact the front desk and they will help.", []
    snippets = "\n".join(f"- {t}: {x}" for t, x, _ in hits)
    fallback = f"{hits[0][1]}"
    prompt = ("You are a hotel guest assistant. Answer using ONLY the policy snippets. Be brief and friendly.\n"
              f"Guest context: {context or 'none'}\nPolicies:\n{snippets}\nQuestion: {q}")
    return ai.generate(prompt, fallback), hits
