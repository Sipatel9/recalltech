"""Shared setup for the RecallTech test suite.

The tests run against a real, throwaway PostgreSQL database that has the
same tables and rules as production (tests/schema.sql) and fictional
records (tests/seed.sql). Every test starts from a fresh copy.

Safety: the schema file drops everything first, so the tests refuse to
run unless the database name contains "test". Your real database is never
touched.

Run (from the backend folder):
    PGHOST=localhost PGUSER=postgres PGPASSWORD=postgres PGDATABASE=recalltech_test pytest
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
BACKEND = TESTS.parent
sys.path.insert(0, str(BACKEND))

# Invoice seller details used by the invoice tests (fictional).
os.environ.setdefault("INVOICE_SELLER_NAME", "Test Electronics Ltd")
os.environ.setdefault("INVOICE_SELLER_ADDRESS", "1 Example Street, Bolton")


def _database_is_safe() -> bool:
    return "test" in (os.environ.get("PGDATABASE") or "").lower()


@pytest.fixture(autouse=True)
def fresh_database():
    """Rebuild the test database before every test."""
    if not _database_is_safe():
        pytest.skip('Set PGDATABASE to a database whose name contains "test" (e.g. recalltech_test).')
    from db import get_connection

    script = (TESTS / "schema.sql").read_text(encoding="utf-8") + "\n" + (TESTS / "seed.sql").read_text(encoding="utf-8")
    with get_connection() as conn:
        conn.execute(script)
        conn.commit()
    yield


def sql_value(query: str, params: tuple = ()):
    """First column of the first row of a query (small helper for checks)."""
    from db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            row = cur.fetchone()
    return None if row is None else row[0]


def run_sql(query: str, params: tuple = ()):
    from db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
        conn.commit()


def read_streaming_body(response) -> bytes:
    """Collect the bytes of a FastAPI StreamingResponse (the invoice PDF)."""
    async def collect():
        chunks = []
        async for chunk in response.body_iterator:
            chunks.append(chunk.encode() if isinstance(chunk, str) else chunk)
        return b"".join(chunks)

    return asyncio.run(collect())
