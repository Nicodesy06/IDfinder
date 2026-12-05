"""Command line entry point (also the PyInstaller sidecar entry)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path


def _ctx():
    from app.core.context import AppContext

    return AppContext()


def cmd_health(_a) -> int:
    from app import __version__
    from app.audio.ffmpeg import tool_version

    info = {"ok": True, "version": __version__, "python": sys.version.split()[0],
            "ffmpeg": tool_version("ffmpeg"), "ffprobe": tool_version("ffprobe")}
    from app.recognition.shazam_provider import ShazamIOProvider
    info["shazamio"] = ShazamIOProvider.available()[1]  # optional, opt-in provider; not required
    from app.core.tls import ca_count, ensure_ca_bundle
    info["tls_ca_source"] = ensure_ca_bundle()
    info["tls_ca_certs"] = ca_count()
    if info["tls_ca_certs"] == 0:
        info["ok"] = False  # HTTPS providers (ShazamIO, MusicBrainz, YouTube) would all fail
    if any(str(info[t]).startswith("unavailable") for t in ("ffmpeg", "ffprobe")):
        info["ok"] = False  # the app cannot decode audio without them
    try:
        import numpy  # noqa: F401
        import scipy  # noqa: F401
    except ImportError as e:  # pragma: no cover
        info.update(ok=False, error=str(e))
    print(json.dumps(info))
    return 0 if info["ok"] else 1


def cmd_serve(a) -> int:
    import os

    import uvicorn

    from app.api.main import create_app
    from app.core.config import reset_settings_cache

    if a.host:
        os.environ["DJIH_HOST"] = a.host
    if a.port:
        os.environ["DJIH_PORT"] = str(a.port)
    if a.no_worker:
        os.environ["DJIH_RUN_WORKER"] = "0"
    reset_settings_cache()
    ctx = _ctx()
    host = ctx.settings.host
    loopback = host in ("127.0.0.1", "localhost", "::1")
    if not loopback and not ctx.settings.auth_token:
        print("Refusing to listen on a non-loopback address without DJIH_AUTH_TOKEN.", file=sys.stderr)
        return 2
    port = ctx.settings.port
    if a.port == 0:
        import socket

        with socket.socket() as sk:
            sk.bind((host, 0))
            port = sk.getsockname()[1]
    from app.core.watchdog import start_parent_watchdog

    start_parent_watchdog()
    print(json.dumps({"event": "listening", "host": host, "port": port}), flush=True)
    uvicorn.run(create_app(ctx), host=host, port=port, log_level="warning")
    return 0


def cmd_worker(_a) -> int:
    import time

    from app.workers.runner import Worker

    w = Worker(_ctx())
    w.start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        w.stop()
    return 0


def cmd_index(a) -> int:
    from app.library.indexer import index_files

    rep = index_files(_ctx(), a.paths, progress=lambda i, f: print(f"[{i + 1}] {f.name}", file=sys.stderr))
    print(json.dumps({"added": rep.added, "skipped": rep.skipped, "failed": rep.failed, "errors": rep.errors}))
    return 0 if rep.failed == 0 else 1


def cmd_scan(a) -> int:
    from app.core.ingest import import_file
    from app.db.models import ScanJob
    from app.library.export import export_set
    from app.workers.scan_engine import ScanEngine, create_job

    ctx = _ctx()
    set_id = import_file(ctx, a.file, copy=not a.reference, title=a.title, dj=a.dj)
    job_id = create_job(ctx, set_id, a.mode)
    status = asyncio.run(ScanEngine(ctx).run_job(job_id))
    with ctx.session() as s:
        content, _, _ = export_set(s, set_id, a.format)
        counters = s.get(ScanJob, job_id).counters
    if a.out:
        Path(a.out).write_text(content, encoding="utf-8")
    else:
        print(content)
    print(json.dumps({"status": status, "set_id": set_id, "job_id": job_id,
                      "counters": {k: v for k, v in counters.items() if not k.startswith("tries_")}}), file=sys.stderr)
    return 0 if status == "completed" else 1


def cmd_export(a) -> int:
    from app.library.export import export_set

    ctx = _ctx()
    with ctx.session() as s:
        content, _, _ = export_set(s, a.set_id, a.format)
    print(content)
    return 0


def cmd_backup(a) -> int:
    from datetime import UTC, datetime

    from app.db.session import backup_sqlite

    ctx = _ctx()
    dest = Path(a.dest) if a.dest else ctx.settings.backups_dir / f"djih-{datetime.now(UTC):%Y%m%d-%H%M%S}.sqlite3"
    print(backup_sqlite(ctx.settings.db_path, dest))
    return 0


def main(argv: list[str] | None = None) -> int:
    import os

    os.environ.setdefault("OTEL_SDK_DISABLED", "true")  # no telemetry, ever (defence in depth)
    from app.core.tls import ensure_ca_bundle

    ensure_ca_bundle()  # macOS installer: python.org Python has no CA file inside the app bundle
    argv = sys.argv[1:] if argv is None else argv
    if "--health" in argv:
        return cmd_health(None)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="dj-id-hunter", description="Identify tracks in DJ sets")
    sub = p.add_subparsers(dest="cmd")
    sp = sub.add_parser("serve", help="run API + UI + worker")
    sp.add_argument("--host")
    sp.add_argument("--port", type=int)
    sp.add_argument("--no-worker", action="store_true")
    sp.set_defaults(fn=cmd_serve)
    sub.add_parser("worker", help="run standalone worker").set_defaults(fn=cmd_worker)
    sp = sub.add_parser("index", help="index your music folder(s) into the local fingerprint catalog")
    sp.add_argument("paths", nargs="+")
    sp.set_defaults(fn=cmd_index)
    sp = sub.add_parser("scan", help="import a set file and scan it")
    sp.add_argument("file")
    sp.add_argument("--mode", choices=["fast", "deep", "hunter"], default="deep")
    sp.add_argument("--format", default="txt")
    sp.add_argument("--out")
    sp.add_argument("--title")
    sp.add_argument("--dj")
    sp.add_argument("--reference", action="store_true", help="reference the file instead of copying it")
    sp.set_defaults(fn=cmd_scan)
    sp = sub.add_parser("export")
    sp.add_argument("set_id")
    sp.add_argument("--format", default="txt")
    sp.set_defaults(fn=cmd_export)
    sp = sub.add_parser("backup")
    sp.add_argument("--dest")
    sp.set_defaults(fn=cmd_backup)
    sub.add_parser("health").set_defaults(fn=cmd_health)
    a = p.parse_args(argv)
    if not getattr(a, "fn", None):
        a = p.parse_args(["serve"])
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
