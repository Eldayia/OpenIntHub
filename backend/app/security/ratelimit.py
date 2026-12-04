"""In-memory sliding-window limiter (API rate limit, login lockout).

Suitable for a single-process deployment. Keys are pruned as they expire and
the table is swept when it grows past ``max_keys`` so memory stays bounded.
"""

from __future__ import annotations

import threading
import time
from collections import deque

# Login lockout: failed attempts per IP and email.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300.0


class SlidingWindowLimiter:
    """Allow at most ``max_events`` per ``key`` inside ``window_seconds``."""

    def __init__(self, max_events: int, window_seconds: float, *, max_keys: int = 10_000) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque[float]:
        events = self._events.get(key)
        if events is None:
            return deque()
        while events and events[0] <= now - self.window_seconds:
            events.popleft()
        return events

    def blocked(self, key: str) -> bool:
        """``True`` when ``key`` reached the limit (does not record anything)."""
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= self.max_events

    def hit(self, key: str) -> bool:
        """Record one event; return ``False`` when ``key`` is over the limit."""
        now = time.monotonic()
        with self._lock:
            events = self._events.get(key)
            if events is None:
                if len(self._events) >= self.max_keys:
                    self._sweep(now)
                events = self._events[key] = deque()
            while events and events[0] <= now - self.window_seconds:
                events.popleft()
            if len(events) >= self.max_events:
                return False
            events.append(now)
            return True

    def retry_after(self, key: str) -> int:
        """Seconds until the oldest event of ``key`` leaves the window."""
        with self._lock:
            events = self._recent(key, time.monotonic())
            if not events:
                return 0
            return max(1, int(events[0] + self.window_seconds - time.monotonic()) + 1)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    def _sweep(self, now: float) -> None:
        """Drop keys whose window is over; must be called with the lock held."""
        for key in [key for key, events in self._events.items() if not self._recent(key, now)]:
            del self._events[key]
