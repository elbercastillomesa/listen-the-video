"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _get_optional_int(name: str) -> int | None:
    """Read an optional integer environment variable."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"{name} must be an integer, got {raw!r}. "
            "Leave it empty to allow any user."
        ) from exc


def _get_optional_float(name: str) -> float | None:
    """Read an optional numeric environment variable."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got {raw!r}.") from exc


def _get_optional_bool(name: str) -> bool | None:
    """Read an optional boolean environment variable."""
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return None
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(
        f"{name} must be a boolean (true/false), got {raw!r}."
    )


def _get_user_ids() -> frozenset[int] | None:
    """Read the allowed Telegram user ids.

    Accepts ``ALLOWED_USER_IDS`` (comma-separated) and the legacy single-id
    ``ALLOWED_USER_ID``; values from both are unioned. An empty result means no
    user is restricted by id.
    """
    raw = os.getenv("ALLOWED_USER_IDS", "") + "," + os.getenv("ALLOWED_USER_ID", "")
    ids: set[int] = set()
    for token in raw.replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            ids.add(int(token))
        except ValueError as exc:
            raise RuntimeError(
                "ALLOWED_USER_IDS and ALLOWED_USER_ID must be comma-separated "
                f"integers, got {token!r}."
            ) from exc
    return frozenset(ids) or None


def _get_usernames() -> frozenset[str] | None:
    """Read the allowed Telegram usernames.

    Accepts ``ALLOWED_USERNAMES`` (comma-separated). A leading ``@`` and any
    surrounding whitespace are stripped, and values are lowercased since
    Telegram usernames are case-insensitive. An empty result means no user is
    restricted by username.
    """
    names: set[str] = set()
    for token in os.getenv("ALLOWED_USERNAMES", "").replace(";", ",").split(","):
        name = token.strip().lstrip("@").lower()
        if name:
            names.add(name)
    return frozenset(names) or None


def _get_admin_ids() -> frozenset[int] | None:
    """Read the admin (owner) Telegram user ids from ``ADMIN_USER_IDS``.

    Accepts a comma-separated list. An empty result means no explicit admin is
    configured, in which case the allow-listed user is treated as the owner.
    """
    ids: set[int] = set()
    for token in os.getenv("ADMIN_USER_IDS", "").replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            ids.add(int(token))
        except ValueError as exc:
            raise RuntimeError(
                f"ADMIN_USER_IDS must be comma-separated integers, got {token!r}."
            ) from exc
    return frozenset(ids) or None


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the bot."""

    telegram_bot_token: str
    allowed_user_ids: frozenset[int] | None
    allowed_usernames: frozenset[str] | None
    admin_user_ids: frozenset[int] | None
    data_dir: Path
    mp3_bitrate: str
    max_upload_mb: int
    output_filename_template: str
    max_concurrent_jobs: int
    progress_update_interval_seconds: float
    rate_limit_max_jobs: int
    rate_limit_window_seconds: float
    selection_ttl_minutes: int
    enable_lyrics: bool
    lrclib_timeout: float


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache the application settings.

    Raises:
        RuntimeError: if the required bot token is missing.
    """
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and fill it in."
        )

    max_upload_mb = _get_optional_int("MAX_UPLOAD_MB")
    if max_upload_mb is not None and max_upload_mb <= 0:
        raise RuntimeError(
            f"MAX_UPLOAD_MB must be a positive integer, got {max_upload_mb}."
        )

    max_concurrent_jobs = _get_optional_int("MAX_CONCURRENT_JOBS")
    if max_concurrent_jobs is not None and max_concurrent_jobs <= 0:
        raise RuntimeError(
            f"MAX_CONCURRENT_JOBS must be a positive integer, got {max_concurrent_jobs}."
        )

    progress_interval = _get_optional_float("PROGRESS_UPDATE_INTERVAL_SECONDS")
    if progress_interval is not None and progress_interval < 0:
        raise RuntimeError(
            "PROGRESS_UPDATE_INTERVAL_SECONDS must be zero or greater, got "
            f"{progress_interval}."
        )

    rate_limit_max = _get_optional_int("RATE_LIMIT_MAX_JOBS")
    if rate_limit_max is not None and rate_limit_max < 0:
        raise RuntimeError(
            f"RATE_LIMIT_MAX_JOBS must be zero or greater, got {rate_limit_max}."
        )

    rate_limit_window = _get_optional_float("RATE_LIMIT_WINDOW_SECONDS")
    if rate_limit_window is not None and rate_limit_window <= 0:
        raise RuntimeError(
            "RATE_LIMIT_WINDOW_SECONDS must be greater than zero, got "
            f"{rate_limit_window}."
        )

    selection_ttl_minutes = _get_optional_int("SELECTION_TTL_MINUTES")
    if selection_ttl_minutes is not None and selection_ttl_minutes < 0:
        raise RuntimeError(
            f"SELECTION_TTL_MINUTES must be zero or greater, got {selection_ttl_minutes}."
        )

    lrclib_timeout = _get_optional_float("LRCLIB_TIMEOUT")
    if lrclib_timeout is not None and lrclib_timeout <= 0:
        raise RuntimeError(
            f"LRCLIB_TIMEOUT must be greater than zero, got {lrclib_timeout}."
        )

    enable_lyrics = _get_optional_bool("ENABLE_LYRICS")

    return Settings(
        telegram_bot_token=token,
        allowed_user_ids=_get_user_ids(),
        allowed_usernames=_get_usernames(),
        admin_user_ids=_get_admin_ids(),
        data_dir=Path(os.getenv("DATA_DIR", "data")).expanduser(),
        mp3_bitrate=os.getenv("MP3_BITRATE", "320k").strip() or "320k",
        max_upload_mb=max_upload_mb or 50,
        # Empty value keeps the downloaded file's original name.
        output_filename_template=os.getenv(
            "OUTPUT_FILENAME_TEMPLATE", "{title} - {artist}"
        ).strip(),
        max_concurrent_jobs=max_concurrent_jobs or 2,
        progress_update_interval_seconds=(
            progress_interval if progress_interval is not None else 1.5
        ),
        rate_limit_max_jobs=rate_limit_max if rate_limit_max is not None else 10,
        rate_limit_window_seconds=(
            rate_limit_window if rate_limit_window is not None else 3600.0
        ),
        selection_ttl_minutes=(
            selection_ttl_minutes if selection_ttl_minutes is not None else 10
        ),
        enable_lyrics=enable_lyrics if enable_lyrics is not None else True,
        lrclib_timeout=lrclib_timeout if lrclib_timeout is not None else 15.0,
    )
