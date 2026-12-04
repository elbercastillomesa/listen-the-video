"""Tests for the per-user sliding-window rate limiter."""

from __future__ import annotations

from app.core.ratelimit import RateLimiter


class _Clock:
    """A controllable monotonic clock for deterministic window tests."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_allows_up_to_the_limit() -> None:
    limiter = RateLimiter(max_jobs=2, window_seconds=60, now=_Clock())

    assert limiter.allow(1) is True
    assert limiter.allow(1) is True
    assert limiter.allow(1) is False


def test_sliding_window_frees_slots() -> None:
    clock = _Clock()
    limiter = RateLimiter(max_jobs=1, window_seconds=60, now=clock)

    assert limiter.allow(1) is True
    assert limiter.allow(1) is False

    clock.advance(59)
    assert limiter.allow(1) is False

    clock.advance(1)
    assert limiter.allow(1) is True


def test_limits_are_per_user() -> None:
    limiter = RateLimiter(max_jobs=1, window_seconds=60, now=_Clock())

    assert limiter.allow(1) is True
    assert limiter.allow(2) is True
    assert limiter.allow(1) is False
    assert limiter.allow(2) is False


def test_zero_disables_limiting() -> None:
    limiter = RateLimiter(max_jobs=0, window_seconds=60, now=_Clock())

    assert all(limiter.allow(1) for _ in range(100))
