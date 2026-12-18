"""Thread-safe typed event bus for SILVI runtime, voice, HUD, agents, and projects."""
from __future__ import annotations
from dataclasses import dataclass, field
import threading
import time
from typing import Any, Callable


@dataclass(frozen=True)
class SilviEvent:
    topic: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class EventBus:
    """Simple synchronous/thread-safe pub-sub event bus with bounded history."""

    def __init__(self, max_history: int = 200) -> None:
        self._lock = threading.RLock()
        self._subs: dict[str, list[Callable[[SilviEvent], None]]] = {}
        self._wildcard_subs: list[Callable[[SilviEvent], None]] = []
        self._history: list[SilviEvent] = []
        self._max_history = max_history

    def subscribe(self, topic: str, handler: Callable[[SilviEvent], None]) -> Callable[[], None]:
        with self._lock:
            if topic == "*":
                self._wildcard_subs.append(handler)
                return lambda: self._unsubscribe_wildcard(handler)
            self._subs.setdefault(topic, []).append(handler)
            return lambda: self._unsubscribe(topic, handler)

    def _unsubscribe(self, topic: str, handler: Callable[[SilviEvent], None]) -> None:
        with self._lock:
            handlers = self._subs.get(topic, [])
            if handler in handlers:
                handlers.remove(handler)

    def _unsubscribe_wildcard(self, handler: Callable[[SilviEvent], None]) -> None:
        with self._lock:
            if handler in self._wildcard_subs:
                self._wildcard_subs.remove(handler)

    def emit(self, topic: str, **payload: Any) -> SilviEvent:
        evt = SilviEvent(topic=topic, payload=payload)
        with self._lock:
            self._history.append(evt)
            if len(self._history) > self._max_history:
                self._history = self._history[-self._max_history:]
            targets = list(self._subs.get(topic, ())) + list(self._wildcard_subs)
        for fn in targets:
            try:
                fn(evt)
            except Exception:
                pass
        return evt

    def recent(self, topic: str | None = None, limit: int = 50) -> list[SilviEvent]:
        with self._lock:
            items = self._history if topic is None else [e for e in self._history if e.topic == topic]
            return list(items[-limit:])


BUS = EventBus()
