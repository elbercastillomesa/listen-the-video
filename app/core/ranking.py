"""Rank YouTube search candidates so the most likely match comes first.

YouTube's ordering favours relevance, which often puts a re-upload, a cover or a
lyric video above the artist's own upload. This nudges the list towards official
uploads and popular videos. Ranking is best-effort: it never drops a candidate,
and because Python's sort is stable, equal scores keep YouTube's original order.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.core.models import Candidate

# A "<Artist> - Topic" channel is YouTube's auto-generated home for an artist's
# officially distributed releases.
_TOPIC_SUFFIX = "- topic"
_OFFICIAL_PHRASES = ("official audio", "official music video", "official video")

_TOPIC_BONUS = 3.0
_OFFICIAL_BONUS = 2.0
# View counts span orders of magnitude, so score them logarithmically.
_VIEW_WEIGHT = 1.0


def rank(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Return the candidates ordered by likely relevance, most likely first."""
    return sorted(candidates, key=_score, reverse=True)


def _score(candidate: Candidate) -> float:
    score = 0.0
    if _is_topic_channel(candidate.channel):
        score += _TOPIC_BONUS
    if _mentions_official(candidate.title):
        score += _OFFICIAL_BONUS
    if candidate.view_count:
        score += _VIEW_WEIGHT * math.log10(candidate.view_count + 1)
    return score


def _is_topic_channel(channel: str | None) -> bool:
    return bool(channel) and channel.strip().lower().endswith(_TOPIC_SUFFIX)


def _mentions_official(title: str) -> bool:
    lowered = title.lower()
    return any(phrase in lowered for phrase in _OFFICIAL_PHRASES)
