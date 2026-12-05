# DJ ID Hunter

Free, open-source tool to identify tracks in DJ sets, organise your digging and build playlists.
Runs locally (desktop app, or a personal server you open from any browser incl. iPhone/iPad).

> **Status: pre-release (0.1.0, not stable).** The local recognition engine, scan pipeline, results UI,
> corrections, Unknown ID Library and exports work and are tested. See [PROGRESS.md](PROGRESS.md) and
> [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) before relying on it.

## What it does today
- Import DJ sets (MP3, WAV, FLAC, M4A, AAC, AIFF, OGG, OPUS) — drag & drop or file picker.
- **Local fingerprint engine**: index your own music folder; the set is scanned against it
  (Fast / Deep / Hunter modes: adaptive gap scan, transition refine, pitch/tempo recovery ±2–8 %).
- Tracklist with timestamps, explainable confidence (Confirmed / Likely / Possible / Conflict / Unknown / Manual)
  and the evidence windows behind every ID. **Unknown is preferred to a false positive.**
- Player with precomputed waveform, HTTP-Range streaming, click-to-seek, loop, speed.
- Manual corrections (confirm / edit / reject / add) that are never overwritten by rescans.
- Unknown ID Library (notes, watchlist with scheduled rescans, favourites, targeted rescans, cross-set repeat clustering), Global Discovery Library.
- Universal Playlists + Smart Collections, Rekordbox XML / M3U / CSV import, Pre-Pool, opt-in MusicBrainz enrichment.
- Push to YouTube via the official Data API with your own OAuth client (private by default, quota-aware, resumable).
- Exports: TXT, YouTube timestamps, CSV (formula-safe), JSON, Markdown, CUE, M3U8 (files you own), Soundiiz TXT (200-track blocks).
- Persistent, resumable jobs (pause / resume / cancel, restart-safe).

## What it does NOT do
- It does **not** recognise tracks you do not have in your library unless an external provider is enabled.
  No free, authorised *global* recognition catalog is bundled. ShazamIO support exists as an
  **experimental, opt-in** adapter (unofficial endpoint, no authorisation guaranteed) and is off by default.
- It does not download audio from YouTube/SoundCloud. Links are saved as sources; you attach a file you obtained legitimately.
- No bypass of quotas, CAPTCHAs, DRM or rate limits. No paid APIs, no AI services at runtime.

## Download
Installers will be published as GitHub Releases (Windows x64, macOS Apple Silicon, Linux x86_64 AppImage/DEB)
once validated. Until then build from source (below).

## Run from source
Requirements: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22, FFmpeg.
```bash
cd frontend && npm ci && npm run build && cd ..
cd backend && uv sync
uv run dj-id-hunter index ~/Music/DJ          # build your local fingerprint catalog
uv run dj-id-hunter serve                      # open http://127.0.0.1:8765
# or headless:
uv run dj-id-hunter scan "my set.mp3" --mode deep --format txt
```
Personal server on your LAN (e.g. Mac mini → iPad): `DJIH_HOST=0.0.0.0 DJIH_AUTH_TOKEN=<long-random> uv run dj-id-hunter serve`
and open `http://<server>:8765/?token=<token>`. Use HTTPS/VPN for remote access.

## Docs
[Quickstart](docs/QUICKSTART.md) · [Architecture](docs/ARCHITECTURE.md) · [Provider limitations](docs/PROVIDER_LIMITATIONS.md) ·
[Platform compatibility](docs/PLATFORM_COMPATIBILITY.md) · [Build & release](docs/BUILD_RELEASE.md) ·
[Test results](docs/TEST_RESULTS.md) · [Security](SECURITY.md) · [Third-party licences](THIRD_PARTY_LICENSES.md)

Licence: MIT.
