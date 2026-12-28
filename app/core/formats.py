"""Output audio formats the bot can produce.

One place that maps a user-visible choice (the ``/format`` command) to the
ffmpeg arguments used for conversion and to the metadata container used when
tagging, so neither the converter nor the pipeline has to hard-code "MP3".
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AudioFormat(StrEnum):
    """The output formats a user can pick."""

    MP3_320 = "mp3_320"
    MP3_128 = "mp3_128"
    FLAC = "flac"
    M4A = "m4a"


@dataclass(frozen=True)
class FormatSpec:
    """How one format is produced and what file it lands in."""

    label: str
    extension: str
    ffmpeg_args: tuple[str, ...]


# Insertion order is the order the buttons are shown in.
_SPECS: dict[AudioFormat, FormatSpec] = {
    AudioFormat.MP3_320: FormatSpec(
        label="MP3 320 kbps",
        extension="mp3",
        ffmpeg_args=("-acodec", "libmp3lame", "-b:a", "320k"),
    ),
    AudioFormat.MP3_128: FormatSpec(
        label="MP3 128 kbps",
        extension="mp3",
        ffmpeg_args=("-acodec", "libmp3lame", "-b:a", "128k"),
    ),
    AudioFormat.FLAC: FormatSpec(
        label="FLAC (lossless)",
        extension="flac",
        ffmpeg_args=("-acodec", "flac"),
    ),
    AudioFormat.M4A: FormatSpec(
        label="M4A (AAC 256 kbps)",
        extension="m4a",
        ffmpeg_args=("-acodec", "aac", "-b:a", "256k"),
    ),
}

DEFAULT_FORMAT = AudioFormat.MP3_320

# Forgiving aliases so a hand-written value ("mp3", "flac", a legacy "320")
# still resolves instead of failing config loading.
_ALIASES: dict[str, AudioFormat] = {
    "mp3": AudioFormat.MP3_320,
    "mp3_320": AudioFormat.MP3_320,
    "mp3-320": AudioFormat.MP3_320,
    "320": AudioFormat.MP3_320,
    "320k": AudioFormat.MP3_320,
    "mp3_128": AudioFormat.MP3_128,
    "mp3-128": AudioFormat.MP3_128,
    "128": AudioFormat.MP3_128,
    "128k": AudioFormat.MP3_128,
    "flac": AudioFormat.FLAC,
    "m4a": AudioFormat.M4A,
}


def spec(audio_format: AudioFormat) -> FormatSpec:
    """Return the spec (label, extension, ffmpeg args) for a format."""
    return _SPECS[audio_format]


def all_formats() -> tuple[AudioFormat, ...]:
    """Return every supported format, in display order."""
    return tuple(_SPECS)


def parse(value: str | None) -> AudioFormat | None:
    """Parse a format token, or None when it is not recognised."""
    if value is None:
        return None
    return _ALIASES.get(value.strip().lower())
