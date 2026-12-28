"""Tests for the output-format catalogue."""

from __future__ import annotations

import pytest

from app.core import formats
from app.core.formats import AudioFormat


class TestSpec:
    def test_returns_the_ffmpeg_args(self) -> None:
        assert formats.spec(AudioFormat.MP3_128).ffmpeg_args == (
            "-acodec",
            "libmp3lame",
            "-b:a",
            "128k",
        )

    def test_uses_the_flac_codec(self) -> None:
        assert formats.spec(AudioFormat.FLAC).ffmpeg_args == ("-acodec", "flac")

    def test_maps_to_the_extension(self) -> None:
        assert formats.spec(AudioFormat.MP3_320).extension == "mp3"
        assert formats.spec(AudioFormat.FLAC).extension == "flac"
        assert formats.spec(AudioFormat.M4A).extension == "m4a"

    def test_every_format_has_a_label(self) -> None:
        for fmt in formats.all_formats():
            assert formats.spec(fmt).label


class TestAllFormats:
    def test_lists_every_format_in_display_order(self) -> None:
        assert formats.all_formats() == (
            AudioFormat.MP3_320,
            AudioFormat.MP3_128,
            AudioFormat.FLAC,
            AudioFormat.M4A,
        )

    def test_the_default_is_supported(self) -> None:
        assert formats.DEFAULT_FORMAT in formats.all_formats()


class TestParse:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("flac", AudioFormat.FLAC),
            ("FLAC", AudioFormat.FLAC),
            ("  m4a ", AudioFormat.M4A),
            ("mp3", AudioFormat.MP3_320),
            ("mp3_320", AudioFormat.MP3_320),
            ("320k", AudioFormat.MP3_320),
            ("128", AudioFormat.MP3_128),
            ("mp3_128", AudioFormat.MP3_128),
        ],
    )
    def test_accepts_known_tokens(
        self, value: str, expected: AudioFormat
    ) -> None:
        assert formats.parse(value) is expected

    def test_returns_none_for_an_unknown_token(self) -> None:
        assert formats.parse("ogg") is None

    def test_returns_none_for_none(self) -> None:
        assert formats.parse(None) is None
