from __future__ import annotations

import os
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent


def connect() -> psycopg.Connection:
    """Connect using the standard libpq env vars (PGHOST, PGUSER, PGPASSWORD,
    PGDATABASE, PGSSLMODE), the same ones dbt's profile reads."""
    missing = [v for v in ("PGHOST", "PGUSER", "PGDATABASE") if not os.environ.get(v)]
    if missing:
        raise RuntimeError(f"Set {', '.join(missing)} (see .env.example)")
    return psycopg.connect("")


def init_schema(conn: psycopg.Connection) -> None:
    for f in sorted((ROOT / "sql").glob("*.sql")):
        conn.execute(f.read_text())
    conn.commit()
