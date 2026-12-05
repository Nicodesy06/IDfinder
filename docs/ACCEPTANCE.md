# Acceptance checklist
Legend: [x] done + tested · [~] partial · [ ] not started. Evidence in docs/TEST_RESULTS.md.

## 1 Foundation + vertical slice
- [x] Python 3.12 / uv / lockfile, SQLite WAL, Alembic migrations (programmatic upgrade on start)
- [x] FFmpeg discovery (env, bundled, PATH), probe, windowed decode, streaming decode
- [x] Upload + CLI import, SHA-256 dedupe, originals untouched (copy or reference)
- [x] Provider contract; local landmark engine; scan; JSON/TXT persisted; pytest with synthetic fixtures
- [x] Packaging smoke: PyInstaller sidecar `--health` (Linux)
## 2 Recognition core
- [x] Planner (coarse/gap/boundary), evidence fusion, unknown regions, pause/resume/cancel, cache, restart-safe jobs
- [x] Baseline (fast) vs adaptive (deep/hunter) on same fixtures (benchmarks/run_synthetic.py)
- [x] Minimal UI: upload, progress, results, playback (waveform + Range)
## 3 Hunter
- [x] Selective pitch/tempo recovery + extend pass; channel transforms (mid/side)
- [~] Unknown Library (notes/watchlist/favourite/status/targeted rescan) — cross-set clustering done (hint only)
- [x] Manual corrections preserved across rescans
- [x] Cross-set index / unknown clustering · [ ] scheduled watchlist rescans · [ ] Panako (optional) · [ ] stems (optional)
## 4 Digging
- [~] Global Discovery Library (plays, distinct DJs, owned vs new) · [ ] MusicBrainz metadata · [ ] version resolver
- [x] Rekordbox XML / M3U / CSV import · [x] Pre-Pool · [x] exports TXT/CSV/JSON/MD/CUE/M3U8/YouTube
## 5 Playlist
- [x] Soundiiz TXT (≤200 per block) · [x] Universal Playlist (10k) · [x] Smart Collections · [x] YouTube OAuth (PKCE loopback, user's own client, keyring) + quota buckets + resumable push jobs with remote verification (tested with fake transport; not run against live Google)
## 6 Professional UI + server
- [~] Screens: dashboard, new scan, queue, sets, set detail, tracks, unknowns, library, settings/diagnostics
- [x] Token auth for LAN, loopback default, CORS restricted, security headers · [x] backup API
- [ ] Playlist Builder / Smart Collections / Favorites screens · [ ] restore flow · [ ] accessibility audit
## 7 Packaging / release
- [x] Linux deb + AppImage built; deb launched (Xvfb), backend auto-start with token, orphan watchdog
- [~] CI + release workflows written (not yet run on GitHub) · [ ] Windows/macOS builds · [ ] signed/updater
