#!/usr/bin/env bash
# Build a redistributable LGPL FFmpeg/FFprobe for macOS (arm64) from the official source tag.
# No --enable-gpl / --enable-nonfree; only system frameworks/libs are linked (zlib), no Homebrew dylibs.
# Usage: scripts/build_ffmpeg_macos.sh OUT_DIR
set -euo pipefail
VERSION="n7.1.1"
OUT="$(cd "$(dirname "${1:-packaging/ffmpeg}")" && pwd)/$(basename "${1:-packaging/ffmpeg}")"
mkdir -p "$OUT"
WORK="$(mktemp -d)"
git clone --quiet --depth 1 --branch "$VERSION" https://github.com/FFmpeg/FFmpeg.git "$WORK/src"
cd "$WORK/src"
CONF=(--prefix="$WORK/inst" --enable-static --disable-shared --disable-doc --disable-ffplay
      --disable-network --disable-autodetect --disable-avdevice --enable-zlib
      --extra-cflags=-mmacosx-version-min=12.0 --extra-ldflags=-mmacosx-version-min=12.0)
./configure "${CONF[@]}"
make -j"$(sysctl -n hw.ncpu)"
cp ffmpeg ffprobe "$OUT/"
cp LICENSE.md "$OUT/FFMPEG_LICENSE.txt"
cp COPYING.LGPLv2.1 "$OUT/FFMPEG_COPYING.LGPLv2.1.txt"
{
  echo "FFmpeg $VERSION, LGPL build. Source: https://github.com/FFmpeg/FFmpeg/tree/$VERSION"
  echo "configure ${CONF[*]}"
} > "$OUT/FFMPEG_BUILD.txt"
"$OUT/ffmpeg" -hide_banner -version | head -1
if "$OUT/ffmpeg" -hide_banner -buildconf | grep -q -- "--enable-gpl"; then echo "GPL build detected" >&2; exit 1; fi
# must not depend on non-system dylibs (would break on users' Macs)
if otool -L "$OUT/ffmpeg" "$OUT/ffprobe" | tail -n +2 | grep -vE "^\S|/usr/lib/|/System/Library/"; then
  echo "unexpected dylib dependency" >&2; exit 1
fi
rm -rf "$WORK"
