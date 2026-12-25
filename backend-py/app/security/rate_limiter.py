"""Sliding-window rate limiter kept in memory (one backend process). For several instances, back it with Redis."""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from datetime import timedelta

from app.config import get_settings
from app.errors import ApiError


class RateLimiter:
    def __init__(self, enabled: bool | None = None):
        self._enabled = enabled
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.time()

    @property
    def enabled(self) -> bool:
        return get_settings().rate_limits_enabled if self._enabled is None else self._enabled

    def set_enabled(self, enabled: bool | None) -> None:
        """Tests: force on/off (None = follow settings)."""
        self._enabled = enabled

    def consume(self, key: str, max_events: int, window: timedelta) -> None:
        """Counts one event for key; raises 429 when max_events already happened within window."""
        if not self.enabled:
            return
        now = time.time()
        with self._lock:
            self._sweep(now)
            q = self._hits.setdefault(key, deque())
            self._evict(q, now, window)
            if len(q) >= max_events:
                raise self._too_many(self._retry_after(q, now, window))
            q.append(now)

    def try_consume(self, key: str, max_events: int, window: timedelta) -> bool:
        """Like consume, but returns False instead of raising (where the caller must stay silent)."""
        try:
            self.consume(key, max_events, window)
            return True
        except ApiError:
            return False

    def assert_below(self, key: str, max_events: int, window: timedelta) -> None:
        """Raises 429 if key already has max_events or more in the window (records nothing)."""
        if not self.enabled:
            return
        now = time.time()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                return
            self._evict(q, now, window)
            if len(q) >= max_events:
                raise self._too_many(self._retry_after(q, now, window))

    def record(self, key: str, window: timedelta) -> None:
        now = time.time()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            self._evict(q, now, window)
            q.append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    @staticmethod
    def _evict(q: deque[float], now: float, window: timedelta) -> None:
        cutoff = now - window.total_seconds()
        while q and q[0] <= cutoff:
            q.popleft()

    @staticmethod
    def _retry_after(q: deque[float], now: float, window: timedelta) -> int:
        if not q:
            return 1
        return max(1, math.ceil(q[0] + window.total_seconds() - now))

    @staticmethod
    def _too_many(seconds: int) -> ApiError:
        human = f"{(seconds + 59) // 60} minutes" if seconds >= 120 else f"{seconds} seconds"
        return ApiError(429, "RATE_LIMITED", f"Too many attempts. Please try again in {human}.", {"retryAfterSeconds": seconds})

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < 600 or len(self._hits) < 1000:
            return
        self._last_sweep = now
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] > 7200]:
            del self._hits[key]


limiter = RateLimiter()
