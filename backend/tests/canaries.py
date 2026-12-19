"""Where a canary of a user's key must never show (adr/0034 §5.5, T7; M5-45 plan §7), for M5-45 to M5-48.

A canary counts as found in its own spelling and in every spelling a leak could take on the way: upper and lower
case, UTF-8 as hex (how Postgres prints ``bytea``), its SHA-256 (hex), Base64 and base64url with and without padding,
and URL encoding. :func:`database_text` prints every row of every table of the test database, so a column added later
is searched too.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterable
from urllib.parse import quote

from psycopg import AsyncConnection


def spellings(canary: str) -> set[str]:
    raw = canary.encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    found = {
        canary.lower(),
        raw.hex(),
        digest.hex(),
        quote(canary, safe="").lower(),
    }
    for encode in (base64.b64encode, base64.urlsafe_b64encode):
        for value in (raw, digest):
            text = encode(value).decode("ascii")
            found |= {text.lower(), text.rstrip("=").lower()}
    return found


def found_in(text: str, canaries: Iterable[str]) -> list[str]:
    """Which canaries ``text`` holds in any spelling (compared without case)."""
    lowered = text.lower()
    return [canary for canary in canaries if any(spelling in lowered for spelling in spellings(canary))]


async def database_text(conn: AsyncConnection) -> str:
    """Every row of every table outside the catalogues of Postgres, as text."""
    tables = await (
        await conn.execute(
            "SELECT format('%I.%I', table_schema, table_name) FROM information_schema.tables"
            " WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema')"
        )
    ).fetchall()
    parts = []
    for (table,) in tables:
        rows = await (await conn.execute(f"SELECT t::text FROM {table} t")).fetchall()
        parts.extend(row[0] for row in rows)
    return "\n".join(parts)
