"""Optional Gemini layer. Everything works without a key; Gemini only improves phrasing."""
from __future__ import annotations

import os

import requests

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")


def _key() -> str | None:
    if os.getenv("GEMINI_API_KEY"):
        return os.getenv("GEMINI_API_KEY")
    try:
        import streamlit as st
        return st.secrets.get("GEMINI_API_KEY")
    except Exception:
        return None


def has_key() -> bool:
    return bool(_key())


def generate(prompt: str, fallback: str, timeout: int = 15) -> str:
    key = _key()
    if not key:
        return fallback
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=timeout)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return fallback
