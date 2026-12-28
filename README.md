# listen-the-video

Telegram bot that takes a **song name** or a **YouTube/Spotify link**, searches for the track on YouTube, downloads the audio in a **selectable format (MP3 320/128 kbps, FLAC or M4A)**, attaches **metadata** (album, artist/band, date, cover art, genre, etc.), and returns the final file as a reply in the chat.

> **Experimental, personal-use** project. Not intended for commercial use.

---

## Legal Disclaimer

This project is developed **strictly for educational and technical experimentation purposes**.

- **YouTube**: downloading content from YouTube **violates its Terms of Service**. This project is neither affiliated with nor endorsed by YouTube/Google.
- **Spotify**: this bot **does not download audio from Spotify**. When it receives a Spotify link, that link is only used as a metadata reference to locate the track and obtain its audio from another source.
- **Copyright**: downloaded music is protected by copyright. **You are solely responsible** for how you use the generated files, including any distribution or reproduction.
- **Intended use**: local testing, learning, and strictly personal use. Commercial use is **not** allowed, nor is any exploitation to redistribute copyrighted content.

If you are a rights holder and want content or the project taken down, please open an issue.

---

## What It Does

Intended flow:

1. The user sends the bot a song name or a link (YouTube / Spotify; the `https://`
   scheme is optional, so `youtube.com/watch?v=...` works too).
2. The bot resolves the track identity (artist + title). If the typed order looks
   inverted ("Title - Artist"), it is corrected against MusicBrainz and Deezer
   before the metadata lookup.
3. If the input is ambiguous, the bot **shows options** for the user to pick from.
4. It searches for and downloads the best available audio on YouTube (`yt-dlp`),
   ranking the matches so official uploads ("Artist - Topic" channels, "Official
   Audio" titles) and popular videos tend to come first.
5. It converts the audio to your **chosen format** — MP3 320/128 kbps, FLAC, or
   M4A (`ffmpeg`).
6. It fetches metadata and cover art (MusicBrainz, Cover Art Archive, Deezer).
7. It writes the container's native tags — ID3 for MP3, Vorbis comments for FLAC,
   MP4 atoms for M4A — title, artist, album artist, track/disc number, album,
   composer, ISRC, year and genre — embeds the cover art and, when available,
   embeds plain lyrics from LRCLIB (`mutagen`).
8. It sends the audio file back to the user in the Telegram chat.

While a track is being prepared, a status message reports the current stage
(downloading, converting, tagging, uploading). Builds are queued: a global cap
bounds how many run at once and a user's own jobs run one after another.

A list of matches stays usable for `SELECTION_TTL_MINUTES` (default 10). The
buttons under it let you **show more** results or **cancel** the list, and the
`/cancel` command clears it from anywhere. The `/format` command opens buttons to
pick the output format for your next builds; the default is `OUTPUT_FORMAT`.
Lyrics are fetched unless `ENABLE_LYRICS` is set to `false`.

## Status

In development. It started as **personal use** (single user) and now supports
**several users** through an allow-list plus per-user rate limiting. Planned
follow-ups: song library, AI integration (natural-language parsing and
disambiguation), and automatic transcription/tagging.

---

## Stack

- **Language**: Python
- **Bot framework**: `python-telegram-bot`
- **Downloader**: `yt-dlp`
- **Conversion**: `ffmpeg`
- **ID3 tagging**: `mutagen`
- **Metadata**: MusicBrainz + Cover Art Archive + Deezer (all freely accessible, no API key)
- **Deployment**: Docker on WSL2 / OrbStack (Ubuntu)

## Requirements

- A Telegram bot token (via [@BotFather](https://t.me/BotFather)).
- `ffmpeg` available on the system (bundled in the Docker image).
- Docker (recommended) or Python 3.11+ installed locally.

## Deployment

### Docker (recommended on a capable host)

```bash
cp .env.example .env   # then set TELEGRAM_BOT_TOKEN
docker compose up -d --build
```

### Native (systemd)

For a low-RAM arm64 board such as the **ODROID-C2+** (2 GB), running the bot
directly under systemd avoids the Docker daemon's memory overhead. The bot uses
only ~50-100 MB at runtime; the heavy work is the on-device `pip` install and the
concurrent `yt-dlp`/`ffmpeg` jobs, so a single concurrent job is the safe default.

1. Install the system dependencies:

   ```bash
   sudo apt update && sudo apt install -y ffmpeg python3-venv git
   ```

2. Create a dedicated unprivileged user and clone the code:

   ```bash
   sudo useradd --system --create-home --shell /usr/sbin/nologin ltv
   sudo git clone https://github.com/elbercastillomesa/listen-the-video /opt/listen-the-video
   sudo chown -R ltv:ltv /opt/listen-the-video
   ```

3. Build the virtual environment and install dependencies:

   ```bash
   cd /opt/listen-the-video
   sudo -u ltv python3 -m venv .venv
   sudo -u ltv .venv/bin/pip install -r requirements.txt
   ```

4. Configure the bot:

   ```bash
   sudo -u ltv cp .env.example .env
   sudo -u ltv nano .env   # set TELEGRAM_BOT_TOKEN (and the allow-lists)
   sudo chmod 600 .env
   ```

   On a 2 GB board also set `MAX_CONCURRENT_JOBS=1` in `.env`.

5. Install and start the service:

   ```bash
   sudo cp deploy/listen-the-video.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now listen-the-video
   ```

6. Follow the logs:

   ```bash
   journalctl -u listen-the-video -f
   ```

The unit assumes the code lives in `/opt/listen-the-video` and runs as the `ltv`
user; edit [`deploy/listen-the-video.service`](deploy/listen-the-video.service) if
you install elsewhere.

**Keep `yt-dlp` fresh** — YouTube changes break extraction over time, so update it
periodically:

```bash
sudo -u ltv /opt/listen-the-video/.venv/bin/pip install -U yt-dlp
sudo systemctl restart listen-the-video
```

> **Note.** The code requires **Python 3.11+** (it uses `enum.StrEnum`). A distro
> release old enough to ship Python 3.10 or older (e.g. the default Python on
> Ubuntu 20.04) needs a newer interpreter from
> [deadsnakes](https://launchpad.net/~deadsnakes/+archive/ubuntu/ppa) or a source
> build before creating the venv.

## Testing

Tests live in `tests/` and run with pytest. Network calls are mocked, so the
suite is deterministic and runs offline.

| File | Covers |
| --- | --- |
| `tests/conftest.py` | Shared fixtures (`make_settings`). |
| `tests/test_config.py` | Environment loading, defaults, and validation errors. |
| `tests/test_ratelimit.py` | Per-user sliding-window rate limiter. |
| `tests/test_resolver.py` | Input detection and track resolution for plain text, YouTube, and Spotify. |
| `tests/test_matching.py` | Fuzzy artist/title identity resolution, including inverted input. |
| `tests/test_formats.py` | The output-format catalogue (ffmpeg args, extensions, labels) and token parsing. |
| `tests/test_ranking.py` | Candidate ranking by topic channel, official title and view count. |
| `tests/test_youtube.py` | YouTube search (incl. ranking and channel/view metadata) and audio download (yt-dlp mocked). |
| `tests/test_converter.py` | Audio conversion to each format with ffmpeg (subprocess mocked). |
| `tests/test_metadata.py` | Metadata lookup across MusicBrainz and Deezer (both mocked), incl. track numbering, album artist, composer, ISRC and LRCLIB lyrics. |
| `tests/test_tagger.py` | Tagging each container (ID3 for MP3, Vorbis for FLAC, MP4 atoms for M4A), incl. `TRCK`/`TPOS`/`TPE2`/`TCOM`/`TSRC`/`USLT`, genre normalization and cover art. |
| `tests/test_keyboards.py` | Candidate buttons, the Show more/Cancel actions, the format buttons, and callback parsing. |
| `tests/test_pipeline.py` | Download, convert and tag pipeline plus work-dir cleanup and progress reporting. |
| `tests/test_jobs.py` | Job runner: progress edits, per-user serialization, global concurrency cap, and delivery errors. |
| `tests/test_handlers.py` | Commands (incl. `/cancel` and `/format`), search, the YouTube-link fast path, result selection, selection TTL, "Show more", job dispatch, authorization, and the error handler. |

```bash
pip install -r requirements-dev.txt
pytest
```

Or inside the Docker image:

```bash
docker run --rm -v "$PWD:/src" -w /src listen-the-video:latest \
  sh -c "pip install -q -r requirements-dev.txt && pytest"
```

---

## Future Improvements

Ideas not yet scheduled. The first round (caching, job queue, selection state,
richer tags, filename scheme, health/status) is implemented, and a second round —
auto-updating `yt-dlp`, download fallbacks, album/playlist batch mode, `/status`,
`/settings`, admin/user roles, an admin Streamlit dashboard and an optional small
local model — is sketched in the "Next round (backlog)" section of
[docs/FEATURE_PLAN.md](docs/FEATURE_PLAN.md), one workstream per GitHub issue.

### Features

- **Album / playlist batch mode**: given a Spotify album or playlist link, resolve
  every track and deliver them as a ZIP (or sequentially), respecting the 50 MB
  Telegram upload cap per file. *(scheduled — see the backlog; #22)*
- **Selectable output quality and formats**: pick the container and bitrate with
  `/format` (MP3 320/128, FLAC, M4A), and rank YouTube candidates by
  "official audio / highest views" so the top match is more often correct.
  *(implemented; #24)*
- **Natural-language input**: parse free-form requests ("the live version of X
  from 2019") with an LLM to drive resolution and disambiguation, collapsing the
  manual pick-a-match flow into a single message.
- **Album/group inference**: use the LLM (or Deezer album data) to auto-fill
  album artist and sort order, especially useful for batch downloads.

### Multi-user and scale

- **Multi-user support**: an allow-list by Telegram user id (`ALLOWED_USER_IDS`,
  with the legacy single-id `ALLOWED_USER_ID` still read and merged) or by
  username (`ALLOWED_USERNAMES`, case-insensitive, leading `@` optional), plus a
  per-user sliding-window rate limit on builds (`RATE_LIMIT_MAX_JOBS` per
  `RATE_LIMIT_WINDOW_SECONDS`). Users without a public username can only be
  allowed by id; `/id` shows both. *(implemented)*
- **Handle binding and request/approval onboarding**: bind a username to its
  numeric id on first use so a later rename never locks anyone out, and let
  unknown users request access for the owner to approve — so nobody has to look
  up ids by hand.
- **Per-user dashboard**: a per-user view of their own built tracks, usage and
  remaining rate-limit headroom, surfaced through an inline `/me` (or a small
  web page) backed by the persistent library below.
- **Persistent library and history**: store built tracks per user to enable
  `/history`, `/redownload`, and de-duplication by returning a cached file.
- **Structured job storage**: move in-memory `user_data` state to a small SQLite
  store so in-flight selections survive restarts.

### Operations and robustness

- **Observability**: structured JSON logging with a job id threaded through
  resolver → search → pipeline, plus counters and per-stage timings.
- **Automatic yt-dlp updates**: `yt-dlp` requires frequent updates; run a
  scheduled update (or an admin `/reload`) so extraction does not quietly rot.
  *(scheduled — see the backlog)*
- **Limits and abuse protection**: per-user daily quota, rejection of over-long
  tracks/playlists *before* download, and a pre-conversion size check when a
  track would exceed the Telegram cap.
