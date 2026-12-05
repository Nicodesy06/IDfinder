# PyInstaller spec for the DJ ID Hunter backend sidecar (onedir: robust with native libs).
# Build natively on each OS (PyInstaller does not cross-compile):
#   cd backend && uv run pyinstaller ../packaging/djih-backend.spec --noconfirm --distpath ../packaging/out
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules, collect_data_files

ROOT = Path(SPECPATH).parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend" / "dist"

datas = [(str(BACKEND / "app" / "db" / "migrations"), "app/db/migrations")]
if FRONTEND.is_dir():
    datas.append((str(FRONTEND), "frontend/dist"))
datas += collect_data_files("alembic")
datas += collect_data_files("certifi")  # CA bundle: python.org Python on macOS has none inside the app

binaries = []
# Optional bundled FFmpeg: put ffmpeg/ffprobe executables in packaging/ffmpeg/<platform>/
ff = ROOT / "packaging" / "ffmpeg"
if ff.is_dir():
    for f in ff.iterdir():
        if f.is_file():
            binaries.append((str(f), "bin"))

hidden = collect_submodules("app") + collect_submodules("uvicorn") + ["sqlalchemy.dialects.sqlite"]
# Experimental ShazamIO provider: shipped but disabled until the user opts in (Settings).
for pkg in ("shazamio", "shazamio_core"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden += h

a = Analysis([str(BACKEND / "app" / "__main__.py")], pathex=[str(BACKEND)], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "pytest", "IPython"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="djih-backend", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="djih-backend")
