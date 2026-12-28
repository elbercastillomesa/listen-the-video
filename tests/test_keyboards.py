"""Tests for the inline keyboards."""

from __future__ import annotations

from app.bot import keyboards
from app.core import formats
from app.core.formats import AudioFormat
from app.core.models import Candidate


class TestBuildCandidatesKeyboard:
    def test_creates_one_button_per_candidate(self) -> None:
        candidates = [
            Candidate(title="First", url="u1"),
            Candidate(title="Second", url="u2"),
        ]

        keyboard = keyboards.build_candidates_keyboard(candidates)

        assert keyboard.inline_keyboard[0][0].callback_data == "pick:0"
        assert keyboard.inline_keyboard[1][0].callback_data == "pick:1"

    def test_adds_show_more_and_cancel_actions(self) -> None:
        keyboard = keyboards.build_candidates_keyboard(
            [Candidate(title="First", url="u1")]
        )

        actions = keyboard.inline_keyboard[-1]
        assert [button.text for button in actions] == ["Show more", "Cancel"]
        assert [button.callback_data for button in actions] == ["more", "cancel"]

    def test_label_includes_duration(self) -> None:
        candidates = [Candidate(title="Song", url="u1", duration=215)]

        keyboard = keyboards.build_candidates_keyboard(candidates)

        assert keyboard.inline_keyboard[0][0].text == "Song (3:35)"

    def test_formats_long_durations_with_hours(self) -> None:
        candidates = [Candidate(title="Mix", url="u1", duration=3725)]

        keyboard = keyboards.build_candidates_keyboard(candidates)

        assert keyboard.inline_keyboard[0][0].text == "Mix (1:02:05)"

    def test_omits_duration_when_missing(self) -> None:
        candidates = [Candidate(title="Song", url="u1")]

        keyboard = keyboards.build_candidates_keyboard(candidates)

        assert keyboard.inline_keyboard[0][0].text == "Song"

    def test_truncates_long_titles(self) -> None:
        candidates = [Candidate(title="x" * 200, url="u1")]

        keyboard = keyboards.build_candidates_keyboard(candidates)

        label = keyboard.inline_keyboard[0][0].text
        assert len(label) == keyboards._MAX_LABEL_LENGTH
        assert label.endswith("…")

    def test_handles_no_candidates(self) -> None:
        keyboard = keyboards.build_candidates_keyboard([])

        # Just the "Show more"/"Cancel" action row.
        assert len(keyboard.inline_keyboard) == 1
        assert keyboard.inline_keyboard[0][0].callback_data == "more"


class TestParsePickCallback:
    def test_parses_index(self) -> None:
        assert keyboards.parse_pick_callback("pick:2") == 2

    def test_rejects_other_prefix(self) -> None:
        assert keyboards.parse_pick_callback("other:2") is None

    def test_rejects_non_numeric_index(self) -> None:
        assert keyboards.parse_pick_callback("pick:abc") is None

    def test_rejects_empty_data(self) -> None:
        assert keyboards.parse_pick_callback("") is None


class TestParseCallback:
    def test_dispatches_a_pick(self) -> None:
        assert keyboards.parse_callback("pick:3") == ("pick", 3)

    def test_dispatches_more(self) -> None:
        assert keyboards.parse_callback("more") == ("more", None)

    def test_dispatches_cancel(self) -> None:
        assert keyboards.parse_callback("cancel") == ("cancel", None)

    def test_returns_empty_for_unknown_data(self) -> None:
        assert keyboards.parse_callback("nonsense") == ("", None)

    def test_returns_empty_for_pick_without_index(self) -> None:
        assert keyboards.parse_callback("pick:abc") == ("", None)


class TestBuildFormatKeyboard:
    def test_creates_one_button_per_format(self) -> None:
        keyboard = keyboards.build_format_keyboard(AudioFormat.MP3_320)

        assert len(keyboard.inline_keyboard) == len(formats.all_formats())
        assert keyboard.inline_keyboard[0][0].callback_data == "format:mp3_320"
        assert keyboard.inline_keyboard[2][0].callback_data == "format:flac"

    def test_marks_the_current_format(self) -> None:
        keyboard = keyboards.build_format_keyboard(AudioFormat.FLAC)

        index = formats.all_formats().index(AudioFormat.FLAC)
        button = keyboard.inline_keyboard[index][0]
        assert button.text == f"✓ {formats.spec(AudioFormat.FLAC).label}"

    def test_leaves_other_formats_unmarked(self) -> None:
        keyboard = keyboards.build_format_keyboard(AudioFormat.FLAC)

        assert not keyboard.inline_keyboard[0][0].text.startswith("✓")


class TestParseFormatCallback:
    def test_parses_the_format(self) -> None:
        assert keyboards.parse_format_callback("format:flac") is AudioFormat.FLAC

    def test_rejects_other_prefix(self) -> None:
        assert keyboards.parse_format_callback("pick:0") is None

    def test_rejects_an_unknown_format(self) -> None:
        assert keyboards.parse_format_callback("format:ogg") is None
