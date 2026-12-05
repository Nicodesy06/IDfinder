# Platform compatibility
States: compiled → launched → smoke-tested → fully verified.

| Target | Backend (PyInstaller) | Desktop bundle | State |
|---|---|---|---|
| Linux x86_64 (Ubuntu 24.04 container) | built, `--health`, serve, index, scan OK | `.deb` + `.AppImage` built; `.deb` installed & launched under Xvfb, backend started with token, UI rendered | **smoke-tested** (deb) / compiled (AppImage) |
| Windows x64 (GitHub windows-latest) | 38/38 tests pass; sidecar built, `--health` OK (Unicode path with spaces) | not built | **backend launched** (CI) |
| macOS arm64 (GitHub macos-latest) | 38/38 tests pass; sidecar built, `--health` OK (Unicode path with spaces) | not built | **backend launched** (CI) |

Linux builds in CI use ubuntu-22.04 for an older glibc baseline. WebKitGTK 4.1 required at runtime.
