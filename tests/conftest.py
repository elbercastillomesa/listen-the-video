"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

from app.config import Settings
from app.core import formats


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Return a factory that builds Settings with sensible test defaults."""

    def _make(**overrides: object) -> Settings:
        values: dict[str, object] = {
            "telegram_bot_token": "test-token",
            "allowed_user_ids": None,
            "allowed_usernames": None,
            "data_dir": Path("data"),
            "output_format": formats.DEFAULT_FORMAT,
            "max_upload_mb": 50,
            "output_filename_template": "{artist} - {title}",
            "max_concurrent_jobs": 2,
            # Zero keeps every progress edit in tests deterministic.
            "progress_update_interval_seconds": 0.0,
            "rate_limit_max_jobs": 10,
            "rate_limit_window_seconds": 3600.0,
            "selection_ttl_minutes": 10,
            "enable_lyrics": True,
            "lrclib_timeout": 15.0,
        }
        values.update(overrides)
        return Settings(**values)  # type: ignore[arg-type]

    return _make
