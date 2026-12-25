"""Applies migrations/V<n>__<name>.sql in order, once each (what Flyway did for the Java backend).

Works on a database Flyway already set up: versions recorded in flyway_schema_history count as applied, so switching
backends never re-runs a migration. New migrations go in migrations/ with the next version number.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

log = logging.getLogger("app.migrate")
MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
_NAME = re.compile(r"V(\d+)__(.+)\.sql$")


def _files() -> list[tuple[int, str, Path]]:
    out = []
    for p in MIGRATIONS.glob("V*__*.sql"):
        m = _NAME.match(p.name)
        if m:
            out.append((int(m.group(1)), m.group(2).replace("_", " "), p))
    return sorted(out)


def migrate(engine: Engine) -> list[int]:
    applied_now: list[int] = []
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(724119)"))  # one migrating process at a time
        conn.execute(text("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version INT PRIMARY KEY, description VARCHAR(200) NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"""))
        done = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations"))}
        has_flyway = conn.execute(text("SELECT to_regclass('flyway_schema_history') IS NOT NULL")).scalar()
        if has_flyway:
            for (v,) in conn.execute(text("SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL")):
                if int(v) not in done:
                    conn.execute(text("INSERT INTO schema_migrations (version, description) VALUES (:v, 'applied by Flyway')"), {"v": int(v)})
                    done.add(int(v))
        for version, description, path in _files():
            if version in done:
                continue
            log.info("Migrating schema to version %s - %s", version, description)
            conn.exec_driver_sql(path.read_text(encoding="utf-8"))
            conn.execute(text("INSERT INTO schema_migrations (version, description) VALUES (:v, :d)"), {"v": version, "d": description})
            applied_now.append(version)
    return applied_now
