"""Tests for application configuration loading."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    """Ensure each test loads settings from scratch."""
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def test_loads_values_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.delenv("ALLOWED_USER_ID", raising=False)
    monkeypatch.setenv("ALLOWED_USER_IDS", "42, 43")
    monkeypatch.setenv("ALLOWED_USERNAMES", "Alice, @Bob")
    monkeypatch.setenv("ADMIN_USER_IDS", "42")
    monkeypatch.setenv("DATA_DIR", "/tmp/downloads")
    monkeypatch.setenv("MP3_BITRATE", "192k")
    monkeypatch.setenv("MAX_UPLOAD_MB", "20")
    monkeypatch.setenv("OUTPUT_FILENAME_TEMPLATE", "{title}")
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "4")
    monkeypatch.setenv("PROGRESS_UPDATE_INTERVAL_SECONDS", "2.5")
    monkeypatch.setenv("RATE_LIMIT_MAX_JOBS", "5")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("SELECTION_TTL_MINUTES", "7")
    monkeypatch.setenv("ENABLE_LYRICS", "false")
    monkeypatch.setenv("LRCLIB_TIMEOUT", "20")

    settings = config.get_settings()

    assert settings.telegram_bot_token == "token"
    assert settings.allowed_user_ids == frozenset({42, 43})
    assert settings.allowed_usernames == frozenset({"alice", "bob"})
    assert settings.admin_user_ids == frozenset({42})
    assert settings.data_dir == Path("/tmp/downloads")
    assert settings.mp3_bitrate == "192k"
    assert settings.max_upload_mb == 20
    assert settings.output_filename_template == "{title}"
    assert settings.max_concurrent_jobs == 4
    assert settings.progress_update_interval_seconds == 2.5
    assert settings.rate_limit_max_jobs == 5
    assert settings.rate_limit_window_seconds == 60.0
    assert settings.selection_ttl_minutes == 7
    assert settings.enable_lyrics is False
    assert settings.lrclib_timeout == 20.0


def test_applies_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.delenv("ALLOWED_USER_ID", raising=False)
    monkeypatch.delenv("ALLOWED_USER_IDS", raising=False)
    monkeypatch.delenv("ALLOWED_USERNAMES", raising=False)
    monkeypatch.delenv("ADMIN_USER_IDS", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.delenv("MP3_BITRATE", raising=False)
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    monkeypatch.delenv("OUTPUT_FILENAME_TEMPLATE", raising=False)
    monkeypatch.delenv("MAX_CONCURRENT_JOBS", raising=False)
    monkeypatch.delenv("PROGRESS_UPDATE_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("RATE_LIMIT_MAX_JOBS", raising=False)
    monkeypatch.delenv("RATE_LIMIT_WINDOW_SECONDS", raising=False)
    monkeypatch.delenv("SELECTION_TTL_MINUTES", raising=False)
    monkeypatch.delenv("ENABLE_LYRICS", raising=False)
    monkeypatch.delenv("LRCLIB_TIMEOUT", raising=False)

    settings = config.get_settings()

    assert settings.allowed_user_ids is None
    assert settings.allowed_usernames is None
    assert settings.admin_user_ids is None
    assert settings.data_dir == Path("data")
    assert settings.mp3_bitrate == "320k"
    assert settings.max_upload_mb == 50
    assert settings.output_filename_template == "{title} - {artist}"
    assert settings.max_concurrent_jobs == 2
    assert settings.progress_update_interval_seconds == 1.5
    assert settings.rate_limit_max_jobs == 10
    assert settings.rate_limit_window_seconds == 3600.0
    assert settings.selection_ttl_minutes == 10
    assert settings.enable_lyrics is True
    assert settings.lrclib_timeout == 15.0


def test_raises_when_token_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="TELEGRAM_BOT_TOKEN"):
        config.get_settings()


def test_raises_when_allowed_user_id_is_not_an_integer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("ALLOWED_USER_ID", "not-a-number")

    with pytest.raises(RuntimeError, match="ALLOWED_USER_ID"):
        config.get_settings()


def test_raises_when_allowed_user_ids_is_not_an_integer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.delenv("ALLOWED_USER_ID", raising=False)
    monkeypatch.setenv("ALLOWED_USER_IDS", "42, not-a-number")

    with pytest.raises(RuntimeError, match="ALLOWED_USER_ID"):
        config.get_settings()


def test_unions_allowed_user_ids_with_legacy_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("ALLOWED_USER_IDS", "42, 43")
    monkeypatch.setenv("ALLOWED_USER_ID", "7")

    settings = config.get_settings()

    assert settings.allowed_user_ids == frozenset({7, 42, 43})


def test_normalizes_allowed_usernames(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.delenv("ALLOWED_USER_ID", raising=False)
    monkeypatch.delenv("ALLOWED_USER_IDS", raising=False)
    monkeypatch.setenv("ALLOWED_USERNAMES", " Alice , @Bob ; carol ")

    settings = config.get_settings()

    assert settings.allowed_usernames == frozenset({"alice", "bob", "carol"})


def test_normalizes_admin_user_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("ADMIN_USER_IDS", "7; 8, 9")

    settings = config.get_settings()

    assert settings.admin_user_ids == frozenset({7, 8, 9})


def test_raises_when_admin_user_ids_is_not_an_integer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("ADMIN_USER_IDS", "7, not-a-number")

    with pytest.raises(RuntimeError, match="ADMIN_USER_IDS"):
        config.get_settings()


def test_raises_when_max_upload_mb_is_not_positive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")

    with pytest.raises(RuntimeError, match="MAX_UPLOAD_MB"):
        config.get_settings()


def test_raises_when_max_concurrent_jobs_is_not_positive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "0")

    with pytest.raises(RuntimeError, match="MAX_CONCURRENT_JOBS"):
        config.get_settings()


def test_raises_when_progress_interval_is_not_a_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("PROGRESS_UPDATE_INTERVAL_SECONDS", "soon")

    with pytest.raises(RuntimeError, match="PROGRESS_UPDATE_INTERVAL_SECONDS"):
        config.get_settings()


def test_raises_when_rate_limit_max_jobs_is_negative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("RATE_LIMIT_MAX_JOBS", "-1")

    with pytest.raises(RuntimeError, match="RATE_LIMIT_MAX_JOBS"):
        config.get_settings()


def test_raises_when_rate_limit_window_is_not_positive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "0")

    with pytest.raises(RuntimeError, match="RATE_LIMIT_WINDOW_SECONDS"):
        config.get_settings()


def test_raises_when_selection_ttl_is_negative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("SELECTION_TTL_MINUTES", "-1")

    with pytest.raises(RuntimeError, match="SELECTION_TTL_MINUTES"):
        config.get_settings()


def test_raises_when_lrclib_timeout_is_not_positive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("LRCLIB_TIMEOUT", "0")

    with pytest.raises(RuntimeError, match="LRCLIB_TIMEOUT"):
        config.get_settings()


def test_raises_when_enable_lyrics_is_not_a_boolean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("ENABLE_LYRICS", "maybe")

    with pytest.raises(RuntimeError, match="ENABLE_LYRICS"):
        config.get_settings()
