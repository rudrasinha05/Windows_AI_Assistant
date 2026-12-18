"""Secret redaction and secure credential lookup for SILVI."""
from __future__ import annotations
import os
from pathlib import Path
import re

from ..core.config import HOME, LEGACY_HOME

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{20,}"),
    re.compile(r"ghp_[0-9A-Za-z]{20,}"),
    re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?([A-Za-z0-9\-_\.]{12,})['\"]?"),
]


def redact_secrets(text: str) -> str:
    """Replace known credential/token patterns with [REDACTED]."""
    if not text:
        return text
    out = text
    for pat in _SECRET_PATTERNS[:4]:
        out = pat.sub("[REDACTED]", out)
    out = _SECRET_PATTERNS[4].sub(lambda m: f"{m.group(1)}=[REDACTED]", out)
    return out


def get_gemini_api_key() -> str | None:
    """Resolve Gemini API key from env, keyring, or user-local key file (never hardcoded)."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    try:
        import keyring
        val = keyring.get_password("silvi", "gemini_api_key")
        if val and val.strip():
            return val.strip()
    except Exception:
        pass
    for candidate in (HOME / "gemini_key.txt", LEGACY_HOME / "gemini_key.txt"):
        if candidate.is_file():
            val = candidate.read_text(encoding="utf-8", errors="ignore").strip()
            if val:
                return val
    return None
