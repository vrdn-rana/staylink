"""No-show / cancellation risk model (logistic regression, implemented in NumPy).

Trained on synthetic history so the demo is self-contained. In production, retrain on the
hotel's own PMS booking history (same feature names) - nothing else in the app changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

FEATURES = ["advance_days", "prepaid", "group_size", "delay_min", "cancelled",
            "weather_risk", "past_noshows", "late_arrival"]
LABELS = {
    "advance_days": "Booked far in advance", "prepaid": "Prepaid", "group_size": "Group size",
    "delay_min": "Journey delay", "cancelled": "Journey cancelled", "weather_risk": "Weather risk",
    "past_noshows": "Past no-shows", "late_arrival": "Late-night arrival",
}


def _synthetic(n: int = 5000, seed: int = 7):
    rng = np.random.default_rng(seed)
    adv = rng.integers(0, 90, n)
    prepaid = rng.integers(0, 2, n)
    size = rng.integers(1, 11, n)
    delay = rng.choice([0, 0, 0, 15, 30, 60, 120, 240, 480], n)
    cancelled = (rng.random(n) < 0.04).astype(int)
    weather = rng.random(n) ** 3
    past = np.clip(rng.poisson(0.2, n), 0, 3)
    late = (rng.random(n) < 0.2).astype(int)
    z = (-2.7 + 0.012 * adv - 1.3 * prepaid - 0.08 * size + 0.004 * delay + 3.2 * cancelled
         + 1.2 * weather + 0.35 * past + 0.5 * late)
    y = (rng.random(n) < 1 / (1 + np.exp(-z))).astype(int)
    X = np.column_stack([adv, prepaid, size, delay, cancelled, weather, past, late]).astype(float)
    return X, y


@dataclass
class Model:
    mu: np.ndarray
    sd: np.ndarray
    beta: np.ndarray            # beta[0] is the intercept

    def z(self, X):
        return (X - self.mu) / self.sd

    def proba(self, X):
        Z = self.z(X)
        return 1 / (1 + np.exp(-(self.beta[0] + Z @ self.beta[1:])))


def _fit(X, y, l2: float = 1e-3) -> Model:
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Zb = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    beta = np.zeros(Zb.shape[1])
    for _ in range(25):                                    # Newton / IRLS steps
        p = 1 / (1 + np.exp(-Zb @ beta))
        H = (Zb.T * (p * (1 - p))) @ Zb + l2 * np.eye(len(beta))
        beta -= np.linalg.solve(H, Zb.T @ (p - y) + l2 * beta)
    return Model(mu, sd, beta)


def _auc(y, s) -> float:
    ranks = np.empty(len(s))
    ranks[s.argsort()] = np.arange(1, len(s) + 1)
    n1 = y.sum()
    n0 = len(y) - n1
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


@lru_cache(maxsize=1)
def get_model():
    X, y = _synthetic()
    idx = np.random.default_rng(1).permutation(len(X))
    cut = int(len(X) * 0.75)
    tr, te = idx[:cut], idx[cut:]
    model = _fit(X[tr], y[tr])
    return model, _auc(y[te], model.proba(X[te]))


def _vector(b, delay_min, cancelled, weather, late):
    return np.array([[b.advance_days, int(b.prepaid), b.size, delay_min, int(cancelled),
                      weather, b.past_noshows, int(late)]], dtype=float)


def predict(b, delay_min: int, cancelled: bool, weather: float, late: bool) -> float:
    model, _ = get_model()
    return float(model.proba(_vector(b, delay_min, cancelled, weather, late))[0])


def drivers(b, delay_min: int, cancelled: bool, weather: float, late: bool, top: int = 3):
    """Top contributions pushing risk up (positive) or down (negative)."""
    model, _ = get_model()
    contrib = model.z(_vector(b, delay_min, cancelled, weather, late))[0] * model.beta[1:]
    order = np.argsort(-np.abs(contrib))[:top]
    return [(LABELS[FEATURES[i]], float(contrib[i])) for i in order]
