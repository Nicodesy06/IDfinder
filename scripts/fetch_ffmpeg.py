"""Fetch a redistributable FFmpeg/FFprobe for the current OS into OUT_DIR (used by release CI).

Windows/Linux: FFmpeg-Builds (formerly BtbN) *LGPL* static builds. macOS: built from the official source tag by
scripts/build_ffmpeg_macos.sh (LGPL, no Homebrew dylibs). See docs/KNOWN_LIMITATIONS.md. Licence of the exact build must be verified per release.
"""

import io
import json
import os
import platform
import re
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds/releases?per_page=10"
out = Path(sys.argv[1] if len(sys.argv) > 1 else "packaging/ffmpeg")
out.mkdir(parents=True, exist_ok=True)
system = platform.system()
if system == "Windows":
    plat, ext = "win64", ".zip"
elif system == "Linux" and platform.machine() in ("x86_64", "AMD64"):
    plat, ext = "linux64", ".tar.xz"
else:
    print(f"No automatic FFmpeg bundle for {system}/{platform.machine()}; relying on system FFmpeg.")
    sys.exit(0)
# Prefer the stable 7.1 branch (same as the macOS build), LGPL, static; fall back to master. The "latest"
# release is re-created daily, so assets are looked up through the API instead of a fixed URL.
PATTERNS = [re.compile(rf"^ffmpeg-n7\.1[\w.-]*-{plat}-lgpl-7\.1{re.escape(ext)}$"),
            re.compile(rf"^ffmpeg-master-latest-{plat}-lgpl{re.escape(ext)}$")]


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "djih-build"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and url.startswith("https://api.github.com/"):
        req.add_header("Authorization", f"Bearer {tok}")
    return urllib.request.urlopen(req, timeout=timeout).read()  # noqa: S310 - fixed https hosts


def _find_asset() -> tuple[str, str]:
    releases = json.loads(_get(API))
    seen: list[str] = []
    for pat in PATTERNS:
        for rel in releases:
            for a in rel.get("assets", []):
                seen.append(a["name"])
                if pat.match(a["name"]):
                    return a["name"], a["browser_download_url"]
    raise SystemExit("no matching FFmpeg asset; available: " + ", ".join(sorted(set(seen))[:40]))


data = b""
for attempt in range(1, 5):
    try:
        name, url = _find_asset()
        print("downloading", url)
        data = _get(url, timeout=600)
        break
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"attempt {attempt} failed: {e}")
        if attempt == 4:
            raise
        time.sleep(20 * attempt)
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
