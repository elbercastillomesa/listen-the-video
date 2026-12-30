# Feature Plan

Implementation plan for improvements to `listen-the-video`.

First round — **metadata/cover caching (#1)**, **job queue with progress
feedback (#2)**, **`/cancel` and better selection state (#4)**, **richer tags
(#6)**, **configurable filename scheme (#7)** and **health/status surface
(#12)** — now largely implemented.

A **second round** (operations, multi-user and a local model), prompted by
`yt-dlp` breakage on the ODROID, is sketched under
[Next round (backlog)](#next-round-backlog) below; each workstream there maps to
a GitHub issue.

The remaining unscheduled ideas are tracked in the "Future Improvements"
section of the [README](../README.md).

## Guiding principles

- Keep the existing modular split: `app/bot` (Telegram), `app/core` (pure logic),
  `app/config.py` (settings).
- Core modules must stay free of Telegram imports; the bot layer is the only one
  that talks to `python-telegram-bot`.
- Every new setting is optional with a safe default so existing `.env` files keep
  working.
- Work is test-driven: each feature ships with unit tests in `tests/` (network
  mocked, deterministic).

## Proposed implementation order

0. **Bugs — input resolution** — inverted "Title - Artist" input and scheme-less
   links, both corrected before the metadata lookup. *(implemented)*
1. **#2 Job queue + progress** — touches the delivery path: bounds concurrency,
   serializes per user and reports staged progress. *(implemented)*
2. **#1 Caching** — self-contained, immediately reduces latency and API pressure.
3. **#4 Selection state + `/cancel`** — bot-layer only, builds on #2.
   *(implemented)*
4. **#6 Richer tags** and **#7 Filename scheme** — output quality, independent.
   *(both done)*
5. **#12 Health/status** — deferred; see the metric assessment in its section.
6. **YouTube-link fast path** — bot-layer only; a YouTube link builds directly
   instead of showing the picker. *(implemented)*

---

## Bug — inverted "Title - Artist" input

> **Status:** implemented (branch `bug-metadata-fix`).

**Goal.** A typed request like `el breve espacio - mario ortiz` (title first,
artist second) was split as "Artist - Title", so the metadata lookup matched the
wrong track and the file was named and tagged incorrectly.

**Root cause.** [`split_artist_title`](../app/core/resolver.py) rigidly assumes
"Artist - Title". With the pair inverted, Deezer's correct hit is rejected (it is
filed under the real artist) and MusicBrainz's loose artist comparison can accept
an unrelated band.

**Design.**

- New module `app/core/matching.py`:
  - `normalize`: lower-case, strip accents (NFKD) and punctuation, collapse
    whitespace.
  - `similarity`: exact match `1.0`, containment `0.85`, token overlap
    `0.6 × shared / max(len)`, else `0.0`.
  - `compare`: scores a candidate against both orientations, returning
    `(straight, swapped)`.
  - `identify`: probes MusicBrainz (`search_recordings`, both orientations) and
    Deezer's order-insensitive free-text search; returns the canonical track only
    when `swapped >= IDENTITY_THRESHOLD` **and** `swapped > straight`, so a
    correctly typed pair is never rewritten.
- [`pipeline.build_mp3`](../app/core/pipeline.py#L39) runs a new `_identify_track`
  step between candidate selection and `fetch_metadata`. Only `Source.TEXT`
  requests are re-identified; link inputs keep their authoritative artist/title.
- [`metadata._same_artist`](../app/core/metadata.py) tightened to a word-based
  comparison (exact or whole-word prefix) so a substring of the target no longer
  matches; the merged artist name now prefers Deezer over MusicBrainz.

**Config (new).** None. The confidence threshold is a module constant
(`IDENTITY_THRESHOLD`).

**Edge cases / risks.**

- Both sources are best-effort: a network error logs a warning and yields no
  candidates, leaving the original split untouched.
- Low confidence keeps the current split (the caller's fallback), so behaviour is
  unchanged when the sources disagree.
- Known caveat: for an inverted pair the resolver can land on a remix/edit rather
  than the original studio recording when both score equally.

**Tests.** `tests/test_matching.py` (normalization, scoring, orientation
comparison, both-source lookup and error tolerance); extended
`tests/test_pipeline.py` (step order, re-identification, uncertain fallback,
link inputs skipped) and `tests/test_metadata.py` (Deezer artist priority,
rejecting substring-only artist matches).

---

## Bug — scheme-less YouTube/Spotify links treated as text

> **Status:** implemented (branch `bug-metadata-fix`).

**Goal.** A pasted link without a scheme, e.g. `youtube.com/watch?v=...` or
`youtu.be/...`, must be recognised as a link and resolved with its real metadata,
not searched for as a literal text query.

**Root cause.** [`YOUTUBE_URL_RE`](../app/core/resolver.py#L23) and
[`SPOTIFY_URL_RE`](../app/core/resolver.py#L29) required an explicit `https://`
scheme, so a bare host fell through to `Source.TEXT`. The bot then searched
YouTube for the URL string itself, matched the wrong video, and produced no usable
metadata or filename.

**Design.**

- Both URL regexes make the scheme optional (`(?:https?://)?`).
- [`resolve_input`](../app/core/resolver.py#L70) passes a recognised link through
  `_absolute_url`, which prepends `https://` when the scheme is missing (yt-dlp and
  requests need an absolute URL).

**Config (new).** None.

**Tests.** `tests/test_resolver.py` — detection without a scheme for YouTube and
Spotify, plus scheme normalisation on dispatch.

---

## #1 — Metadata and cover caching

**Goal.** Stop re-querying Deezer, MusicBrainz and the Cover Art Archive for
tracks already looked up. Reduce latency, API pressure and occasional rate
limits. Optionally reuse the built MP3 for repeat requests (opt-in).

**Design.**

- New module `app/core/cache.py` with a small JSON-on-disk store under
  `DATA_DIR/cache/`:
  - `MetadataCache`: key = sha256 of normalized `artist|title`; value = serialized
    [`TrackMetadata`](../app/core/metadata.py#L39) plus a `stored_at` timestamp.
  - `CoverCache`: key = sha256 of the cover URL; value = the image bytes plus the
    MIME type (stored as `<key>.bin` + `<key>.json`).
- TTL-based expiry (`CACHE_TTL_DAYS`, default 30). Corrupt or unreadable entries
  are treated as misses and overwritten, never raised.
- Wire into [`fetch_metadata`](../app/core/metadata.py#L51): check cache →
  on miss, run the existing Deezer/MusicBrainz flow → store. The cache stores the
  **merged** result, so the merge rules stay in one place.
- Wire into [`_download_cover`](../app/core/tagger.py#L49): cache hit returns the
  stored bytes without a network call. Keep the same graceful `None` fallback.

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `CACHE_ENABLED` | `true` | Global switch. |
| `CACHE_TTL_DAYS` | `30` | `0` disables expiry (never stale-check). |
| `CACHE_DIR` | `<DATA_DIR>/cache` | Kept out of the work-dir cleanup. |

**Edge cases / risks.**

- Never let a cache failure break a build: reads/writes are best-effort.
- Do not cache negative results (a miss today may hit tomorrow).
- Concurrency: writes go through a temp file + `os.replace` (atomic).
- Covered later by #2: a cached MP3 short-circuit is a separate, opt-in step and
  is **not** part of this plan.

**Tests.** `tests/test_cache.py` (round-trip, TTL expiry, corrupt file tolerated,
atomic write). Extend `tests/test_metadata.py` to assert a second lookup issues no
HTTP request (count mocked calls).

---

## #2 — Job queue with progress feedback

> **Status:** implemented (branch `job-queue-progress`). Progress reporting,
> concurrency caps and the stage enum match the design below.

**Goal.** Replace the fire-and-forget `asyncio.to_thread(build_mp3, ...)` in
[`_deliver_track`](../app/bot/handlers.py#L199) with a small job runner that
bounds concurrency, serializes a user's own jobs and reports staged progress by
editing the status message.

**Design.**

- New `app/core/progress.py`: a `ProgressCallback` type plus a no-op default.
  Stages are an enum: `SEARCHING`, `DOWNLOADING`, `CONVERTING`, `TAGGING`,
  `SENDING`.
- New `app/bot/jobs.py`: an asyncio scheduler holding
  - a global `asyncio.Semaphore(MAX_CONCURRENT_JOBS)`, and
  - one `asyncio.Lock` per user id.
  Jobs are submitted from the handler; the scheduler runs `build_mp3` via
  `asyncio.to_thread` and delivers results.
- Thread→loop progress: the worker thread reports through a thread-safe callback
  that schedules message edits on the loop (`loop.call_soon_threadsafe`), so the
  core modules stay Telegram-free.
- [`pipeline.build_mp3`](../app/core/pipeline.py#L36) gains an
  `on_progress: ProgressCallback | None = None` parameter and reports each stage.
- [`youtube.download_audio`](../app/core/youtube.py#L64) gains a `progress_hooks`
  entry that translates yt-dlp's `_percent_str` into a `DOWNLOADING` detail
  (e.g. `Downloading 45%`).
- Edits are throttled (`PROGRESS_UPDATE_INTERVAL_SECONDS`, default `1.5`) and only
  applied on meaningful change, to respect Telegram's edit rate limits.
- The final stage deletes the status message (existing behaviour) once the audio
  is sent.

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `MAX_CONCURRENT_JOBS` | `2` | Global parallelism across users. |
| `PROGRESS_UPDATE_INTERVAL_SECONDS` | `1.5` | Min interval between status edits. |

**Edge cases / risks.**

- A failed stage must still clear the status message and surface the existing
  error text; keep the current `_DELIVERY_ERRORS` handling.
- `yt-dlp` progress hook fires from its thread — propagate via the scheduler,
  never touch `asyncio` objects directly from the hook.
- ffmpeg progress is coarse; a stage-only update for `CONVERTING` is acceptable
  in this iteration (optional `-progress pipe:1` parsing is a follow-up).

**Tests.** `tests/test_jobs.py` (per-user serialization, global concurrency cap,
progress ordering); extend `tests/test_pipeline.py` to assert the callback fires
in stage order; extend `tests/test_handlers.py` to assert the status text is
edited and finally deleted.

---

## Multi-user support (allow-list + rate limiting)

> **Status:** implemented — the id allow-list and rate limiter merged in #35; the
> username allow-list is added on top.

**Goal.** Let several people share one bot instance safely: decide *who* may talk
to it, and *how much work* each may request.

**Design.**

- Replace the single `ALLOWED_USER_ID` with `ALLOWED_USER_IDS` (comma-separated).
  [`_get_user_ids`](../app/config.py) unions both variables, so existing `.env`
  files keep working; an empty set means no user is restricted by id.
- Add an optional username allow-list, `ALLOWED_USERNAMES` (comma-separated,
  case-insensitive, a leading `@` is stripped by
  [`_get_usernames`](../app/config.py)). Telegram exposes no way to resolve a
  handle to an id before that user contacts the bot, so handles are matched
  against the incoming update's `effective_user.username`.
- The authorization gate [`_is_authorized`](../app/bot/handlers.py) grants access
  when **both** lists are empty, or when the sender's id **or** username is
  listed. A user with no public username can only be allowed by id.
- `/id` is deliberately **not** gated, so an unknown user can read their own
  numeric id and `@username` and send them to the owner; the private-bot message
  points them at it.
- New Telegram-free module [`app/core/ratelimit.py`](../app/core/ratelimit.py): a
  per-user sliding-window limiter (`RateLimiter.allow(user_id)`) with an
  injectable clock; `max_jobs == 0` disables limiting. It lives in `bot_data`,
  like the job runner.
- The build path (the candidate-button callback) consults the limiter before
  spawning a job; an over-limit request gets a friendly message and no job.

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `ALLOWED_USER_IDS` | *(empty)* | Comma-separated ids. Empty + no usernames = open to anyone. |
| `ALLOWED_USER_ID` | *(empty)* | Legacy single id; unioned into the list. |
| `ALLOWED_USERNAMES` | *(empty)* | Comma-separated handles; case-insensitive, `@` optional. |
| `RATE_LIMIT_MAX_JOBS` | `10` | Builds per user per window. `0` disables. |
| `RATE_LIMIT_WINDOW_SECONDS` | `3600` | Sliding-window length, in seconds. |

**Edge cases / risks.**

- Counters are in-memory per container: a restart clears them. Acceptable until
  the structured job store lands below.
- Only builds are limited (searches are not), matching "max jobs".
- Back-compat: the union of the two id variables means a stale `ALLOWED_USER_ID`
  cannot silently lock the owner out.
- Usernames are unique but mutable: a rename (or a freed handle later claimed by
  someone else) can grant or revoke access. The follow-ups below remove this.

**Future follow-ups.**

- **(B) Bind handle → id on first use** so a later rename never locks a user out.
- **(C) Request/approval onboarding**: an unknown user asks for access, the owner
  approves from a message showing the requester's id and `@username`, and the id
  is persisted — so nobody looks up ids by hand.

**Tests.** `tests/test_ratelimit.py` (limit, sliding window, per-user isolation,
`0` disables); `tests/test_config.py` (id list parsing, legacy merge, username
normalization, malformed value and rate-limit validation); `tests/test_handlers.py`
(id/username membership, open only when both lists are empty, `/id` shows id and
handle, the rate-limit gate suppresses the spawn).

---

## #4 — `/cancel` and better selection state

> **Status:** implemented (branch `selection-state-cancel`). The TTL, the
> `/cancel` command, the "Show more"/"Cancel" buttons and the callback dispatcher
> match the design below.

**Goal.** Bound the lifetime of the stored candidate list, let the user refresh
or request more results, and give an escape hatch so a stuck selection state does
not block the next request.

**Design.**

- Store selection state in `user_data` as a small record:
  `{track, candidates, message_id, created_at, limit}`.
- Expiry: selections older than `SELECTION_TTL_MINUTES` (default `10`) are
  treated as expired and cleared, reusing the existing
  [`EXPIRED_SELECTION_TEXT`](../app/bot/handlers.py#L69) path.
- New `/cancel` command ([`main.py`](../app/main.py#L28) registration) that clears
  the user's pending selection and confirms.
- Keyboard additions in [`keyboards.py`](../app/bot/keyboards.py#L17):
  - a "Show more" button that re-runs the search with a larger `limit`
    (e.g. `DEFAULT_SEARCH_LIMIT` → `2 × limit`) and replaces the list;
  - a "Cancel" button that clears state (same effect as `/cancel`).
  - Add `more`/`cancel` callback tokens alongside `pick:` and a `parse_callback`
    dispatcher that returns the action plus any candidate index.

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `SELECTION_TTL_MINUTES` | `10` | Lifetime of a candidate list. |

**Edge cases / risks.**

- Keep the "one active selection per user" assumption (single-user project); no
  conversation threading needed.
- Expired-selection messages must not throw when `user_data` is empty.
- The button callback and the `/cancel` command must share the clear logic.

**Tests.** `tests/test_keyboards.py` (new buttons and callback parsing);
`tests/test_handlers.py` (TTL expiry, `/cancel` clears state, "Show more"
increases the result count).

---

## #6 — Richer tags

> **Status:** implemented, in three stages (branch `tags-numbering` for stage 1,
> `tags-isrc-composer` for stage 2, `tags-lyrics` for stage 3).
> **Stage 1 (numbering & album artist) — implemented**: `track_number`,
> `total_tracks`, `disc_number` and `album_artist` come from Deezer and are
> written as `TRCK`/`TPOS`/`TPE2`.
> **Stage 2 (ISRC + composer) — implemented**: `isrc` and `composer` are read
> from Deezer first (track `isrc`, album `contributors` with a composer role)
> and fall back to MusicBrainz (`isrc-list`, composer artist-relations), written
> as `TSRC`/`TCOM`; the genre is trimmed and title-cased before tagging.
> **Stage 3 (lyrics) — implemented**: plain lyrics are fetched from LRCLIB and
> written as a `USLT` frame, gated by `ENABLE_LYRICS` (default `true`) with
> `LRCLIB_TIMEOUT` for the request; a missing track (404) or any other failure
> simply skips lyrics.

**Goal.** Write a more complete ID3v2.3 set so players show correct ordering,
album artist, composer, ISRC and (optionally) lyrics.

**Design.**

- Extend [`TrackMetadata`](../app/core/metadata.py#L39) with:
  `track_number`, `total_tracks`, `disc_number`, `album_artist`, `composer`,
  `isrc`, `lyrics` (all optional).
- Sources:
  - Deezer track: `track_position`, `disk_number`, `isrc`; album: `nb_tracks`,
    `artist.name` (album artist), `contributors` with a composer role (composer).
  - MusicBrainz recording: `isrc-list` for ISRC, artist-relations of type
    `composer` for the composer, existing tag-list for genre.
  - Lyrics: add **LRCLIB** (`https://lrclib.net/api/get`), free and key-less;
    stored as plain lyrics. Gate behind `ENABLE_LYRICS` (default `true`).
- Merge order in [`fetch_metadata`](../app/core/metadata.py#L63) stays
  Deezer-first for album/track fields (including composer and ISRC),
  MusicBrainz-first for date/genre.
- Tagger ([`tagger.py`](../app/core/tagger.py#L20)) writes the new frames:
  `TRCK` (`n/total`), `TPOS` (`n/total`), `TPE2`, `TCOM`, `TSRC`, `USLT`.
- Light genre normalization (trim, title case, drop empties) before tagging.

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `ENABLE_LYRICS` | `true` | Fetch/embed lyrics from LRCLIB. |
| `LRCLIB_TIMEOUT` | `15` | Seconds. |

**Edge cases / risks.**

- The file is saved as **ID3v2.3**; verify `TDRC` survives a v2.3 save (mutagen
  may map it to `TYER`). If not, write `TYER` explicitly.
- Missing fields are simply skipped (existing `_set_text` behaviour).
- LRCLIB may 404 for unknown tracks → skip lyrics, never fail the build.

**Tests.** `tests/test_metadata.py` (ISRC, track/disc numbers, lyrics parsing with
LRCLIB mocked; 404 tolerated); `tests/test_tagger.py` (new frames present and
correctly formatted).

---

## #7 — Configurable filename scheme

**Goal.** Name delivered files from a template instead of the YouTube id, so
downloads sort cleanly (`Artist - Title.mp3` by default).

**Design.**

- New helper `app/core/naming.py`: `render_filename(template, metadata, track)`
  with token substitution (`{artist}`, `{title}`, `{album}`, `{year}`,
  `{track}`) and filesystem sanitization (strip `/ \ : * ? " < > |`, collapse
  whitespace, cap length, and fall back to the current stem when a token is
  empty).
- Assign the name after tagging in [`pipeline.build_mp3`](../app/core/pipeline.py#L36)
  (rename the produced MP3 within the work dir). The Telegram `filename`,
  `title` and `performer` in
  [`_deliver_track`](../app/bot/handlers.py#L222) already derive from
  `built.path.name` / metadata, so no handler change is needed beyond confirming
  the rename happens before the size check.
- Missing tokens degrade gracefully (e.g. no album → `Artist - Title`).

**Config (new).**

| Variable | Default | Notes |
| --- | --- | --- |
| `OUTPUT_FILENAME_TEMPLATE` | `{title} - {artist}` | Empty → keep current stem. |

**Edge cases / risks.**

- Two identical templates for different tracks is acceptable (single delivery);
  no dedupe needed now.
- Always keep the `.mp3` extension regardless of template.
- Sanitize before writing to avoid invalid paths on the host volume.

**Tests.** `tests/test_naming.py` (token substitution, sanitization, empty-token
fallback); extend `tests/test_pipeline.py` to assert the final filename.

---

## #12 — Health/status surface

**Goal.** Give operators a quick view of the bot's state and give Docker a real
liveness check.

**Design.**

- New `app/core/metrics.py`: lightweight in-memory counters (jobs started /
  succeeded / failed, per-stage durations, cache hits/misses) with a `snapshot()`
  and a `started_at` timestamp. Reused by #1 and #2.
- New `/status` command ([`handlers.py`](../app/bot/handlers.py#L99),
  registered in [`main.py`](../app/main.py#L28)), gated by `_is_authorized`:
  uptime, `yt-dlp` version (`yt_dlp.version.__version__`), `ffmpeg` version
  (cached at first call), queue depth, job counters, cache entry count and
  `DATA_DIR` disk usage.
- Docker liveness: a small `app/healthcheck.py` that calls Telegram `getMe` with
  the configured token (verifies token + connectivity) and exits non-zero on
  failure. Wire it via `HEALTHCHECK` in the
  [Dockerfile](../Dockerfile) and note it in
  [docker-compose.yml](../docker-compose.yml).
- Record a `started_at` when [`main()`](../app/main.py#L42) boots so uptime is
  accurate.

**Metric assessment (revisit before implementing).**

Not every counter above earns its place in a single-user bot. A blunt value
check, recorded here so the design can be trimmed later:

| Candidate metric | Worth it? | Why |
| --- | --- | --- |
| Failure count **per pipeline stage** + last error | **Yes** | The real pain: "3 of last 20 jobs died at download" tells you yt-dlp needs updating. |
| yt-dlp / ffmpeg versions | **Yes** | Not a metric, but the single most useful diagnostic — yt-dlp rots often. |
| Success/failure totals, uptime | Yes (cheap) | Baseline sanity. |
| `DATA_DIR` disk usage | Yes (cheap) | Cache + leftover work dirs can grow unbounded. |
| Last failure message + timestamp | Yes | Faster than grepping logs. |
| Per-stage **average** duration | Marginal | Averages hide the outliers that matter; better to log slow jobs. |
| Cache hits/misses | Later | Only meaningful once #1 exists. |
| Queue depth | Later | Only meaningful once #2 exists. |
| Prometheus/Grafana export, histograms, dashboards | **No** | Over-engineering for one user. |

Caveat: the counters described above are in-memory, so they reset on every
container restart — and this project restarts often. If history is wanted,
persist a small append-only record instead. Metrics are deferred for now.

**Config (new).** None required. Optional `HEALTHCHECK_TIMEOUT` for the script.

**Edge cases / risks.**

- `/status` must not leak the bot token; report only versions/counters.
- `ffmpeg -version` parsing is best-effort (report "unknown" on failure).
- The healthcheck relies on outbound network; a transient failure restarts the
  container — acceptable, but keep the timeout generous.

**Tests.** `tests/test_handlers.py` (`/status` formatting, authorization);
`tests/test_healthcheck.py` (success/failure exit codes with `getMe` mocked).

---

## Feature — YouTube-link fast path

> **Status:** implemented (branch `youtube-link-fast-path`).

**Goal.** When the input is a YouTube link, build the MP3 from that exact video
instead of searching YouTube and asking the user to pick a match. Previously the
link was resolved only for its title/artist and then discarded: the picker showed
search results, so the linked video could be replaced by a different one.

**Design.**

- [`resolve_youtube`](../app/core/resolver.py) already fills
  [`Track.source`](../app/core/models.py) (`Source.YOUTUBE`) and `source_url`.
- [`handle_message`](../app/bot/handlers.py) short-circuits when
  `track.source is Source.YOUTUBE and track.source_url`: it builds a
  [`Candidate`](../app/core/models.py) straight from the link and hands it to the
  job runner, skipping `build_query`/`search` and the inline keyboard.
- The search-and-pick flow is unchanged for plain text and Spotify links, which
  still need YouTube search to locate the audio.
- A YouTube track without a `source_url` (defensive) falls back to the normal
  search flow.

**Trade-off.** A failed direct build surfaces the existing `BUILD_FAILED_TEXT`;
there is no automatic fall back to the picker in this iteration — the linked
video is treated as the user's explicit choice.

**Tests.** `tests/test_handlers.py`: a YouTube link builds directly and never
calls `search`; a Spotify link and a plain name still search and offer
candidates; a YouTube track without a URL falls back to search.

---

## Cross-cutting summary

**New files:** `app/core/cache.py`, `app/core/progress.py`, `app/bot/jobs.py`,
`app/core/ratelimit.py`, `app/core/naming.py`, `app/core/metrics.py`,
`app/core/matching.py`, `app/healthcheck.py`, plus matching tests.

**Modified files:** `app/config.py`, `app/core/metadata.py`, `app/core/tagger.py`,
`app/core/pipeline.py`, `app/core/youtube.py`, `app/bot/handlers.py`,
`app/bot/keyboards.py`, `app/main.py`, `Dockerfile`, `docker-compose.yml`,
`.env.example`, `README.md`.

**New environment variables:** `CACHE_ENABLED`, `CACHE_TTL_DAYS`, `CACHE_DIR`,
`MAX_CONCURRENT_JOBS`, `PROGRESS_UPDATE_INTERVAL_SECONDS`,
`SELECTION_TTL_MINUTES`, `ENABLE_LYRICS`, `LRCLIB_TIMEOUT`,
`OUTPUT_FILENAME_TEMPLATE`, `ALLOWED_USER_IDS`, `ALLOWED_USERNAMES`,
`RATE_LIMIT_MAX_JOBS`, `RATE_LIMIT_WINDOW_SECONDS`.

All defaults preserve current behaviour, so no breaking changes to existing
deployments.

---

## Next round (backlog)

A second round, prompted by **`yt-dlp` breakage on the ODROID** (extraction rots
when YouTube changes) and by multi-user growth, plus two earlier ideas revived
from the first round (**#22** album/playlist batch mode and the ranking half of
**#24**). These nine workstreams are tracked as GitHub issues; this section is the
design sketch behind them. None is scheduled yet, and each keeps the same rules as
above: optional settings with safe defaults, `app/core` stays Telegram-free, and
everything ships with tests.

### Auto-update yt-dlp

**Goal.** Keep the downloader current without rebuilding the image for every
release.

**Design.**
- Treat the pinned `yt-dlp` in `requirements.txt` as a floor and update it on a
  schedule (a systemd timer on the ODROID, or a periodic `pip install -U yt-dlp`
  in the entrypoint) instead of shipping a new image each time.
- Add an admin `/reload` command that re-runs the update on demand and reports
  the resulting `yt_dlp.version.__version__`.
- Surface the running version through `/status` below.

**Config (new).** `YTDLP_AUTO_UPDATE` (`true`), `YTDLP_UPDATE_INTERVAL_HOURS`
(`24`).

**Edge cases / risks.** A bad release can break extraction — keep the previous
version and allow pinning back. Updates need network at run time.

**Tests.** `tests/test_ytdlp.py` (version parsing, update invocation with the
subprocess mocked); extend `tests/test_handlers.py` for the admin gate.

### Download fallback strategies

**Goal.** When the primary download fails or is blocked, try other routes before
giving up.

**Design.**
- Ordered chain: default extractor → alternate yt-dlp client
  (`--extractor-args youtube:player_client=...`) → metadata-only re-search that
  re-offers the picker.
- Optional external front-ends (Invidious/Piped) behind a flag, best-effort only.
- Classify failures (blocked / unavailable / geo / network) so the user gets a
  useful message and `/status` can show the last failure class.

**Config (new).** `DOWNLOAD_FALLBACKS` (`true`), `INVIDIOUS_BASE_URL` (empty).

**Edge cases / risks.** Fallbacks add latency — cap attempts and keep a total
timeout. Front-ends can be dead; never depend on them.

**Tests.** `tests/test_youtube.py` (chain order, each step mocked, final error
surfaced when all fail).

### Album / playlist batch mode

**Goal.** Turn a Spotify album or playlist link into several tracks in one request
(**#22**).

**Design.**
- Detect Spotify album/playlist URLs (the resolver regex already matches them) and
  enumerate the tracks through the album/playlist endpoints instead of building a
  single track.
- Reuse the existing queue: one job per track, serialized per user, so progress
  reporting and `/cancel` keep working.
- Delivery: a ZIP when the tracks came from one request (respecting the 50 MB
  Telegram cap per file) or sequential replies when the set is large — configurable.
- Reject over-long playlists *before* starting (see "Limits and abuse protection"
  in the README).

**Config (new).** `BATCH_MODE` (`true`), `BATCH_MAX_TRACKS` (`25`),
`BATCH_DELIVERY` (`zip`).

**Edge cases / risks.** A batch multiplies YouTube/`ffmpeg` load and the rate
limit — cap the track count, stream the ZIP, and clean up partial files on
failure. Deezer stays the source of truth for the track list, matching the
existing metadata path.

**Tests.** `tests/test_resolver.py` (album/playlist parsing) and
`tests/test_pipeline.py` (batch orchestration, cap enforcement, ZIP assembly),
with the network mocked.

### `/status` command

**Goal.** One command to answer "is it healthy and what version is it running?".

**Design.** Absorbs the `/status` part of **#12** (the Docker `HEALTHCHECK`
stays deferred). Reports uptime, `yt-dlp`/`ffmpeg` versions, queue depth, the
last failure class and timestamp, and `DATA_DIR` disk usage. Gated by
`_is_authorized`; the details view is admin-only (see roles below).

**Config (new).** None.

**Tests.** `tests/test_handlers.py` (formatting, authorization, no token leak).

### `/settings` command

**Goal.** Let each user (and the owner) adjust how tracks are built without
editing `.env`.

**Design.**
- Per-user preferences in `user_data` (later the structured store): output
  quality/format (MP3 320/128, FLAC, M4A), filename template, embed-lyrics
  on/off.
- `/settings` shows an inline keyboard of toggles; the pipeline reads the
  effective values (user override → global default).
- Owner-set defaults (env) remain the authoritative fallback.

**Config (new).** None required; the current settings become the fallback
values.

**Edge cases / risks.** Format/bitrate choices interact with `ffmpeg` and the
50 MB cap — validate before enqueueing.

**Tests.** Extend `tests/test_handlers.py` (preference round-trip, the pipeline
uses the override).

It also answers the per-user quality/format half of **#24** (MP3 320/128, FLAC or
M4A); the "prefer official audio" ranking is separate, below.

### Better candidate ranking

**Goal.** Make the top search result more often the right one (the ranking half of
**#24**).

**Design.**
- Score YouTube candidates by signals instead of order alone: channel hints
  ("official audio", a `- Topic` channel), view count and duration proximity to the
  metadata match.
- Keep the weights as module constants and the existing picker as the final
  fallback when scores tie.
- Pairs with the small local model (below) for tie-breaking when it is enabled.

**Config (new).** None (weights are module constants).

**Edge cases / risks.** Heuristics can regress a good default — keep the previous
ordering as a tie-breaker and make ranking strictly best-effort.

**Tests.** `tests/test_youtube.py` (ranking order over fixture candidates).

### Admin and user roles

> **Status:** implemented (branch `admin-roles`, issue **#46**).

**Goal.** Distinguish the owner from regular users so sensitive commands and
views are owner-only.

**Design.**
- Roles: `admin` (the owner id(s)) and `user`. Admins come from
  `ADMIN_USER_IDS`; everyone else on the allow-list is a `user`.
- An `@admin_only` guard (mirroring `_is_authorized`) gates admin commands:
  `/reload`, `/status` details and the dashboard link.
- Roles only *add* owner powers; regular users keep the current feature set.
- The guard's first consumer is the owner-only `/users` command (lists the
  configured admins and allow-lists); `/reload`, `/status` details and the
  dashboard link reuse the same decorator as they land.

**Config (new).** `ADMIN_USER_IDS` (empty → the allow-listed user is admin).

**Tests.** Extend `tests/test_handlers.py` (admin passes, user is refused, owner
fallback when unset).

### Admin dashboard (Streamlit)

**Goal.** A read-only web view for the owner: job history, status, counters and
the built library.

**Design.**
- A separate, admin-only Streamlit app (`app/web/dashboard.py`) reading the same
  data sources (metrics snapshot, structured job store, `DATA_DIR`) and never
  mutating build state.
- Bound to localhost and protected by a shared secret from `.env`; not exposed
  publicly by default.
- Runs outside the Telegram process, so a dashboard crash cannot stop the bot.

**Config (new).** `DASHBOARD_ENABLED` (`false`), `DASHBOARD_PORT` (`8501`),
`DASHBOARD_PASSWORD`.

**Edge cases / risks.** Any public exposure is a security hole — keep it off and
localhost-only by default.

**Tests.** `tests/test_dashboard.py` (data-shaping helpers and the auth gate,
with Streamlit itself mocked).

### Small local model for lightweight tasks

**Goal.** Handle "small issues" cheaply and offline: parse free-form requests,
break ties between candidates, suggest metadata fixes and triage failures.

**Design.**
- A small instruct model (e.g. a quantized 1–3B) behind a thin
  `app/core/llm.py` interface, so it stays optional and swappable.
- First uses: turn "the live version of X from 2019" into a structured query;
  choose the best candidate when scores tie; summarise the last failure for
  `/status`.
- Strictly best-effort: with no model, fall back to today's behaviour and never
  block a build.

**Config (new).** `LLM_ENABLED` (`false`), `LLM_MODEL`, `LLM_ENDPOINT`.

**Edge cases / risks.** A local model may not fit the 2 GB ODROID — prefer an
optional OpenAI-compatible endpoint, or keep it off on the board.

**Tests.** `tests/test_llm.py` (prompt shaping, disabled fallback), with the
model/endpoint mocked.
