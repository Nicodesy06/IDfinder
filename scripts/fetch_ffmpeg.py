"""Fetch a redistributable FFmpeg/FFprobe for the current OS into OUT_DIR (used by release CI).

Windows/Linux: BtbN FFmpeg-Builds *LGPL* static builds. macOS: not fetched automatically (no verified
LGPL arm64 static source chosen yet) -> the app uses a system FFmpeg (e.g. Homebrew) and shows setup
instructions if missing. See docs/KNOWN_LIMITATIONS.md. Licence of the exact build must be verified per release.
"""

import io
import platform
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
out = Path(sys.argv[1] if len(sys.argv) > 1 else "packaging/ffmpeg")
out.mkdir(parents=True, exist_ok=True)
system = platform.system()
if system == "Windows":
    name = "ffmpeg-master-latest-win64-lgpl.zip"
elif system == "Linux" and platform.machine() in ("x86_64", "AMD64"):
    name = "ffmpeg-master-latest-linux64-lgpl.tar.xz"
else:
    print(f"No automatic FFmpeg bundle for {system}/{platform.machine()}; relying on system FFmpeg.")
    sys.exit(0)
print("downloading", BASE + name)
data = urllib.request.urlopen(BASE + name, timeout=300).read()  # noqa: S310 - fixed https URL
wanted = {"ffmpeg", "ffprobe", "ffmpeg.exe", "ffprobe.exe", "LICENSE.txt"}
if name.endswith(".zip"):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for m in z.namelist():
            if Path(m).name in wanted:
                with z.open(m) as src, open(out / Path(m).name, "wb") as dst:
                    shutil.copyfileobj(src, dst)
else:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
        for m in t.getmembers():
            if Path(m.name).name in wanted and m.isfile():
                f = t.extractfile(m)
                (out / Path(m.name).name).write_bytes(f.read())
                (out / Path(m.name).name).chmod(0o755)
if (out / "LICENSE.txt").exists():
    (out / "LICENSE.txt").rename(out / "FFMPEG_LICENSE.txt")
print(sorted(p.name for p in out.iterdir()))
