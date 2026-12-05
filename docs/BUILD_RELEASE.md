# Build & release
```bash
cd frontend && npm ci && npm run build
cd ../backend && uv sync && uv run pyinstaller ../packaging/djih-backend.spec --noconfirm --distpath ../packaging/out --workpath ../packaging/out/build
../packaging/out/djih-backend/djih-backend --health
cd ../desktop && npm ci && npx tauri build --bundles deb,appimage   # Windows: nsis,msi · macOS: app,dmg
```
- Onedir PyInstaller bundle is shipped as a Tauri *resource* (`djih-backend/`), started by `desktop/src-tauri/src/lib.rs` with
  `DJIH_PORT`, `DJIH_AUTH_TOKEN` (random per session) and `DJIH_PARENT_PID` (backend exits if the shell dies).
- Optional bundled FFmpeg: place executables in `packaging/ffmpeg/` before PyInstaller (CI: `scripts/fetch_ffmpeg.py`).
- CI: `.github/workflows/ci.yml` (lint/tests/frontend), `release.yml` (native matrix, SHA256SUMS, **draft** release on `v*` tags).
- Release gates: pin actions to commit SHAs, SBOM, third-party notices for the exact FFmpeg build, install/uninstall tests per OS.
- Publishing a release requires explicit authorisation.
