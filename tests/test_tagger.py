"""Tests for the tagger."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from mutagen.flac import FLAC
from mutagen.id3 import APIC, ID3
from mutagen.mp4 import MP4, MP4Cover

from app.core import tagger
from app.core.metadata import TrackMetadata

_FIXTURES = Path(__file__).parent / "fixtures"


class TestTagMp3:
    def test_writes_basic_tags(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)
        extra = TrackMetadata(
            title="Song", artist="Band", album="Album", date="1987", genre="Pop"
        )

        tagger.tag_mp3(path, extra)

        tags = ID3(path)
        assert str(tags["TIT2"]) == "Song"
        assert str(tags["TPE1"]) == "Band"
        assert str(tags["TALB"]) == "Album"
        assert str(tags["TDRC"]) == "1987"
        assert str(tags["TCON"]) == "Pop"

    def test_writes_numbering_and_album_artist(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)
        extra = TrackMetadata(
            title="Song",
            album_artist="Band",
            track_number=3,
            total_tracks=12,
            disc_number=1,
        )

        tagger.tag_mp3(path, extra)

        tags = ID3(path)
        assert str(tags["TRCK"]) == "3/12"
        assert str(tags["TPOS"]) == "1"
        assert str(tags["TPE2"]) == "Band"

    def test_writes_isrc_and_composer(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)
        extra = TrackMetadata(
            title="Song", composer="Thomas Bangalter", isrc="USUM71301837"
        )

        tagger.tag_mp3(path, extra)

        tags = ID3(path)
        assert str(tags["TCOM"]) == "Thomas Bangalter"
        assert str(tags["TSRC"]) == "USUM71301837"

    def test_normalizes_the_genre(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)

        tagger.tag_mp3(path, TrackMetadata(title="Song", genre="  electronic "))

        tags = ID3(path)
        assert str(tags["TCON"]) == "Electronic"

    def test_writes_lyrics(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)

        tagger.tag_mp3(path, TrackMetadata(title="Song", lyrics="Line one\nLine two"))

        frames = ID3(path).getall("USLT")
        assert len(frames) == 1
        assert frames[0].text == "Line one\nLine two"

    def test_writes_bare_track_number_without_a_total(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)

        tagger.tag_mp3(path, TrackMetadata(title="Song", track_number=3))

        tags = ID3(path)
        assert str(tags["TRCK"]) == "3"
        assert "TPOS" not in tags

    def test_skips_missing_fields(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)

        tagger.tag_mp3(path, TrackMetadata(title="Song"))

        tags = ID3(path)
        assert str(tags["TIT2"]) == "Song"
        assert "TPE1" not in tags
        assert "TRCK" not in tags
        assert "TPOS" not in tags
        assert "TPE2" not in tags
        assert "TCOM" not in tags
        assert "TSRC" not in tags
        assert "USLT" not in tags

    def test_embeds_cover_art(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_mp3(tmp_path)
        _patch_cover(monkeypatch, b"PNGDATA", "image/png")

        tagger.tag_mp3(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        images = ID3(path).getall("APIC")
        assert len(images) == 1
        assert images[0].mime == "image/png"
        assert images[0].data == b"PNGDATA"
        assert images[0].type == 3

    def test_ignores_cover_download_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_mp3(tmp_path)
        _patch_cover_error(monkeypatch)

        tagger.tag_mp3(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        tags = ID3(path)
        assert str(tags["TIT2"]) == "Song"
        assert tags.getall("APIC") == []

    def test_replaces_existing_cover(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_mp3(tmp_path)
        tags = ID3()
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="old", data=b"OLD"))
        tags.save(path, v2_version=3)
        _patch_cover(monkeypatch, b"NEW", "image/jpeg")

        tagger.tag_mp3(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        images = ID3(path).getall("APIC")
        assert len(images) == 1
        assert images[0].data == b"NEW"


class TestTagFlac:
    def test_writes_basic_tags(self, tmp_path: Path) -> None:
        path = _make_flac(tmp_path)
        extra = TrackMetadata(
            title="Song", artist="Band", album="Album", date="1987", genre="Pop"
        )

        tagger.tag_audio(path, extra)

        audio = FLAC(path)
        assert audio["title"] == ["Song"]
        assert audio["artist"] == ["Band"]
        assert audio["album"] == ["Album"]
        assert audio["date"] == ["1987"]
        assert audio["genre"] == ["Pop"]

    def test_writes_numbering_and_album_artist(self, tmp_path: Path) -> None:
        path = _make_flac(tmp_path)
        extra = TrackMetadata(
            title="Song",
            album_artist="Band",
            track_number=3,
            total_tracks=12,
            disc_number=1,
        )

        tagger.tag_audio(path, extra)

        audio = FLAC(path)
        assert audio["tracknumber"] == ["3/12"]
        assert audio["discnumber"] == ["1"]
        assert audio["albumartist"] == ["Band"]

    def test_writes_isrc_composer_and_lyrics(self, tmp_path: Path) -> None:
        path = _make_flac(tmp_path)
        extra = TrackMetadata(
            title="Song",
            composer="Thomas Bangalter",
            isrc="USUM71301837",
            lyrics="Line one\nLine two",
        )

        tagger.tag_audio(path, extra)

        audio = FLAC(path)
        assert audio["composer"] == ["Thomas Bangalter"]
        assert audio["isrc"] == ["USUM71301837"]
        assert audio["lyrics"] == ["Line one\nLine two"]

    def test_embeds_cover_art(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_flac(tmp_path)
        _patch_cover(monkeypatch, b"PNGDATA", "image/png")

        tagger.tag_audio(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        pictures = FLAC(path).pictures
        assert len(pictures) == 1
        assert pictures[0].mime == "image/png"
        assert pictures[0].data == b"PNGDATA"
        assert pictures[0].type == 3

    def test_ignores_cover_download_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_flac(tmp_path)
        _patch_cover_error(monkeypatch)

        tagger.tag_audio(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        audio = FLAC(path)
        assert audio["title"] == ["Song"]
        assert audio.pictures == []


class TestTagMp4:
    def test_writes_basic_tags(self, tmp_path: Path) -> None:
        path = _make_m4a(tmp_path)
        extra = TrackMetadata(
            title="Song", artist="Band", album="Album", date="1987", genre="Pop"
        )

        tagger.tag_audio(path, extra)

        tags = MP4(path).tags
        assert tags["\xa9nam"] == ["Song"]
        assert tags["\xa9ART"] == ["Band"]
        assert tags["\xa9alb"] == ["Album"]
        assert tags["\xa9day"] == ["1987"]
        assert tags["\xa9gen"] == ["Pop"]

    def test_writes_numbering_and_album_artist(self, tmp_path: Path) -> None:
        path = _make_m4a(tmp_path)
        extra = TrackMetadata(
            title="Song",
            album_artist="Band",
            track_number=3,
            total_tracks=12,
            disc_number=1,
        )

        tagger.tag_audio(path, extra)

        tags = MP4(path).tags
        assert tags["trkn"] == [(3, 12)]
        assert tags["disk"] == [(1, 0)]
        assert tags["aART"] == ["Band"]

    def test_writes_a_bare_track_number(self, tmp_path: Path) -> None:
        path = _make_m4a(tmp_path)

        tagger.tag_audio(path, TrackMetadata(title="Song", track_number=3))

        tags = MP4(path).tags
        assert tags["trkn"] == [(3, 0)]
        assert "disk" not in tags

    def test_writes_isrc_composer_and_lyrics(self, tmp_path: Path) -> None:
        path = _make_m4a(tmp_path)
        extra = TrackMetadata(
            title="Song",
            composer="Thomas Bangalter",
            isrc="USUM71301837",
            lyrics="Line one\nLine two",
        )

        tagger.tag_audio(path, extra)

        tags = MP4(path).tags
        assert tags["\xa9wrt"] == ["Thomas Bangalter"]
        assert bytes(tags["----:com.apple.iTunes:ISRC"][0]) == b"USUM71301837"
        assert tags["\xa9lyr"] == ["Line one\nLine two"]

    def test_embeds_cover_art(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_m4a(tmp_path)
        _patch_cover(monkeypatch, b"JPEGDATA", "image/jpeg")

        tagger.tag_audio(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        covers = MP4(path).tags["covr"]
        assert len(covers) == 1
        assert bytes(covers[0]) == b"JPEGDATA"
        assert covers[0].imageformat == MP4Cover.FORMAT_JPEG

    def test_marks_png_covers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_m4a(tmp_path)
        _patch_cover(monkeypatch, b"PNGDATA", "image/png")

        tagger.tag_audio(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        covers = MP4(path).tags["covr"]
        assert covers[0].imageformat == MP4Cover.FORMAT_PNG

    def test_ignores_cover_download_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _make_m4a(tmp_path)
        _patch_cover_error(monkeypatch)

        tagger.tag_audio(path, TrackMetadata(title="Song", cover_url="https://cover/1"))

        tags = MP4(path).tags
        assert tags["\xa9nam"] == ["Song"]
        assert "covr" not in tags


class TestTagAudioDispatch:
    def test_routes_mp3_to_id3(self, tmp_path: Path) -> None:
        path = _make_mp3(tmp_path)

        tagger.tag_audio(path, TrackMetadata(title="Song", artist="Band"))

        tags = ID3(path)
        assert str(tags["TIT2"]) == "Song"

    def test_routes_flac_to_vorbis(self, tmp_path: Path) -> None:
        path = _make_flac(tmp_path)

        tagger.tag_audio(path, TrackMetadata(title="Song", artist="Band"))

        assert FLAC(path)["title"] == ["Song"]

    def test_routes_m4a_to_mp4(self, tmp_path: Path) -> None:
        path = _make_m4a(tmp_path)

        tagger.tag_audio(path, TrackMetadata(title="Song", artist="Band"))

        assert MP4(path).tags["\xa9nam"] == ["Song"]


def _make_flac(tmp_path: Path) -> Path:
    path = tmp_path / "song.flac"
    shutil.copyfile(_FIXTURES / "silence.flac", path)
    return path


def _make_m4a(tmp_path: Path) -> Path:
    path = tmp_path / "song.m4a"
    shutil.copyfile(_FIXTURES / "silence.m4a", path)
    return path


def _make_mp3(tmp_path: Path) -> Path:
    path = tmp_path / "song.mp3"
    path.write_bytes(b"\xff\xfb\x90\x00" + b"\x00" * 512)
    return path


class _FakeResponse:
    def __init__(self, content: bytes, content_type: str) -> None:
        self.content = content
        self.headers = {"Content-Type": content_type}

    def raise_for_status(self) -> None:
        return None


def _patch_cover(
    monkeypatch: pytest.MonkeyPatch, content: bytes, content_type: str = "image/jpeg"
) -> None:
    monkeypatch.setattr(
        tagger.requests, "get", lambda *a, **k: _FakeResponse(content, content_type)
    )


def _patch_cover_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*args: object, **kwargs: object) -> None:
        raise tagger.requests.RequestException("nope")

    monkeypatch.setattr(tagger.requests, "get", _raise)
