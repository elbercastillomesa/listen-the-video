"""Run the download, conversion and tagging steps end to end.

Everything happens in a throwaway directory under DATA_DIR so that a failure
never leaves half-built files behind. Call `cleanup` once the MP3 has been sent.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.core.converter import convert_audio
from app.core.formats import AudioFormat
from app.core.matching import identify
from app.core.metadata import TrackMetadata, fetch_metadata
from app.core.models import Candidate, Source, Track
from app.core.naming import render_filename
from app.core.progress import Progress, ProgressCallback, Stage, noop_progress
from app.core.resolver import split_artist_title
from app.core.tagger import tag_audio
from app.core.youtube import download_audio

logger = logging.getLogger(__name__)

_WORK_DIR_PREFIX = "track-"


@dataclass(frozen=True)
class BuiltTrack:
    """A finished audio file together with the metadata written onto it."""

    path: Path
    metadata: TrackMetadata


def build_mp3(
    track: Track,
    candidate: Candidate,
    settings: Settings,
    on_progress: ProgressCallback = noop_progress,
    audio_format: AudioFormat | None = None,
) -> BuiltTrack:
    """Download, convert and tag the chosen candidate.

    `audio_format` overrides the configured default (a per-user choice from
    `/format`); when omitted `settings.output_format` is used.

    `on_progress` is called before each stage; download percentages are reported
    through the same callback by `download_audio`.

    Raises:
        The underlying error from whichever step fails (yt-dlp, ffmpeg or
        mutagen), after removing the working directory.
    """
    output_format = audio_format or settings.output_format

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix=_WORK_DIR_PREFIX, dir=settings.data_dir))

    try:
        on_progress(Progress(Stage.DOWNLOADING))
        source = download_audio(candidate.url, work_dir, on_progress=on_progress)
        on_progress(Progress(Stage.CONVERTING))
        audio = convert_audio(source, output_format, dest_dir=work_dir)
        enriched = _enrich_track(track, candidate)
        identified = _identify_track(enriched)
        metadata = fetch_metadata(
            identified,
            enable_lyrics=settings.enable_lyrics,
            lyrics_timeout=settings.lrclib_timeout,
        )
        on_progress(Progress(Stage.TAGGING))
        tag_audio(audio, metadata)
        audio = _rename(audio, metadata, identified, settings.output_filename_template)
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise

    logger.info("Built %s", audio)
    return BuiltTrack(path=audio, metadata=metadata)


def _enrich_track(track: Track, candidate: Candidate) -> Track:
    """Fill in a missing artist from the candidate's YouTube title.

    Users often type just the song name ("505") which the resolver cannot split
    into artist/title. YouTube video titles almost always carry the canonical
    "Artist - Title" form, so the chosen candidate is used to recover the
    artist when the resolved track is missing one.
    """
    if track.artist:
        return track

    artist, title = split_artist_title(candidate.title)
    if artist:
        return Track(
            title=title or track.title,
            artist=artist,
            source=track.source,
            source_url=track.source_url,
        )
    return track


def _identify_track(track: Track) -> Track:
    """Fix an inverted "Title - Artist" split using the metadata sources.

    Only plain-text requests are re-identified: link inputs already carry an
    authoritative artist and title, so a rewrite could only make them worse.
    When the sources are not confident the original track is kept unchanged.
    """
    if track.source is not Source.TEXT or not track.artist or not track.title:
        return track
    return identify(track.artist, track.title) or track


def _rename(path: Path, metadata: TrackMetadata, track: Track, template: str) -> Path:
    """Rename the tagged file using the configured filename template."""
    stem = render_filename(template, metadata, track, fallback=path.stem)
    target = path.with_name(f"{stem}{path.suffix}")
    if target != path:
        path.replace(target)
    return target


def cleanup(built: BuiltTrack) -> None:
    """Remove the working directory that holds the built file."""
    shutil.rmtree(built.path.parent, ignore_errors=True)
