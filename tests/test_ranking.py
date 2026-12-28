"""Tests for candidate ranking."""

from __future__ import annotations

from app.core.models import Candidate
from app.core.ranking import rank


def _candidate(
    title: str,
    *,
    channel: str | None = None,
    views: int | None = None,
) -> Candidate:
    return Candidate(title=title, url=f"u-{title}", channel=channel, view_count=views)


class TestRank:
    def test_prefers_a_topic_channel_when_views_are_equal(self) -> None:
        plain = _candidate("Song", channel="Some Uploader", views=1000)
        topic = _candidate("Song", channel="Artist - Topic", views=1000)

        assert rank([plain, topic]) == [topic, plain]

    def test_matches_the_topic_suffix_case_insensitively(self) -> None:
        plain = _candidate("Song", channel="Some Uploader", views=1000)
        topic = _candidate("Song", channel="Artist - TOPIC", views=1000)

        assert rank([plain, topic]) == [topic, plain]

    def test_prefers_an_official_title_when_views_are_equal(self) -> None:
        cover = _candidate("Song (cover)", views=1000)
        official = _candidate("Song (Official Audio)", views=1000)

        assert rank([cover, official]) == [official, cover]

    def test_prefers_more_views_when_metadata_is_equal(self) -> None:
        low = _candidate("Song", channel="Uploader", views=1_000)
        high = _candidate("Song", channel="Uploader", views=1_000_000)

        assert rank([low, high]) == [high, low]

    def test_bonuses_accumulate(self) -> None:
        base = _candidate("Song", channel="Uploader")
        best = _candidate("Song (Official Audio)", channel="Artist - Topic")

        assert rank([base, best]) == [best, base]

    def test_keeps_the_original_order_for_equal_scores(self) -> None:
        first = _candidate("One")
        second = _candidate("Two")
        third = _candidate("Three")

        assert rank([first, second, third]) == [first, second, third]

    def test_never_drops_candidates(self) -> None:
        candidates = [_candidate(f"Song {index}") for index in range(4)]

        assert len(rank(candidates)) == 4

    def test_handles_missing_channel_and_views(self) -> None:
        first = _candidate("One")
        second = _candidate("Two")

        assert rank([first, second]) == [first, second]

    def test_returns_a_new_list(self) -> None:
        candidates = [_candidate("Song")]

        result = rank(candidates)

        assert result == candidates
        assert result is not candidates
