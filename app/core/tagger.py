"""Write metadata and cover art into the built file using mutagen.

The writer is picked from the file's container: ID3v2.3 for MP3, Vorbis comments
for FLAC and MP4 atoms for M4A. `tag_audio` is the entry point the pipeline uses.
"""

from __future__ import annotations

import logging
from pathlib import Path

import requests
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC,
    ID3,
    ID3NoHeaderError,
    TALB,
    TCOM,
    TCON,
    TDRC,
    TIT2,
    TPE1,
    TPE2,
    TPOS,
    TRCK,
    TSRC,
    USLT,
)
from mutagen.id3 import Frame
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

from app.core.metadata import TrackMetadata

logger = logging.getLogger(__name__)

_COVER_TYPE = 3  # ID3 attached picture type: front cover.
_DEFAULT_COVER_MIME = "image/jpeg"
_LYRICS_LANG = "eng"

# MP4 container suffixes that use the MP4 atom writer.
_MP4_SUFFIXES = {".m4a", ".mp4", ".m4b"}
# MP4 has no native ISRC atom; iTunes uses this freeform key.
_ISRC_ATOM = "----:com.apple.iTunes:ISRC"


def tag_audio(path: Path, metadata: TrackMetadata) -> None:
    """Write tags (and cover art, when available) into `path`.

    The writer is chosen from `path`'s extension: FLAC, MP4/M4A, or ID3 (default,
    for MP3).
    """
    suffix = path.suffix.lower()
    if suffix == ".flac":
        _tag_flac(path, metadata)
    elif suffix in _MP4_SUFFIXES:
        _tag_mp4(path, metadata)
    else:
        tag_mp3(path, metadata)


def tag_mp3(path: Path, metadata: TrackMetadata) -> None:
    """Write ID3 tags (and cover art, when available) into the MP3 at `path`."""
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()

    _set_text(tags, TIT2, metadata.title)
    _set_text(tags, TPE1, metadata.artist)
    _set_text(tags, TPE2, metadata.album_artist)
    _set_text(tags, TALB, metadata.album)
    _set_text(tags, TCOM, metadata.composer)
    _set_number(tags, TRCK, metadata.track_number, metadata.total_tracks)
    _set_number(tags, TPOS, metadata.disc_number)
    _set_text(tags, TSRC, metadata.isrc)
    _set_text(tags, TDRC, metadata.date)
    _set_text(tags, TCON, _normalize_genre(metadata.genre))

    if metadata.lyrics:
        tags.setall(
            "USLT",
            [USLT(encoding=3, lang=_LYRICS_LANG, desc="", text=metadata.lyrics)],
        )

    if metadata.cover_url:
        cover = _download_cover(metadata.cover_url)
        if cover is not None:
            mime, data = cover
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime=mime, type=_COVER_TYPE, desc="Cover", data=data))

    tags.save(path, v2_version=3)
    logger.info("Tagged %s", path)


def _tag_flac(path: Path, metadata: TrackMetadata) -> None:
    """Write Vorbis comments (and a cover picture) into the FLAC at `path`."""
    audio = FLAC(path)

    _set_comment(audio, "title", metadata.title)
    _set_comment(audio, "artist", metadata.artist)
    _set_comment(audio, "albumartist", metadata.album_artist)
    _set_comment(audio, "album", metadata.album)
    _set_comment(audio, "composer", metadata.composer)
    _set_comment(
        audio, "tracknumber", _number_text(metadata.track_number, metadata.total_tracks)
    )
    _set_comment(audio, "discnumber", _number_text(metadata.disc_number))
    _set_comment(audio, "isrc", metadata.isrc)
    _set_comment(audio, "date", metadata.date)
    _set_comment(audio, "genre", _normalize_genre(metadata.genre))
    _set_comment(audio, "lyrics", metadata.lyrics)

    if metadata.cover_url:
        cover = _download_cover(metadata.cover_url)
        if cover is not None:
            mime, data = cover
            picture = Picture()
            picture.type = _COVER_TYPE
            picture.mime = mime
            picture.desc = "Cover"
            picture.data = data
            audio.clear_pictures()
            audio.add_picture(picture)

    audio.save()
    logger.info("Tagged %s", path)


def _tag_mp4(path: Path, metadata: TrackMetadata) -> None:
    """Write MP4 atoms (and cover art) into the M4A at `path`."""
    audio = MP4(path)

    _set_atom(audio, "\xa9nam", metadata.title)
    _set_atom(audio, "\xa9ART", metadata.artist)
    _set_atom(audio, "aART", metadata.album_artist)
    _set_atom(audio, "\xa9alb", metadata.album)
    _set_atom(audio, "\xa9wrt", metadata.composer)
    if metadata.track_number is not None:
        audio["trkn"] = [(metadata.track_number, metadata.total_tracks or 0)]
    if metadata.disc_number is not None:
        audio["disk"] = [(metadata.disc_number, 0)]
    if metadata.isrc:
        audio[_ISRC_ATOM] = MP4FreeForm(metadata.isrc.encode("utf-8"))
    _set_atom(audio, "\xa9day", metadata.date)
    _set_atom(audio, "\xa9gen", _normalize_genre(metadata.genre))
    _set_atom(audio, "\xa9lyr", metadata.lyrics)

    if metadata.cover_url:
        cover = _download_cover(metadata.cover_url)
        if cover is not None:
            mime, data = cover
            audio["covr"] = [MP4Cover(data, imageformat=_mp4_image_format(mime))]

    audio.save()
    logger.info("Tagged %s", path)


def _set_text(tags: ID3, frame_type: type[Frame], value: str | None) -> None:
    if value:
        tags.setall(frame_type.__name__, [frame_type(encoding=3, text=value)])


def _set_number(
    tags: ID3, frame_type: type[Frame], number: int | None, total: int | None = None
) -> None:
    """Write a positioned frame ("TRCK"/"TPOS") as "n" or "n/total"."""
    value = _number_text(number, total)
    if value is not None:
        tags.setall(frame_type.__name__, [frame_type(encoding=3, text=value)])


def _set_comment(audio: FLAC, key: str, value: str | None) -> None:
    if value:
        audio[key] = value


def _set_atom(audio: MP4, key: str, value: str | None) -> None:
    if value:
        audio[key] = value


def _number_text(number: int | None, total: int | None = None) -> str | None:
    """Render a track/disc position as "n" or "n/total", or None when absent."""
    if number is None:
        return None
    return f"{number}/{total}" if total else str(number)


def _normalize_genre(value: str | None) -> str | None:
    """Trim and title-case a genre so it renders consistently across players."""
    if not value:
        return None
    cleaned = value.strip()
    return cleaned.title() if cleaned else None


def _mp4_image_format(mime: str) -> int:
    """Map a cover MIME type to the MP4 cover atom's image format constant."""
    return MP4Cover.FORMAT_PNG if "png" in mime.lower() else MP4Cover.FORMAT_JPEG


def _download_cover(url: str) -> tuple[str, bytes] | None:
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Could not download cover art from %s: %s", url, exc)
        return None

    if not response.content:
        return None

    mime = response.headers.get("Content-Type", _DEFAULT_COVER_MIME)
    return mime.split(";")[0].strip() or _DEFAULT_COVER_MIME, response.content
