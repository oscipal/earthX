"""The canaries of the browser steps K1-K11 must show nowhere (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §7, §13).

    python check.py <logs>

The step ``check-keys`` runs it at the end of the stack probe, before ``down -v``: it searches the logs of api, auth and
proxy (the file the script wrote) and every row of every table of the probe's database for each canary in each
spelling a leak could take (as ``backend/tests/canaries.py``), and counts the rows of ``identity.user_key``. It prints
counts only, never a value, and exits 1 on a hit.
"""

from __future__ import annotations

import base64
import hashlib
import sys
from pathlib import Path
from urllib.parse import quote

import psycopg

# What Otto types in the browser steps (plan §13.3): unmistakably no real key.
CANARIES = (
    "AKIAPROBEFANGWERT001",
    "probe-fangwert-secret-0000-0000",
    "probe-fangwert-secret 0000-0000",
)


def spellings(canary: str) -> set[str]:
    raw = canary.encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    found = {canary.lower(), raw.hex(), digest.hex(), quote(canary, safe="").lower()}
    for encode in (base64.b64encode, base64.urlsafe_b64encode):
        for value in (raw, digest):
            text = encode(value).decode("ascii")
            found |= {text.lower(), text.rstrip("=").lower()}
    return found


SPELLINGS = [spelling for canary in CANARIES for spelling in spellings(canary)]


def hits(text: str) -> int:
    lowered = text.lower()
    return sum(1 for spelling in SPELLINGS if spelling in lowered)


def database_hits(conn: psycopg.Connection) -> int:
    tables = conn.execute(
        "SELECT format('%I.%I', table_schema, table_name) FROM information_schema.tables"
        " WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema')"
    ).fetchall()
    found = 0
    for (table,) in tables:
        with conn.cursor(name="rows") as cursor:
            cursor.execute(f"SELECT t::text FROM {table} t")  # noqa: S608 - names from the catalogue, quoted
            found += sum(hits(row[0]) for row in cursor)
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: check.py <logs>", file=sys.stderr)
        return 2
    lines: list[tuple[bool, str]] = []
    try:
        log_hits = hits(Path(argv[0]).read_text(encoding="utf-8", errors="replace"))
        lines.append((log_hits == 0, f"logs api+auth+proxy: Fangwerte {log_hits} Treffer"))
    except OSError:
        lines.append((False, "logs api+auth+proxy: Datei nicht lesbar"))
    with psycopg.connect() as conn:
        db_hits = database_hits(conn)
        rows = conn.execute("SELECT count(*) FROM identity.user_key").fetchone()[0]
    lines.append((db_hits == 0, f"Datenbank der Probe: Fangwerte {db_hits} Treffer"))
    lines.append((rows == 0, f"identity.user_key: {rows} Zeilen (nach K11: 0)"))
    for good, text in lines:
        print(f"{'ok' if good else 'FEHLER'} check-keys: {text}")
    return 0 if all(good for good, _ in lines) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
