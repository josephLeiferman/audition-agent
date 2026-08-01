"""Database engine, sessions, and scan locking."""

from __future__ import annotations

import os
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from audition_watcher.config import Settings, project_root
from audition_watcher.models import Base, ScanLockRecord

LOCK_NAME = "scan"


def resolve_database_url(settings: Settings | None = None) -> str:
    cfg = settings or Settings()
    url = cfg.database_url
    if url.startswith("sqlite:///"):
        relative = url.removeprefix("sqlite:///")
        if not relative.startswith("/"):
            abs_path = project_root() / relative
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{abs_path}"
    return url


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url or resolve_database_url()
    connect_args: dict = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(url, future=True, connect_args=connect_args)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: object, _connection_record: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def init_db(engine: Engine | None = None) -> Engine:
    """Ensure schema exists.

    Prefer Alembic migrations when available; fall back to metadata.create_all
    for ephemeral test databases.
    """
    eng = engine or create_db_engine()
    # For in-memory / test engines without alembic context, create directly.
    url = str(eng.url)
    if url.startswith("sqlite") and (":memory:" in url or "test" in url):
        Base.metadata.create_all(eng)
        return eng
    try:
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(alembic_ini_path()))
        cfg.set_main_option("sqlalchemy.url", resolve_database_url())
        command.upgrade(cfg, "head")
    except Exception:
        Base.metadata.create_all(eng)
        try:
            from alembic import command
            from alembic.config import Config

            cfg = Config(str(alembic_ini_path()))
            cfg.set_main_option("sqlalchemy.url", resolve_database_url())
            command.stamp(cfg, "head")
        except Exception:
            pass
    return eng


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    eng = engine or create_db_engine()
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class ScanLockError(RuntimeError):
    """Raised when another scan is already running."""


@contextmanager
def acquire_scan_lock(session: Session, owner: str | None = None) -> Iterator[None]:
    lock_owner = owner or f"{socket.gethostname()}:{os.getpid()}"
    existing = session.scalar(select(ScanLockRecord).where(ScanLockRecord.lock_name == LOCK_NAME))
    if existing is not None:
        msg = (
            f"Another scan is already active (owner={existing.owner}, "
            f"acquired_at={existing.acquired_at.isoformat()}). Exiting cleanly."
        )
        raise ScanLockError(msg)
    lock = ScanLockRecord(
        lock_name=LOCK_NAME,
        owner=lock_owner,
        acquired_at=datetime.now(UTC),
    )
    session.add(lock)
    session.commit()
    try:
        yield
    finally:
        session.execute(delete(ScanLockRecord).where(ScanLockRecord.lock_name == LOCK_NAME))
        session.commit()


def ensure_data_dirs() -> None:
    root = project_root()
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "artifacts").mkdir(parents=True, exist_ok=True)


def alembic_ini_path() -> Path:
    return project_root() / "alembic.ini"
