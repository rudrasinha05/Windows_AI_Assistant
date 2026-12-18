"""Wake-phrase matching for SILVI (supports default 'SILVI' and custom phrases)."""
from __future__ import annotations
import re
from typing import Iterable

DEFAULT_WAKE_PHRASES = (
    "silvi",
    "सिल्वी",
    "hey silvi",
    "ok silvi",
    "hello silvi",
    "uth jao",
    "उठ जाओ",
)


class WakeWordDetector:
    """Normalizes transcripts and checks for SILVI or user-configured wake phrases."""

    def __init__(self, custom_phrases: Iterable[str] | None = None) -> None:
        phrases = list(DEFAULT_WAKE_PHRASES)
        if custom_phrases:
            for p in custom_phrases:
                cleaned = (p or "").strip().lower()
                if cleaned and cleaned not in phrases:
                    phrases.append(cleaned)
        self.phrases = tuple(phrases)

    def detect(self, transcript: str) -> tuple[bool, str]:
        """Returns (matched, remainder_after_wake_phrase)."""
        raw = (transcript or "").strip()
        if not raw:
            return False, ""
        low = raw.lower()
        for phrase in self.phrases:
            if phrase in low:
                idx = low.find(phrase)
                after = raw[idx + len(phrase):].lstrip(" ,.:;!?-")
                return True, after
        # Fuzzy English phonetic variants of SILVI
        if re.search(r"\b(silvy|sylvie|silvee|cilvi)\b", low):
            m = re.search(r"\b(silvy|sylvie|silvee|cilvi)\b", low)
            after = raw[m.end():].lstrip(" ,.:;!?-") if m else ""
            return True, after
        return False, raw
