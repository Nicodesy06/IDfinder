# PROGRESS

_Last update: 2026-12-05 — session 2_

## State
Increments 1–2 done and tested; parts of 3, 4, 5, 6, 7 done (see docs/ACCEPTANCE.md).
Working local pipeline: index library → import set → Fast/Deep/Hunter scan → tracklist with evidence → UI/exports.

## Layout
- `backend/app` — api, audio, core, db (models + migrations), library, metadata, recognition, workers; `backend/tests`
- `frontend/` — React/Vite/Tailwind UI (served by backend from `frontend/dist`)
- `desktop/` — Tauri 2 shell; `packaging/djih-backend.spec` PyInstaller onedir
- `benchmarks/run_synthetic.py`, `scripts/make_demo_fixtures.py`, `scripts/fetch_ffmpeg.py`, `.github/workflows/`

## Commands
```
cd backend && uv run pytest -q && uv run ruff check app tests      # 38 passed
cd frontend && npm run build
cd backend && uv run python ../benchmarks/run_synthetic.py --sets 6 --out ../docs/TEST_RESULTS.md
cd backend && uv run pyinstaller ../packaging/djih-backend.spec --noconfirm --distpath ../packaging/out --workpath ../packaging/out/build
cd desktop && npx tauri build --bundles deb,appimage
```

## Last results
- pytest 38/38 pass; ruff clean; frontend build OK; Playwright smoke (incl. Settings → Connected accounts, Push to YouTube) 0 errors.
- Synthetic benchmark: fast P=1.000 R=0.714 · deep P=1.000 R=0.738 · hunter P=1.000 R=0.952 (0 FP).
- Linux sidecar + deb launched OK.
- GitHub CI (run 47475684819): backend tests + PyInstaller sidecar `--health` pass on Ubuntu, Windows, macOS; frontend build pass. Windows exposed a leaked mkstemp fd in upload (fixed).
- Release build (run 47477412267, artifacts only, no release): Linux deb+AppImage, Windows NSIS+MSI, macOS app+dmg all built with bundled sidecar; SHA256SUMS per OS.
- Release build run 47534372878: all OS OK; ShazamIO bundled (opt-in); macOS bundles LGPL FFmpeg n7.1.1 built from source, ad-hoc signed, backend --health OK in a clean env (no system FFmpeg).

## Blockers / decisions
- No authorised free global recognition catalog: local library engine only; ShazamIO adapter bundled in installers (user request), experimental, disabled until opt-in.
- Local FFmpeg bundle download blocked in this environment (CI script prepared, unverified).
- Action SHAs not pinned (session GitHub scope is this repo only).

## Done this session
- Library import (Rekordbox XML/M3U/CSV), Pre-Pool, Universal Playlists + Smart Collections, MusicBrainz enrichment, catalog links.
- YouTube Data API destination: OAuth PKCE loopback with user's own client, keyring secrets, quota buckets (PT reset), resolver + catalog mappings, persistent push jobs (pause on quota/auth, remote verify of uncertain inserts), UI in Settings + PlaylistDetail.
- Cross-set unknown clustering (Unknowns → Find repeats): 90 s mid-region fingerprints, library-matched 10 s chunks subtracted, strong alignment links + union-find; hint only.
- Scheduled watchlist rescans (worker every 15 min; due on index generation change or interval, default 168 h; no duplicates while a job is pending); Settings card + Run now.

## Next tasks (in order)
1. Launch-test the CI-built Windows/macOS installers (needs a real Windows/macOS machine); tag + draft release only with user approval.
2. Optional: AcoustID, Panako, stems.
