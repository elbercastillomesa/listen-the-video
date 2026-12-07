"""Tests for the on-disk metadata and cover caches."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from app.config import Settings
from app.core.cache import CoverCache, MetadataCache, build_caches

_DAY = 86_400


class TestMetadataCache:
    def test_round_trips_a_value(self, tmp_path: Path) -> None:
        cache = MetadataCache(tmp_path, ttl_seconds=None)

        cache.put("Daft Punk", "Instant Crush", {"album": "Random Access Memories"})

        assert cache.get("Daft Punk", "Instant Crush") == {
            "album": "Random Access Memories"
        }

    def test_missing_entry_is_a_miss(self, tmp_path: Path) -> None:
        cache = MetadataCache(tmp_path, ttl_seconds=None)

        assert cache.get("Nobody", "Nothing") is None

    def test_key_ignores_case_accents_and_punctuation(self, tmp_path: Path) -> None:
        cache = MetadataCache(tmp_path, ttl_seconds=None)
        cache.put("Beyoncé", "Crazy in Love", {"title": "Crazy in Love"})

        assert cache.get("beyonce", "crazy  in love!") == {"title": "Crazy in Love"}

    def test_expires_after_the_ttl(self, tmp_path: Path) -> None:
        clock = [1_000.0]
        cache = MetadataCache(tmp_path, ttl_seconds=10, now=lambda: clock[0])
        cache.put("A", "T", {"title": "T"})

        clock[0] = 1_009.0
        assert cache.get("A", "T") == {"title": "T"}

        clock[0] = 1_011.0
        assert cache.get("A", "T") is None

    def test_zero_ttl_never_expires(self, tmp_path: Path) -> None:
        clock = [1_000.0]
        cache = MetadataCache(tmp_path, ttl_seconds=0, now=lambda: clock[0])
        cache.put("A", "T", {"title": "T"})

        clock[0] = 10_000_000.0
        assert cache.get("A", "T") == {"title": "T"}

    def test_corrupt_entry_is_a_miss(self, tmp_path: Path) -> None:
        cache = MetadataCache(tmp_path, ttl_seconds=None)
        cache.put("A", "T", {"title": "T"})

        cache._path("A", "T").write_text("{not json")

        assert cache.get("A", "T") is None

    def test_write_leaves_no_temporary_files(self, tmp_path: Path) -> None:
        cache = MetadataCache(tmp_path, ttl_seconds=None)

        cache.put("A", "T", {"title": "T"})

        assert sorted(path.suffix for path in tmp_path.iterdir()) == [".json"]


class TestCoverCache:
    def test_round_trips_bytes_and_mime(self, tmp_path: Path) -> None:
        cache = CoverCache(tmp_path, ttl_seconds=None)

        cache.put("https://cover/1", "image/png", b"DATA")

        assert cache.get("https://cover/1") == ("image/png", b"DATA")

    def test_missing_entry_is_a_miss(self, tmp_path: Path) -> None:
        cache = CoverCache(tmp_path, ttl_seconds=None)

        assert cache.get("https://cover/1") is None

    def test_missing_bytes_is_a_miss(self, tmp_path: Path) -> None:
        cache = CoverCache(tmp_path, ttl_seconds=None)
        cache.put("https://cover/1", "image/png", b"DATA")
        data_path, _ = cache._paths("https://cover/1")

        data_path.unlink()

        assert cache.get("https://cover/1") is None

    def test_expires_after_the_ttl(self, tmp_path: Path) -> None:
        clock = [1_000.0]
        cache = CoverCache(tmp_path, ttl_seconds=10, now=lambda: clock[0])
        cache.put("https://cover/1", "image/png", b"DATA")

        clock[0] = 1_011.0
        assert cache.get("https://cover/1") is None


class TestBuildCaches:
    def test_disabled_returns_no_caches(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        caches = build_caches(make_settings(cache_enabled=False))

        assert caches.metadata is None
        assert caches.cover is None

    def test_enabled_points_at_the_configured_directory(
        self, make_settings: Callable[..., Settings], tmp_path: Path
    ) -> None:
        cache_dir = tmp_path / "cache"

        caches = build_caches(
            make_settings(cache_enabled=True, cache_dir=cache_dir, cache_ttl_days=7)
        )

        assert isinstance(caches.metadata, MetadataCache)
        assert isinstance(caches.cover, CoverCache)
        assert caches.metadata._dir == cache_dir
        assert caches.metadata._ttl == 7 * _DAY

    def test_zero_ttl_days_disables_expiry(
        self, make_settings: Callable[..., Settings], tmp_path: Path
    ) -> None:
        caches = build_caches(
            make_settings(cache_enabled=True, cache_dir=tmp_path / "cache",
                          cache_ttl_days=0)
        )

        assert caches.metadata is not None
        assert caches.metadata._ttl is None
