"""Telegram command and message handlers."""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from requests import RequestException
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes
from yt_dlp.utils import DownloadError

from app.bot import jobs
from app.bot.keyboards import build_candidates_keyboard, parse_callback
from app.config import Settings, get_settings
from app.core.models import Candidate, Source, Track
from app.core.ratelimit import RateLimiter
from app.core.resolver import resolve_input
from app.core.youtube import DEFAULT_SEARCH_LIMIT, build_query, search

logger = logging.getLogger(__name__)

# Errors expected while resolving user input. Anything else bubbles up to the
# global error handler instead of being silently swallowed.
_RESOLVE_ERRORS = (RequestException, DownloadError, RuntimeError)
_SEARCH_ERRORS = (DownloadError, RuntimeError)

_SELECTION_KEY = "selection"
_RATE_LIMITER_KEY = "rate_limiter"

WELCOME_TEXT = (
    "Hi! I'm listen-the-video.\n\n"
    "Send me a song name or a YouTube/Spotify link. A YouTube link downloads "
    "that exact video directly; for a name or a Spotify link I search YouTube "
    "and show you the matches. Either way you get back the MP3 with its "
    "metadata attached.\n\n"
    "Use /help to see the available commands."
)

HELP_TEXT = (
    "How to use me:\n"
    "- Send a song name, for example: Daft Punk - Instant Crush\n"
    "- Or send a YouTube link: I download that exact video, no need to pick\n"
    "- Or send a Spotify link (used as a metadata reference)\n\n"
    "For a song name or a Spotify link I search YouTube and show the matches; "
    "pick one with the buttons under my reply and I'll download, convert and "
    "tag the MP3 for you.\n\n"
    "Commands:\n"
    "/start - show the welcome message\n"
    "/help - show this help\n"
    "/cancel - drop the current list of matches\n"
    "/id - show your Telegram id and username\n"
    "/users - (owner only) show who can use the bot\n\n"
    "Note: the public Telegram Bot API caps uploads at 50 MB."
)

PRIVATE_BOT_TEXT = (
    "Sorry, this bot is private. Send /id to see your Telegram id and "
    "username, then ask the owner to add you."
)
ADMIN_ONLY_TEXT = "Sorry, that command is only available to the bot owner."
RESOLVE_FAILED_TEXT = (
    "I could not resolve that input. Try a song name or a YouTube/Spotify link."
)
SEARCH_FAILED_TEXT = "The YouTube search failed. Please try again."
NO_RESULTS_TEXT = "I could not find anything on YouTube for that."
EXPIRED_SELECTION_TEXT = (
    "That selection is no longer available. Send the song again for a fresh list."
)
SELECTION_CANCELLED_TEXT = "Cleared. Send a song when you want to try again."
PREPARING_TEXT = "Downloading, converting and tagging the MP3..."
RATE_LIMITED_TEXT = (
    "You've reached the request limit for now. Please wait a bit before "
    "sending another track."
)


def _is_authorized(update: Update, settings: Settings) -> bool:
    """Return True if the sender is allowed to use the bot.

    Access is granted when no allow-list is configured (both the id and username
    lists empty), or when the sender's id or username is listed. Users without a
    public username can only be allowed by id.
    """
    if settings.allowed_user_ids is None and settings.allowed_usernames is None:
        return True

    user = update.effective_user
    if user is None:
        return False

    if settings.allowed_user_ids and user.id in settings.allowed_user_ids:
        return True

    username = (user.username or "").lstrip("@").lower()
    return bool(settings.allowed_usernames) and username in settings.allowed_usernames


def _is_admin(update: Update, settings: Settings) -> bool:
    """Return True if the sender is a bot admin (owner).

    Admins are the ids listed in ``ADMIN_USER_IDS``. When that list is empty the
    allow-listed user is treated as the owner, so a single-user setup needs no
    extra configuration.
    """
    user = update.effective_user
    if user is None:
        return False
    if settings.admin_user_ids:
        return user.id in settings.admin_user_ids
    return _is_authorized(update, settings)


# Signature of a Telegram update handler, used to type the admin_only wrapper.
_Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]


def admin_only(handler: _Handler) -> _Handler:
    """Restrict a command handler to the bot owner.

    Unauthorized senders get the private-bot notice; authorized non-admins get a
    short refusal. Roles only *add* owner powers, so this never loosens the
    existing allow-list check.
    """

    @functools.wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        settings = get_settings()
        if not _is_authorized(update, settings):
            await update.message.reply_text(PRIVATE_BOT_TEXT)
            return
        if not _is_admin(update, settings):
            await update.message.reply_text(ADMIN_ONLY_TEXT)
            return
        await handler(update, context)

    return wrapper


@dataclass
class _Selection:
    """A pending candidate list the user can still pick from."""

    track: Track
    candidates: list[Candidate]
    created_at: float
    limit: int
    message_id: int | None = None


def _now() -> float:
    """Wall-clock timestamp; kept as a seam so tests can control expiry."""
    return time.time()


def _store_selection(
    context: ContextTypes.DEFAULT_TYPE,
    track: Track,
    candidates: list[Candidate],
    *,
    limit: int,
    message_id: int | None,
) -> None:
    """Remember the candidates so a later button press can resolve them."""
    context.user_data[_SELECTION_KEY] = _Selection(
        track=track,
        candidates=candidates,
        created_at=_now(),
        limit=limit,
        message_id=message_id,
    )


def _get_selection(
    context: ContextTypes.DEFAULT_TYPE, settings: Settings
) -> _Selection | None:
    """Return the user's pending selection, dropping it once it has expired."""
    user_data = context.user_data or {}
    selection = user_data.get(_SELECTION_KEY)
    if selection is None:
        return None

    ttl_seconds = settings.selection_ttl_minutes * 60
    if ttl_seconds > 0 and _now() - selection.created_at > ttl_seconds:
        user_data.pop(_SELECTION_KEY, None)
        return None
    return selection


def _clear_selection(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Forget any pending selection for this user."""
    (context.user_data or {}).pop(_SELECTION_KEY, None)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /start command."""
    if not _is_authorized(update, get_settings()):
        await update.message.reply_text(PRIVATE_BOT_TEXT)
        return

    await update.message.reply_text(WELCOME_TEXT)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /help command."""
    if not _is_authorized(update, get_settings()):
        await update.message.reply_text(PRIVATE_BOT_TEXT)
        return

    await update.message.reply_text(HELP_TEXT)


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /id command, useful to configure ALLOWED_USER_IDS/ALLOWED_USERNAMES.

    Deliberately not gated so an unknown user can discover what to send the owner.
    """
    user = update.effective_user
    if user is None:
        return

    username = f"@{user.username}" if user.username else "(none set)"
    await update.message.reply_text(
        f"Your Telegram id: {user.id}\nYour username: {username}"
    )


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /cancel command: drop any pending candidate list."""
    if not _is_authorized(update, get_settings()):
        await update.message.reply_text(PRIVATE_BOT_TEXT)
        return

    _clear_selection(context)
    await update.message.reply_text(SELECTION_CANCELLED_TEXT)


def _format_access(settings: Settings) -> str:
    """Describe the configured access lists for the owner."""

    def ids(values: frozenset[int] | None) -> str:
        return ", ".join(str(value) for value in sorted(values)) if values else "anyone"

    def usernames(values: frozenset[str] | None) -> str:
        return ", ".join(f"@{value}" for value in sorted(values)) if values else "anyone"

    admins = (
        ids(settings.admin_user_ids)
        if settings.admin_user_ids
        else "(the allow-listed user)"
    )
    return "\n".join(
        [
            "Access configuration:",
            f"Admins: {admins}",
            f"Allowed ids: {ids(settings.allowed_user_ids)}",
            f"Allowed usernames: {usernames(settings.allowed_usernames)}",
        ]
    )


@admin_only
async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /users command: show the access configuration (owner only)."""
    await update.message.reply_text(_format_access(get_settings()))


def _format_candidates_prompt(track: Track, candidates: list[Candidate]) -> str:
    """Format the message shown above the candidate buttons."""
    count = len(candidates)
    found = f"Found {count} matches" if count > 1 else "Found 1 match"

    lines = [f"{found} for {track.title}:", ""]
    for index, candidate in enumerate(candidates, start=1):
        lines.append(f"{index}. {candidate.title}")
    lines.append("")
    lines.append("Pick one below.")
    return "\n".join(lines)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Resolve the input, search YouTube and offer the matches as buttons."""
    if not _is_authorized(update, get_settings()):
        await update.message.reply_text(PRIVATE_BOT_TEXT)
        return

    text = (update.message.text or "").strip()
    logger.info("Received message from user %s: %s", update.effective_user.id, text)

    await update.message.reply_chat_action(ChatAction.TYPING)

    try:
        # The resolver performs blocking network calls; keep them off the loop.
        track = await asyncio.to_thread(resolve_input, text)
    except _RESOLVE_ERRORS:
        logger.exception("Failed to resolve input: %s", text)
        await update.message.reply_text(RESOLVE_FAILED_TEXT)
        return

    if track.source is Source.YOUTUBE and track.source_url:
        # A YouTube link already points at the exact video: build it directly
        # instead of searching and asking the user to pick a match.
        await _start_direct_build(update, context, track, track.source_url)
        return

    query = build_query(track)
    try:
        candidates = await asyncio.to_thread(search, query)
    except _SEARCH_ERRORS:
        logger.exception("YouTube search failed for query: %s", query)
        await update.message.reply_text(SEARCH_FAILED_TEXT)
        return

    if not candidates:
        await update.message.reply_text(NO_RESULTS_TEXT)
        return

    prompt = await update.message.reply_text(
        _format_candidates_prompt(track, candidates),
        reply_markup=build_candidates_keyboard(candidates),
    )
    _store_selection(
        context,
        track,
        candidates,
        limit=DEFAULT_SEARCH_LIMIT,
        message_id=getattr(prompt, "message_id", None),
    )


async def _start_direct_build(
    update: Update, context: ContextTypes.DEFAULT_TYPE, track: Track, url: str
) -> None:
    """Queue a build straight from a YouTube link, skipping the picker."""
    candidate = Candidate(title=track.title, url=url, artist=track.artist)
    status = await update.message.reply_text(PREPARING_TEXT)
    _get_runner(context, get_settings()).spawn(
        update.effective_user.id, status, update.message, track, candidate
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle an inline button press: pick a match, show more, or cancel."""
    query = update.callback_query
    if query is None:
        return

    await query.answer()

    settings = get_settings()
    if not _is_authorized(update, settings):
        await query.message.reply_text(PRIVATE_BOT_TEXT)
        return

    action, index = parse_callback(query.data or "")
    if action == "cancel":
        _clear_selection(context)
        # Editing the text also drops the inline keyboard.
        await query.edit_message_text(SELECTION_CANCELLED_TEXT)
        return
    if action == "more":
        await _show_more_matches(update, context, settings)
        return

    selection = _get_selection(context, settings)
    if (
        action != "pick"
        or index is None
        or selection is None
        or not 0 <= index < len(selection.candidates)
    ):
        await query.message.reply_text(EXPIRED_SELECTION_TEXT)
        return

    candidate = selection.candidates[index]
    logger.info("User %s selected %s", update.effective_user.id, candidate.url)

    if not _get_limiter(context, settings).allow(update.effective_user.id):
        await query.message.reply_text(RATE_LIMITED_TEXT)
        return

    # Editing the text also drops the inline keyboard.
    await query.edit_message_text(f"Selected: {candidate.title}")
    status = await query.message.reply_text(PREPARING_TEXT)
    _get_runner(context, settings).spawn(
        update.effective_user.id, status, query.message, selection.track, candidate
    )


async def _show_more_matches(
    update: Update, context: ContextTypes.DEFAULT_TYPE, settings: Settings
) -> None:
    """Re-run the search with a larger limit and replace the candidate list."""
    query = update.callback_query
    selection = _get_selection(context, settings)
    if selection is None:
        await query.message.reply_text(EXPIRED_SELECTION_TEXT)
        return

    new_limit = selection.limit * 2
    try:
        candidates = await asyncio.to_thread(
            search, build_query(selection.track), new_limit
        )
    except _SEARCH_ERRORS:
        logger.exception("YouTube search failed while showing more matches")
        await query.message.reply_text(SEARCH_FAILED_TEXT)
        return

    if not candidates:
        await query.message.reply_text(NO_RESULTS_TEXT)
        return
    if candidates == selection.candidates:
        # Nothing new; skip the edit that would raise "message is not modified".
        return

    _store_selection(
        context,
        selection.track,
        candidates,
        limit=new_limit,
        message_id=selection.message_id,
    )
    await query.edit_message_text(
        _format_candidates_prompt(selection.track, candidates),
        reply_markup=build_candidates_keyboard(candidates),
    )


def _get_runner(context: ContextTypes.DEFAULT_TYPE, settings: Settings) -> jobs.JobRunner:
    """Return the application-wide job runner, creating it on first use."""
    runner = context.bot_data.get(jobs.BOT_DATA_KEY)
    if runner is None:
        runner = jobs.JobRunner(settings)
        context.bot_data[jobs.BOT_DATA_KEY] = runner
    return runner


def _get_limiter(
    context: ContextTypes.DEFAULT_TYPE, settings: Settings
) -> RateLimiter:
    """Return the application-wide rate limiter, creating it on first use."""
    limiter = context.bot_data.get(_RATE_LIMITER_KEY)
    if limiter is None:
        limiter = RateLimiter(
            settings.rate_limit_max_jobs, settings.rate_limit_window_seconds
        )
        context.bot_data[_RATE_LIMITER_KEY] = limiter
    return limiter


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log the error and notify the user when possible."""
    logger.error("Unhandled exception while processing an update", exc_info=context.error)

    if isinstance(update, Update) and update.effective_message is not None:
        await update.effective_message.reply_text(
            "Something went wrong while processing your request. Please try again."
        )
