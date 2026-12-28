"""Tests for the Telegram handlers."""

from __future__ import annotations

import asyncio
from typing import Callable
from unittest.mock import AsyncMock, MagicMock

from telegram import Update
from yt_dlp.utils import DownloadError

from app.bot import handlers, jobs
from app.config import Settings
from app.core import formats
from app.core.formats import AudioFormat
from app.core.models import Candidate, Source, Track


def _make_message() -> MagicMock:
    """Build a fake Message whose reply_text returns an editable status message."""
    status = MagicMock()
    status.edit_text = AsyncMock()
    status.delete = AsyncMock()

    message = MagicMock()
    message.reply_text = AsyncMock(return_value=status)
    message.reply_chat_action = AsyncMock()
    message.reply_audio = AsyncMock()
    message.status = status
    return message


def _make_update(
    *, user_id: int | None = 1, text: str | None = "hello"
) -> MagicMock:
    """Build a fake Update with async reply helpers."""
    update = MagicMock()
    if user_id is None:
        update.effective_user = None
    else:
        update.effective_user.id = user_id
    update.message = _make_message()
    update.message.text = text
    return update


def _make_context() -> MagicMock:
    """Build a fake context backed by real user_data and bot_data dicts."""
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {}
    return context


def _make_runner() -> MagicMock:
    """Build a fake job runner that records spawns without running them."""
    runner = MagicMock()
    runner.spawn = MagicMock()
    return runner


def _make_callback_update(data: str | None = "pick:0") -> MagicMock:
    """Build a fake Update for a callback query."""
    update = MagicMock()
    update.effective_user.id = 1
    update.callback_query.data = data
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.callback_query.message = _make_message()
    return update


def _with_selection(
    context: MagicMock,
    candidates: list[Candidate] | None = None,
    *,
    limit: int = 5,
) -> None:
    """Populate the selection state that handle_message would have stored."""
    handlers._store_selection(
        context,
        Track(title="Song", artist="Band"),
        candidates or [Candidate(title="First", url="u1")],
        limit=limit,
        message_id=1,
    )


class TestFormatCandidatesPrompt:
    def test_lists_candidates_with_numbers(self) -> None:
        track = Track(title="Instant Crush")
        candidates = [
            Candidate(title="First", url="u1"),
            Candidate(title="Second", url="u2"),
        ]

        text = handlers._format_candidates_prompt(track, candidates)

        assert "Found 2 matches for Instant Crush:" in text
        assert "1. First" in text
        assert "2. Second" in text

    def test_uses_singular_for_one_candidate(self) -> None:
        track = Track(title="Instant Crush")
        candidates = [Candidate(title="Only", url="u1")]

        text = handlers._format_candidates_prompt(track, candidates)

        assert "Found 1 match for" in text


class TestIsAuthorized:
    def test_open_when_no_allowed_user(self, make_settings: Callable[..., Settings]) -> None:
        settings = make_settings(allowed_user_ids=None)

        assert handlers._is_authorized(MagicMock(), settings) is True

    def test_allows_matching_user(self, make_settings: Callable[..., Settings]) -> None:
        settings = make_settings(allowed_user_ids=frozenset({7}))
        update = MagicMock()
        update.effective_user.id = 7

        assert handlers._is_authorized(update, settings) is True

    def test_allows_any_user_in_the_allow_list(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_user_ids=frozenset({7, 8}))
        update = MagicMock()
        update.effective_user.id = 8

        assert handlers._is_authorized(update, settings) is True

    def test_blocks_other_user(self, make_settings: Callable[..., Settings]) -> None:
        settings = make_settings(allowed_user_ids=frozenset({7}))
        update = MagicMock()
        update.effective_user.id = 8

        assert handlers._is_authorized(update, settings) is False

    def test_blocks_when_user_is_missing(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_user_ids=frozenset({7}))
        update = MagicMock()
        update.effective_user = None

        assert handlers._is_authorized(update, settings) is False

    def test_allows_user_by_username(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_usernames=frozenset({"alice"}))
        update = MagicMock()
        update.effective_user.id = 1
        update.effective_user.username = "@Alice"

        assert handlers._is_authorized(update, settings) is True

    def test_blocks_unlisted_username(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_usernames=frozenset({"alice"}))
        update = MagicMock()
        update.effective_user.id = 1
        update.effective_user.username = "bob"

        assert handlers._is_authorized(update, settings) is False

    def test_blocks_user_without_username(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_usernames=frozenset({"alice"}))
        update = MagicMock()
        update.effective_user.id = 1
        update.effective_user.username = None

        assert handlers._is_authorized(update, settings) is False

    def test_username_list_alone_restricts(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(
            allowed_user_ids=None, allowed_usernames=frozenset({"alice"})
        )
        update = MagicMock()
        update.effective_user.id = 1
        update.effective_user.username = "bob"

        assert handlers._is_authorized(update, settings) is False

    def test_allows_by_id_when_username_is_missing(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(allowed_user_ids=frozenset({7}))
        update = MagicMock()
        update.effective_user.id = 7
        update.effective_user.username = None

        assert handlers._is_authorized(update, settings) is True


class TestCommands:
    def test_start_sends_welcome(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_update()

        asyncio.run(handlers.start_command(update, MagicMock()))

        update.message.reply_text.assert_awaited_once_with(handlers.WELCOME_TEXT)

    def test_start_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        update = _make_update(user_id=8)

        asyncio.run(handlers.start_command(update, MagicMock()))

        update.message.reply_text.assert_awaited_once_with(handlers.PRIVATE_BOT_TEXT)

    def test_help_sends_help_text(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_update()

        asyncio.run(handlers.help_command(update, MagicMock()))

        update.message.reply_text.assert_awaited_once_with(handlers.HELP_TEXT)

    def test_id_sends_user_id_and_username(self) -> None:
        update = _make_update(user_id=42)
        update.effective_user.username = "alice"

        asyncio.run(handlers.id_command(update, MagicMock()))

        (message,) = update.message.reply_text.await_args.args
        assert "42" in message
        assert "@alice" in message

    def test_id_reports_missing_username(self) -> None:
        update = _make_update(user_id=42)
        update.effective_user.username = None

        asyncio.run(handlers.id_command(update, MagicMock()))

        (message,) = update.message.reply_text.await_args.args
        assert "(none set)" in message

    def test_id_ignores_missing_user(self) -> None:
        update = _make_update(user_id=None)

        asyncio.run(handlers.id_command(update, MagicMock()))

        update.message.reply_text.assert_not_awaited()

    def test_cancel_clears_the_pending_selection(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        _with_selection(context)
        update = _make_update()

        asyncio.run(handlers.cancel_command(update, context))

        assert "selection" not in context.user_data
        update.message.reply_text.assert_awaited_once_with(
            handlers.SELECTION_CANCELLED_TEXT
        )

    def test_cancel_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        update = _make_update(user_id=8)

        asyncio.run(handlers.cancel_command(update, _make_context()))

        update.message.reply_text.assert_awaited_once_with(handlers.PRIVATE_BOT_TEXT)


class TestFormatCommand:
    def test_shows_a_button_per_format(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_update()

        asyncio.run(handlers.format_command(update, _make_context()))

        (message,) = update.message.reply_text.await_args.args
        assert formats.spec(AudioFormat.MP3_320).label in message
        keyboard = update.message.reply_text.await_args.kwargs["reply_markup"]
        assert len(keyboard.inline_keyboard) == len(formats.all_formats())

    def test_marks_the_configured_default(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers,
            "get_settings",
            lambda: make_settings(output_format=AudioFormat.M4A),
        )
        update = _make_update()

        asyncio.run(handlers.format_command(update, _make_context()))

        (message,) = update.message.reply_text.await_args.args
        assert formats.spec(AudioFormat.M4A).label in message

    def test_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        update = _make_update(user_id=8)

        asyncio.run(handlers.format_command(update, _make_context()))

        update.message.reply_text.assert_awaited_once_with(handlers.PRIVATE_BOT_TEXT)


class TestFormatCallback:
    def test_stores_the_choice_for_the_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        update = _make_callback_update("format:flac")

        asyncio.run(handlers.format_callback(update, context))

        assert handlers._user_format(context, make_settings()) is AudioFormat.FLAC
        expected = handlers.FORMAT_SET_TEXT.format(
            label=formats.spec(AudioFormat.FLAC).label
        )
        update.callback_query.edit_message_text.assert_awaited_once_with(expected)

    def test_answers_the_callback_query(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_callback_update("format:mp3_128")

        asyncio.run(handlers.format_callback(update, _make_context()))

        update.callback_query.answer.assert_awaited_once()

    def test_ignores_an_unknown_format(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        update = _make_callback_update("format:ogg")

        asyncio.run(handlers.format_callback(update, context))

        assert handlers._FORMAT_KEY not in context.user_data
        update.callback_query.edit_message_text.assert_not_awaited()

    def test_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        context = _make_context()
        update = _make_callback_update("format:flac")
        update.effective_user.id = 8

        asyncio.run(handlers.format_callback(update, context))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.PRIVATE_BOT_TEXT
        )
        assert handlers._FORMAT_KEY not in context.user_data

    def test_ignores_missing_callback_query(self) -> None:
        update = MagicMock()
        update.callback_query = None

        asyncio.run(handlers.format_callback(update, _make_context()))


class TestUserFormat:
    def test_defaults_to_the_setting(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(output_format=AudioFormat.FLAC)

        assert handlers._user_format(_make_context(), settings) is AudioFormat.FLAC

    def test_prefers_the_user_choice(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        settings = make_settings(output_format=AudioFormat.MP3_320)
        context = _make_context()
        context.user_data[handlers._FORMAT_KEY] = AudioFormat.M4A

        assert handlers._user_format(context, settings) is AudioFormat.M4A


class TestHandleMessage:
    def test_offers_candidates_as_buttons(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(title="Instant Crush", artist="Daft Punk", source=Source.YOUTUBE)
        candidates = [
            Candidate(title="First", url="u1"),
            Candidate(title="Second", url="u2"),
        ]
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", lambda query: candidates)
        context = _make_context()
        update = _make_update(text="Daft Punk - Instant Crush")

        asyncio.run(handlers.handle_message(update, context))

        selection = context.user_data["selection"]
        assert selection.track == track
        assert selection.candidates == candidates
        assert selection.limit == handlers.DEFAULT_SEARCH_LIMIT
        (message,) = update.message.reply_text.await_args.args
        assert "1. First" in message
        keyboard = update.message.reply_text.await_args.kwargs["reply_markup"]
        assert len(keyboard.inline_keyboard) == 3  # two candidates + action row

    def test_searches_with_artist_and_title(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(title="Instant Crush", artist="Daft Punk")
        queries: list[str] = []

        def fake_search(query: str) -> list[Candidate]:
            queries.append(query)
            return [Candidate(title="First", url="u1")]

        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", fake_search)
        update = _make_update()

        asyncio.run(handlers.handle_message(update, _make_context()))

        assert queries == ["Daft Punk Instant Crush"]

    def test_reports_no_results(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(title="Instant Crush")
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", lambda query: [])
        context = _make_context()
        update = _make_update()

        asyncio.run(handlers.handle_message(update, context))

        update.message.reply_text.assert_awaited_once_with(handlers.NO_RESULTS_TEXT)
        assert context.user_data == {}

    def test_reports_search_failure(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())

        def _fail(query: str) -> list[Candidate]:
            raise DownloadError("search failed")

        monkeypatch.setattr(handlers, "resolve_input", lambda text: Track(title="Song"))
        monkeypatch.setattr(handlers, "search", _fail)
        update = _make_update()

        asyncio.run(handlers.handle_message(update, _make_context()))

        update.message.reply_text.assert_awaited_once_with(handlers.SEARCH_FAILED_TEXT)

    def test_reports_resolution_failure(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())

        def _fail(text: str) -> Track:
            raise RuntimeError("resolution failed")

        monkeypatch.setattr(handlers, "resolve_input", _fail)
        update = _make_update(text="???")

        asyncio.run(handlers.handle_message(update, _make_context()))

        (message,) = update.message.reply_text.await_args.args
        assert "could not resolve" in message

    def test_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        update = _make_update(user_id=8)

        asyncio.run(handlers.handle_message(update, _make_context()))

        update.message.reply_text.assert_awaited_once_with(handlers.PRIVATE_BOT_TEXT)

    def test_youtube_link_builds_directly_without_searching(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(
            title="Instant Crush",
            artist="Daft Punk",
            source=Source.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=u1",
        )
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        search = MagicMock()
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", search)
        update = _make_update(text="https://www.youtube.com/watch?v=u1")

        asyncio.run(handlers.handle_message(update, context))

        search.assert_not_called()
        update.message.reply_text.assert_awaited_once_with(handlers.PREPARING_TEXT)
        (user_id, status, message, spawned_track, candidate) = runner.spawn.call_args.args
        assert user_id == 1
        assert status is update.message.status
        assert message is update.message
        assert spawned_track == track
        assert candidate.url == "https://www.youtube.com/watch?v=u1"
        assert candidate.title == "Instant Crush"
        assert candidate.artist == "Daft Punk"

    def test_direct_build_uses_the_users_format(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(
            title="Instant Crush",
            artist="Daft Punk",
            source=Source.YOUTUBE,
            source_url="https://www.youtube.com/watch?v=u1",
        )
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        context.user_data[handlers._FORMAT_KEY] = AudioFormat.M4A
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        update = _make_update(text="https://www.youtube.com/watch?v=u1")

        asyncio.run(handlers.handle_message(update, context))

        assert runner.spawn.call_args.kwargs["audio_format"] is AudioFormat.M4A

    def test_spotify_link_still_searches_and_offers_candidates(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(
            title="Instant Crush",
            artist="Daft Punk",
            source=Source.SPOTIFY,
            source_url="https://open.spotify.com/track/abc",
        )
        candidates = [Candidate(title="First", url="u1")]
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", lambda query: candidates)
        update = _make_update(text="https://open.spotify.com/track/abc")

        asyncio.run(handlers.handle_message(update, context))

        runner.spawn.assert_not_called()
        assert context.user_data["selection"].candidates == candidates

    def test_youtube_link_without_url_falls_back_to_search(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        track = Track(title="Instant Crush", source=Source.YOUTUBE)
        candidates = [Candidate(title="First", url="u1")]
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        monkeypatch.setattr(handlers, "resolve_input", lambda text: track)
        monkeypatch.setattr(handlers, "search", lambda query: candidates)
        update = _make_update()

        asyncio.run(handlers.handle_message(update, context))

        runner.spawn.assert_not_called()
        assert context.user_data["selection"].candidates == candidates


class TestHandleCallback:
    def test_queues_the_selected_track(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        _with_selection(context, [Candidate(title="First", url="u1")])
        update = _make_callback_update("pick:0")

        asyncio.run(handlers.handle_callback(update, context))

        (selected,) = update.callback_query.edit_message_text.await_args.args
        assert "First" in selected
        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.PREPARING_TEXT
        )
        (user_id, status, message, track, candidate) = runner.spawn.call_args.args
        assert user_id == 1
        assert status is update.callback_query.message.status
        assert message is update.callback_query.message
        assert track == context.user_data["selection"].track
        assert candidate.url == "u1"

    def test_queues_with_the_users_format(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        context.user_data[handlers._FORMAT_KEY] = AudioFormat.FLAC
        _with_selection(context, [Candidate(title="First", url="u1")])
        update = _make_callback_update("pick:0")

        asyncio.run(handlers.handle_callback(update, context))

        assert runner.spawn.call_args.kwargs["audio_format"] is AudioFormat.FLAC

    def test_answers_the_callback_query(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = _make_runner()
        _with_selection(context)
        update = _make_callback_update()

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.answer.assert_awaited_once()

    def test_rejects_out_of_range_index(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        _with_selection(context)
        update = _make_callback_update("pick:9")

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.EXPIRED_SELECTION_TEXT
        )
        update.callback_query.edit_message_text.assert_not_awaited()

    def test_rejects_malformed_callback(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        _with_selection(context)
        update = _make_callback_update("nonsense")

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.EXPIRED_SELECTION_TEXT
        )

    def test_rejects_when_state_is_missing(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_callback_update("pick:0")

        asyncio.run(handlers.handle_callback(update, _make_context()))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.EXPIRED_SELECTION_TEXT
        )

    def test_blocks_unauthorized_user(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(allowed_user_ids=frozenset({7}))
        )
        context = _make_context()
        _with_selection(context)
        update = _make_callback_update("pick:0")
        update.effective_user.id = 8

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.PRIVATE_BOT_TEXT
        )

    def test_blocks_after_rate_limit_is_exceeded(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(rate_limit_max_jobs=1)
        )
        runner = _make_runner()
        context = _make_context()
        context.bot_data[jobs.BOT_DATA_KEY] = runner
        _with_selection(context)

        first = _make_callback_update("pick:0")
        asyncio.run(handlers.handle_callback(first, context))
        second = _make_callback_update("pick:0")
        asyncio.run(handlers.handle_callback(second, context))

        runner.spawn.assert_called_once()
        second.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.RATE_LIMITED_TEXT
        )
        second.callback_query.edit_message_text.assert_not_awaited()

    def test_ignores_missing_callback_query(self) -> None:
        update = MagicMock()
        update.callback_query = None

        asyncio.run(handlers.handle_callback(update, _make_context()))

    def test_cancel_button_clears_the_selection(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        _with_selection(context)
        update = _make_callback_update("cancel")

        asyncio.run(handlers.handle_callback(update, context))

        assert "selection" not in context.user_data
        update.callback_query.edit_message_text.assert_awaited_once_with(
            handlers.SELECTION_CANCELLED_TEXT
        )

    def test_expired_selection_is_rejected(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(
            handlers, "get_settings", lambda: make_settings(selection_ttl_minutes=10)
        )
        clock = [1_000.0]
        monkeypatch.setattr(handlers, "_now", lambda: clock[0])
        context = _make_context()
        _with_selection(context)
        clock[0] = 1_000.0 + 11 * 60  # past the 10-minute TTL
        update = _make_callback_update("pick:0")

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.EXPIRED_SELECTION_TEXT
        )
        update.callback_query.edit_message_text.assert_not_awaited()
        assert "selection" not in context.user_data

    def test_show_more_widens_the_search(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        _with_selection(context, limit=5)
        limits: list[int] = []

        def fake_search(query: str, limit: int = 5) -> list[Candidate]:
            limits.append(limit)
            return [Candidate(title=f"c{i}", url=f"u{i}") for i in range(limit)]

        monkeypatch.setattr(handlers, "search", fake_search)
        update = _make_callback_update("more")

        asyncio.run(handlers.handle_callback(update, context))

        assert limits == [10]
        selection = context.user_data["selection"]
        assert selection.limit == 10
        assert len(selection.candidates) == 10
        update.callback_query.edit_message_text.assert_awaited_once()

    def test_show_more_expires_without_a_selection(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        update = _make_callback_update("more")

        asyncio.run(handlers.handle_callback(update, _make_context()))

        update.callback_query.message.reply_text.assert_awaited_once_with(
            handlers.EXPIRED_SELECTION_TEXT
        )

    def test_show_more_skips_identical_results(
        self, monkeypatch, make_settings: Callable[..., Settings]
    ) -> None:
        monkeypatch.setattr(handlers, "get_settings", lambda: make_settings())
        context = _make_context()
        same = [Candidate(title="First", url="u1")]
        _with_selection(context, same)
        monkeypatch.setattr(handlers, "search", lambda query, limit=5: same)
        update = _make_callback_update("more")

        asyncio.run(handlers.handle_callback(update, context))

        update.callback_query.edit_message_text.assert_not_awaited()


class TestGetRunner:
    def test_creates_a_runner_once(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        context = _make_context()

        first = handlers._get_runner(context, make_settings())
        second = handlers._get_runner(context, make_settings())

        assert first is second
        assert context.bot_data[jobs.BOT_DATA_KEY] is first

    def test_returns_the_stored_runner(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        context = _make_context()
        stored = MagicMock()
        context.bot_data[jobs.BOT_DATA_KEY] = stored

        assert handlers._get_runner(context, make_settings()) is stored


class TestGetLimiter:
    def test_creates_a_limiter_once(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        context = _make_context()

        first = handlers._get_limiter(context, make_settings())
        second = handlers._get_limiter(context, make_settings())

        assert first is second

    def test_returns_the_stored_limiter(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        context = _make_context()
        stored = MagicMock()
        context.bot_data[handlers._RATE_LIMITER_KEY] = stored

        assert handlers._get_limiter(context, make_settings()) is stored


class TestErrorHandler:
    def test_notifies_user(self) -> None:
        update = MagicMock(spec=Update)
        update.effective_message.reply_text = AsyncMock()
        context = MagicMock()
        context.error = ValueError("boom")

        asyncio.run(handlers.error_handler(update, context))

        update.effective_message.reply_text.assert_awaited_once()

    def test_ignores_non_update(self) -> None:
        context = MagicMock()
        context.error = ValueError("boom")

        asyncio.run(handlers.error_handler(None, context))
