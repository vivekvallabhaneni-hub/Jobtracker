"""Database engine and the per-request session.

One session per request: it commits when the endpoint returns normally and rolls back when it raises (the same
all-or-nothing behaviour as Spring's @Transactional on the service methods).
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_factory: sessionmaker[Session] | None = None


def engine():
    global _engine, _factory
    if _engine is None:
        # Serverless hosts (Vercel) run many small instances: keep each one's pool small there (DB_POOL_SIZE=2).
        _engine = create_engine(get_settings().db_url, pool_pre_ping=True,
                                pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
                                max_overflow=int(os.environ.get("DB_MAX_OVERFLOW", "10")),
                                connect_args={"options": "-c timezone=UTC"})
        _factory = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=True)
    return _engine


def reset_engine() -> None:
    """Tests: forget the engine so a changed DB_URL takes effect."""
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _factory = None


def new_session() -> Session:
    engine()
    assert _factory is not None
    return _factory()


@contextmanager
def session_scope() -> Iterator[Session]:
    """A unit of work outside a request (background jobs): commit on success, roll back on error."""
    db = new_session()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = new_session()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Endpoint parameter type: `db: DB`. scope="function" commits before the response is sent, so a client that calls the
# API again straight away always sees its own change (and a failed commit is reported instead of a false success).
from typing import Annotated  # noqa: E402

from fastapi import Depends  # noqa: E402

DB = Annotated[Session, Depends(get_db, scope="function")]
