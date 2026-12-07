"""Best-effort on-disk caches for track metadata and cover art.

Both stores keep their files under ``DATA_DIR/cache`` so the work-dir cleanup
never removes them. Every operation is best-effort: a missing, unreadable,
corrupt or expired entry is simply a miss, and a failed write is logged and
ignored, so a broken cache can never fail a build.

Entries carry a ``stored_at`` timestamp and are dropped once older than the
configured TTL. Writes are atomic (a temp file plus ``os.replace``) so a
concurrent reader never sees a half-written file.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.core.matching import normalize

logger = logging.getLogger(__name__)

_SECONDS_PER_DAY = 86_400
_DEFAULT_COVER_MIME = "image/jpeg"


def _key(*parts: str | None) -> str:
    """Return a stable, filesystem-safe key for a set of identifying strings.

    The parts are normalized (case, accents and punctuation folded) so the same
    track typed slightly differently still maps to one entry.
    """
    joined = "|".join(normalize(part) for part in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict | None:
    """Read a JSON object from `path`, returning None for any problem."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _atomic_write(path: Path, data: bytes) -> None:
    """Write `data` to `path` via a temp file, never raising on I/O errors."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, path)
        except OSError:
            os.unlink(tmp_name)
            raise
    except OSError as exc:
        logger.warning("Could not write cache file %s: %s", path, exc)


def _write_json(path: Path, payload: dict) -> None:
    _atomic_write(path, json.dumps(payload).encode("utf-8"))


class _FileCache:
    """Shared TTL bookkeeping for the file-backed caches."""

    def __init__(
        self, directory: Path, ttl_seconds: float | None, *, now=time.time
    ) -> None:
        self._dir = Path(directory)
        self._ttl = ttl_seconds
        self._clock = now

    def _is_fresh(self, stored_at: object) -> bool:
        """True when an entry is still within its TTL (or the TTL is disabled)."""
        if not self._ttl or self._ttl <= 0:
            return True
        if not isinstance(stored_at, (int, float)):
            return False
        return self._clock() - float(stored_at) <= self._ttl


class MetadataCache(_FileCache):
    """Cache mapping a track's artist and title to its merged metadata dict."""

    def _path(self, artist: str | None, title: str | None) -> Path:
        return self._dir / f"{_key(artist, title)}.json"

    def get(self, artist: str | None, title: str | None) -> dict | None:
        """Return the cached metadata dict for the track, or None on a miss."""
        payload = _read_json(self._path(artist, title))
        if payload is None or not self._is_fresh(payload.get("stored_at")):
            return None
        data = payload.get("data")
        return data if isinstance(data, dict) else None

    def put(self, artist: str | None, title: str | None, data: dict) -> None:
        """Store the metadata dict for the track."""
        payload = {"stored_at": self._clock(), "data": data}
        _write_json(self._path(artist, title), payload)


class CoverCache(_FileCache):
    """Cache storing cover-art bytes together with their MIME type."""

    def _paths(self, url: str) -> tuple[Path, Path]:
        key = _key(url)
        return self._dir / f"{key}.bin", self._dir / f"{key}.json"

    def get(self, url: str) -> tuple[str, bytes] | None:
        """Return ``(mime, bytes)`` for the cover URL, or None on a miss."""
        data_path, meta_path = self._paths(url)
        meta = _read_json(meta_path)
        if meta is None or not self._is_fresh(meta.get("stored_at")):
            return None
        try:
            data = data_path.read_bytes()
        except OSError:
            return None
        if not data:
            return None
        return str(meta.get("mime") or _DEFAULT_COVER_MIME), data

    def put(self, url: str, mime: str, data: bytes) -> None:
        """Store the cover bytes and their MIME type for the URL."""
        data_path, meta_path = self._paths(url)
        # Write the bytes first so a present metadata file implies present data.
        _atomic_write(data_path, data)
        _write_json(meta_path, {"stored_at": self._clock(), "mime": mime})


@dataclass(frozen=True)
class Caches:
    """The metadata and cover caches, with None entries when caching is off."""

    metadata: MetadataCache | None
    cover: CoverCache | None


def build_caches(settings: Settings) -> Caches:
    """Build the caches from settings, or empty ones when caching is disabled."""
    if not settings.cache_enabled:
        return Caches(metadata=None, cover=None)

    ttl = settings.cache_ttl_days * _SECONDS_PER_DAY if settings.cache_ttl_days else None
    return Caches(
        metadata=MetadataCache(settings.cache_dir, ttl),
        cover=CoverCache(settings.cache_dir, ttl),
    )
