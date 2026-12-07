"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from app.config import Settings


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Return a factory that builds Settings with sensible test defaults."""

    def _make(**overrides: object) -> Settings:
        values: dict[str, object] = {
            "telegram_bot_token": "test-token",
            "allowed_user_ids": None,
            "allowed_usernames": None,
            "data_dir": Path("data"),
            "mp3_bitrate": "320k",
            "max_upload_mb": 50,
            "output_filename_template": "{artist} - {title}",
            "max_concurrent_jobs": 2,
            # Zero keeps every progress edit in tests deterministic.
            "progress_update_interval_seconds": 0.0,
            "rate_limit_max_jobs": 10,
            "rate_limit_window_seconds": 3600.0,
            # Caching off by default so unit tests never touch the disk cache;
            # tests that exercise it opt in with an explicit `cache_dir`.
            "cache_enabled": False,
            "cache_ttl_days": 30,
            "cache_dir": Path("data") / "cache",
        }
        values.update(overrides)
        return Settings(**values)  # type: ignore[arg-type]

    return _make
