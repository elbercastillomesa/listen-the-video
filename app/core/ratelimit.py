"""Per-user sliding-window rate limiting for job submissions.

Kept free of Telegram imports so it can be reused and tested in isolation.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    """Allow at most ``max_jobs`` attempts per user within ``window_seconds``.

    A ``max_jobs`` of zero (or less) disables limiting entirely. The clock is
    injectable so tests can advance time without sleeping.
    """

    def __init__(
        self,
        max_jobs: int,
        window_seconds: float,
        *,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_jobs = max_jobs
        self._window_seconds = window_seconds
        self._now = now
        self._events: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, user_id: int) -> bool:
        """Record an attempt for ``user_id`` and report whether it is allowed."""
        if self._max_jobs <= 0:
            return True

        now = self._now()
        events = self._events[user_id]
        cutoff = now - self._window_seconds
        while events and events[0] <= cutoff:
            events.popleft()

        if len(events) >= self._max_jobs:
            return False

        events.append(now)
        return True
