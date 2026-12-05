from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_engines: dict[str, Engine] = {}
_makers: dict[str, sessionmaker[Session]] = {}


def _on_connect(dbapi_conn: sqlite3.Connection, _rec: object) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=10000")
    cur.close()


def get_engine(url: str) -> Engine:
    if url not in _engines:
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
        event.listen(eng, "connect", _on_connect)
        _engines[url] = eng
        _makers[url] = sessionmaker(eng, expire_on_commit=False)
    return _engines[url]


def get_sessionmaker(url: str) -> sessionmaker[Session]:
    get_engine(url)
    return _makers[url]


@contextmanager
def session_scope(url: str) -> Iterator[Session]:
    s = get_sessionmaker(url)()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def dispose_all() -> None:
    for e in _engines.values():
        e.dispose()
    _engines.clear()
    _makers.clear()


def migrate(url: str) -> None:
    """Run Alembic migrations to head (programmatic; works when frozen)."""
    from alembic import command
    from alembic.config import Config

    here = Path(__file__).resolve().parent
    cfg = Config()
    cfg.set_main_option("script_location", str(here / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")


def backup_sqlite(db_path: Path, dest: Path) -> Path:
    """Consistent online backup through the SQLite backup API."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(db_path))
    try:
        dst = sqlite3.connect(str(dest))
        with dst:
            src.backup(dst)
        dst.close()
    finally:
        src.close()
    return dest
