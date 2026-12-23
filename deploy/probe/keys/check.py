"""The canaries of the browser steps must show nowhere (M5-45, M5-46; docs/plans/m5/m5-45-keys-am-konto.md §7, §13;
docs/plans/m5/m5-46-gateway-nachweis.md §6, §11).

    python check.py <logs>

The step ``check-keys`` runs it at the end of the stack probe, before ``down -v``: it searches the logs of api, auth and
proxy (the file the script wrote) and every row of every table of the probe's database for each canary in each
spelling a leak could take (as ``backend/tests/canaries.py``), and counts the rows of ``identity.user_key``. Since M5-46
it also counts the lines ``key checked`` of api by outcome, against what the browser steps ask of Silo (since M5-47
the steps K1-K9 of docs/plans/m5/m5-47-kacheln-mit-key.md §4.3), and the warnings that the switches of the probe are on. It prints counts and names only, never a value, and exits 1 on a hit
or another count.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import psycopg

# What Otto types in the browser steps (M5-45 plan §13.3, M5-46 plan §11.3) and the users of Silo (s3.sh):
# unmistakably no real key.
CANARIES = (
    "AKIAPROBEFANGWERT001",
    "probe-fangwert-secret-0000-0000",
    "probe-fangwert-secret 0000-0000",
    "AKIAPROBEGUELTIG0001",
    "probe-gueltig-secret-0000-0001",
    "AKIAPROBEGUELTIG0002",
    "probe-gueltig-secret-0000-0002",
    "AKIAPROBEUNBEKANNT01",
    "probe-unbekannt-secret-0000-0000",
    "probe-gueltig-secret-0000-0010",
    "probe-gueltig-secret-0000-0011",
)
# The checks K1-K9 ask of Silo, by (state, reason) (M5-47 plan §4.3): K3 stores an unknown key, unconfirmed; K5 the
# first user, valid; after `renew` the refused tile of K6 and the reloads of K7 and K8 each find the old secret rejected,
# the third deletes the key (H23 = 1). A tile or reload within the ten minutes asks nothing.
EXPECTED_CHECKS = Counter({
    ("unknown", "invalid_key_id"): 1,
    ("valid", "ok"): 1,
    ("invalid", "signature"): 3,
})
SWITCHES = ("EARTHX_GATEWAY_PROBE_HOSTS", "EARTHX_GATEWAY_PROBE_CA_FILE")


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


def records(text: str) -> list[dict]:
    """The JSON lines of the logs, after the prefix ``docker compose logs`` puts before each."""
    found = []
    for line in text.splitlines():
        start = line.find("{")
        if start < 0:
            continue
        try:
            record = json.loads(line[start:])
        except ValueError:
            continue
        if isinstance(record, dict):
            found.append(record)
    return found


def key_checks(text: str) -> Counter:
    found: Counter = Counter()
    for record in records(text):
        if record.get("message") != "key checked":
            continue
        state = str(record.get("key_state"))
        found[(state, "*" if state == "unavailable" else str(record.get("key_check")))] += 1
    return found


def switches_told(text: str) -> set[str]:
    return {
        str(record.get("gateway_probe_switch"))
        for record in records(text)
        if record.get("message") == "a switch of the stack probe is on"
    }


def describe(checks: Counter) -> str:
    return ", ".join(f"{state}/{reason} {count}" for (state, reason), count in sorted(checks.items())) or "keine"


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
        text = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = None
        lines.append((False, "logs api+auth+proxy: Datei nicht lesbar"))
    if text is not None:
        log_hits = hits(text)
        lines.append((log_hits == 0, f"logs api+auth+proxy: Fangwerte {log_hits} Treffer"))
        checks = key_checks(text)
        lines.append((
            checks == EXPECTED_CHECKS,
            f"Pruefungen von api: {describe(checks)} (erwartet {describe(EXPECTED_CHECKS)})",
        ))
        told = switches_told(text)
        lines.append((
            told == set(SWITCHES),
            f"Warnung der Schalter der Probe: {', '.join(sorted(told)) or 'keine'} (erwartet beide Namen)",
        ))
    with psycopg.connect() as conn:
        db_hits = database_hits(conn)
        rows = conn.execute("SELECT count(*) FROM identity.user_key").fetchone()[0]
    lines.append((db_hits == 0, f"Datenbank der Probe: Fangwerte {db_hits} Treffer"))
    lines.append((rows == 0, f"identity.user_key: {rows} Zeilen (nach K9: 0)"))
    for good, said in lines:
        print(f"{'ok' if good else 'FEHLER'} check-keys: {said}")
    return 0 if all(good for good, _ in lines) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
