# Architecture
```
frontend (React/Vite/Tailwind) ──HTTP/SSE──> backend (FastAPI, /api/v1) ──> SQLite (WAL, Alembic)
                                               │  worker thread (lease/heartbeat) ──> ScanEngine
                                               │       planner → window → cache → provider → evidence → fusion
desktop (Tauri 2) spawns PyInstaller backend on a random loopback port + session token, opens the same UI.
```
- `app/audio`: FFmpeg discovery/probe, windowed decode (`-ss` + pipe, never whole set in RAM), peaks, transforms.
- `app/recognition`: provider contract (`base.py`), local landmark fingerprint (`fingerprint.py`, `local_provider.py`),
  ShazamIO adapter (experimental), `planner.py` (coarse/gap/boundary/recovery/extend/recheck), `fusion.py` (pure).
- `app/workers`: `scan_engine.py` (resumable pass state machine, cache keyed by
  `(asset_sha, start, dur, transform, provider, provider_version, pipeline_version)`), `runner.py` (job claiming).
- `app/library`: indexer (user files → fingerprint index + recordings), exports, recordings dedupe.
- Fusion → `TrackOccurrence` (auto rows updated in place, manual rows untouched) + `UnknownRegion`.
- Local provider version embeds the index generation, so stale NO_MATCH cache entries are ignored after indexing.
- Confidence is rule-based and explained; no numeric probabilities. Coverage counts only Confirmed/Likely/Manual.
