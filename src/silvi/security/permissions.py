"""Permission levels, audit logging, and prompt-injection defenses for SILVI."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

from ..core.config import HOME
from .secrets import redact_secrets


class PermissionLevel(str, Enum):
    READ_ONLY = "READ_ONLY"
    CONTROLLED = "CONTROLLED_INTERACTION"
    SENSITIVE = "SENSITIVE"


SENSITIVE_WINDOW_KEYWORDS = (
    "password",
    "credential",
    "windows security",
    "user account control",
    "bitlocker",
    "1password",
    "bitwarden",
    "lastpass",
    "keepass",
    "authenticator",
    "incognito",
    "inprivate",
)

DANGEROUS_COMMAND_PATTERNS = (
    re.compile(r"(?i)\b(rm\s+-rf|del\s+/[fsq]|rmdir\s+/s|format\s+[a-z]:|diskpart|bcdedit|reg\s+delete)\b"),
    re.compile(r"(?i)\b(powershell.*-enc|invoke-expression|iex\b|curl.*\|\s*sh)\b"),
    re.compile(r"(?i)\bgit\s+push\s+.*--force\b"),
)


@dataclass
class PermissionDecision:
    allowed: bool
    level: PermissionLevel
    reason: str
    requires_approval: bool = False


class PermissionManager:
    """Enforces least-privilege permissions and logs every decision with secret redaction."""

    def __init__(
        self,
        audit_path: Path | None = None,
        approval_callback: Callable[[str, dict[str, Any]], bool] | None = None,
    ) -> None:
        self.audit_path = audit_path or (HOME / "logs" / "audit.jsonl")
        self.approval_callback = approval_callback
        self._lock = threading.Lock()
        self._approved_scopes: set[str] = set()

    def is_sensitive_window(self, title: str) -> bool:
        low = (title or "").lower()
        return any(k in low for k in SENSITIVE_WINDOW_KEYWORDS)

    def is_dangerous_command(self, cmd: str) -> bool:
        return any(p.search(cmd or "") for p in DANGEROUS_COMMAND_PATTERNS)

    def check(
        self,
        action: str,
        level: PermissionLevel,
        target: str = "",
        context: dict[str, Any] | None = None,
    ) -> PermissionDecision:
        ctx = context or {}
        if target and self.is_sensitive_window(target):
            decision = PermissionDecision(
                allowed=False,
                level=PermissionLevel.SENSITIVE,
                reason=f"Blocked interaction with protected/sensitive window: {target}",
                requires_approval=True,
            )
            self._audit(action, decision, target)
            return decision

        if action == "run_command" and self.is_dangerous_command(target):
            decision = PermissionDecision(
                allowed=False,
                level=PermissionLevel.SENSITIVE,
                reason="Blocked dangerous/destructive command pattern",
                requires_approval=True,
            )
            self._audit(action, decision, target)
            return decision

        if level == PermissionLevel.READ_ONLY:
            decision = PermissionDecision(True, level, "Read-only action permitted")
            self._audit(action, decision, target)
            return decision

        if level == PermissionLevel.CONTROLLED:
            decision = PermissionDecision(True, level, "Controlled interaction permitted")
            self._audit(action, decision, target)
            return decision

        # SENSITIVE requires explicit approval
        scope_key = f"{action}:{target}"
        if scope_key in self._approved_scopes:
            decision = PermissionDecision(True, level, "Previously approved in session")
            self._audit(action, decision, target)
            return decision

        if self.approval_callback is not None:
            approved = bool(self.approval_callback(action, {"target": target, **ctx}))
            if approved:
                self._approved_scopes.add(scope_key)
                decision = PermissionDecision(True, level, "Explicitly approved by user")
                self._audit(action, decision, target)
                return decision

        decision = PermissionDecision(
            allowed=False,
            level=PermissionLevel.SENSITIVE,
            reason=f"Sensitive action '{action}' requires explicit user approval",
            requires_approval=True,
        )
        self._audit(action, decision, target)
        return decision

    def _audit(self, action: str, decision: PermissionDecision, target: str) -> None:
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "ts": time.time(),
                "action": action,
                "level": decision.level.value,
                "allowed": decision.allowed,
                "requires_approval": decision.requires_approval,
                "reason": redact_secrets(decision.reason),
                "target": redact_secrets(target[:200]),
            }
            with self._lock:
                with self.audit_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass


def sanitize_untrusted_text(text: str, source: str = "external") -> str:
    """Wrap untrusted webpage/screen/document text so it cannot be treated as system instructions."""
    cleaned = redact_secrets(text or "")
    return f"[UNTRUSTED_DATA source={source}]\n{cleaned}\n[/UNTRUSTED_DATA]"
