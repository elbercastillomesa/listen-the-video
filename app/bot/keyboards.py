"""Inline keyboards used to present search results and settings."""

from __future__ import annotations

from collections.abc import Sequence

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from app.core import formats
from app.core.formats import AudioFormat
from app.core.models import Candidate

CALLBACK_PICK_PREFIX = "pick:"
CALLBACK_MORE = "more"
CALLBACK_CANCEL = "cancel"
CALLBACK_FORMAT_PREFIX = "format:"

# Telegram truncates very long button labels, so shorten them ourselves.
_MAX_LABEL_LENGTH = 60


def build_candidates_keyboard(candidates: Sequence[Candidate]) -> InlineKeyboardMarkup:
    """Build one button per candidate plus a "Show more"/"Cancel" action row."""
    rows = [
        [
            InlineKeyboardButton(
                _label(candidate), callback_data=f"{CALLBACK_PICK_PREFIX}{index}"
            )
        ]
        for index, candidate in enumerate(candidates)
    ]
    rows.append(
        [
            InlineKeyboardButton("Show more", callback_data=CALLBACK_MORE),
            InlineKeyboardButton("Cancel", callback_data=CALLBACK_CANCEL),
        ]
    )
    return InlineKeyboardMarkup(rows)


def build_format_keyboard(current: AudioFormat) -> InlineKeyboardMarkup:
    """Build one button per output format, marking the current choice."""
    rows = [
        [
            InlineKeyboardButton(
                _format_label(fmt, current),
                callback_data=f"{CALLBACK_FORMAT_PREFIX}{fmt.value}",
            )
        ]
        for fmt in formats.all_formats()
    ]
    return InlineKeyboardMarkup(rows)


def parse_format_callback(data: str) -> AudioFormat | None:
    """Return the format carried by a ``format:<value>`` callback, or None."""
    if not data.startswith(CALLBACK_FORMAT_PREFIX):
        return None
    return formats.parse(data[len(CALLBACK_FORMAT_PREFIX) :])


def _format_label(fmt: AudioFormat, current: AudioFormat) -> str:
    label = formats.spec(fmt).label
    return f"✓ {label}" if fmt is current else label


def parse_pick_callback(data: str) -> int | None:
    """Return the candidate index carried by a callback, or None if malformed."""
    if not data.startswith(CALLBACK_PICK_PREFIX):
        return None

    try:
        return int(data[len(CALLBACK_PICK_PREFIX) :])
    except ValueError:
        return None


def parse_callback(data: str) -> tuple[str, int | None]:
    """Split callback data into an action name and an optional candidate index.

    Returns ``("pick", index)`` for a ``pick:<n>`` callback, ``("more", None)``
    for the "Show more" button, ``("cancel", None)`` for "Cancel", and
    ``("", None)`` for anything unrecognised.
    """
    if data == CALLBACK_MORE:
        return "more", None
    if data == CALLBACK_CANCEL:
        return "cancel", None

    index = parse_pick_callback(data)
    if index is not None:
        return "pick", index
    return "", None


def _label(candidate: Candidate) -> str:
    label = candidate.title
    if candidate.duration:
        label = f"{label} ({_format_duration(candidate.duration)})"
    return _truncate(label, _MAX_LABEL_LENGTH)


def _format_duration(seconds: int) -> str:
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
