# PROGRESS

_Last update: 2026-12-05 — session 1_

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
cd backend && uv run pytest -q && uv run ruff check app tests      # 22 passed
cd frontend && npm run build
cd backend && uv run python ../benchmarks/run_synthetic.py --sets 6 --out ../docs/TEST_RESULTS.md
cd backend && uv run pyinstaller ../packaging/djih-backend.spec --noconfirm --distpath ../packaging/out --workpath ../packaging/out/build
cd desktop && npx tauri build --bundles deb,appimage
```

## Last results
- pytest 22/22 pass; frontend build OK; Playwright smoke 0 console errors.
- Synthetic benchmark: fast P=1.000 R=0.714 · deep P=1.000 R=0.738 · hunter P=1.000 R=0.952 (0 FP).
- Linux sidecar + deb launched OK.

## Blockers / decisions
- No authorised free global recognition catalog: local library engine only; ShazamIO adapter opt-in/experimental, not installed.
- Local FFmpeg bundle download blocked in this environment (CI script prepared, unverified).
- GitHub API not accessible from session (action SHAs not pinned).

## Next tasks (in order)
1. Rekordbox XML / M3U / CSV library import (status Already owned / New discovery) + Pre-Pool.
2. Universal Playlist (internal, 10k items) + Smart Collections + Soundiiz/CSV export from playlists.
3. MusicBrainz metadata provider (1 req/s, cache, provenance) + catalog link builder (search links marked as such).
4. YouTube Data API provider: OAuth desktop PKCE loopback, keyring tokens, quota tracker, persistent playlist jobs.
5. Cross-set unknown clustering via local fingerprints of unknown regions.
6. Run CI on GitHub; Windows/macOS builds; installer tests.
