"""The canaries of the browser steps must show nowhere (M5-45, M5-46; docs/plans/m5/m5-45-keys-am-konto.md §7, §13;
docs/plans/m5/m5-46-gateway-nachweis.md §6, §11).

    python check.py <logs>

The step ``check-keys`` runs it at the end of the stack probe, before ``down -v``: it searches the logs of api, auth and
proxy (the file the script wrote) and every row of every table of the probe's database for each canary in each
spelling a leak could take (as ``backend/tests/canaries.py``), and counts the rows of ``identity.user_key``. Since M5-46
it also counts the lines ``key checked`` of api by outcome, against what the browser steps ask of Silo (since M5-47
the steps K1-K9 of docs/plans/m5/m5-47-kacheln-mit-key.md §4.3), and the warnings that the switches of the probe are on. It prints counts and names only, never a value, and exits 1 on a hit
or another count.

Since M5-48 (docs/plans/m5/m5-48-jobs-mit-key.md §3) the steps are J-K1 to J-K8 with jobs: the logs include worker's,
every object of the store of the probe is searched as well, and after "Delete account" (J-K8) no job, no run of an
account and no open ticket is left.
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
import store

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
# The checks J-K1 to J-K8 ask of Silo, by (state, reason), at least (M5-48 plan §3): J-K1 and J-K5 store the first
# user, valid; after `reject` the job of J-K5 reports the refusal and api checks again, which finds the old secret
# rejected; J-K6 stores an unknown key, unconfirmed, once. An order or a reload more than ten minutes after the last check
# asks again, so the first and the third may be more; nothing else may show.
EXPECTED_CHECKS = Counter({
    ("unknown", "invalid_key_id"): 1,
    ("valid", "ok"): 2,
    ("invalid", "signature"): 1,
})
EXACTLY = {("unknown", "invalid_key_id")}
SWITCHES = ("EARTHX_GATEWAY_PROBE_HOSTS", "EARTHX_GATEWAY_PROBE_CA_FILE", "EARTHX_GATEWAY_PROBE_DELAY_MS")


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


def as_expected(checks: Counter) -> bool:
    return set(checks) == set(EXPECTED_CHECKS) and all(
        checks[found] == count if found in EXACTLY else checks[found] >= count for found, count in EXPECTED_CHECKS.items()
    )


def expected() -> str:
    return ", ".join(
        f"{state}/{reason} {'' if (state, reason) in EXACTLY else 'mind. '}{count}"
        for (state, reason), count in sorted(EXPECTED_CHECKS.items())
    )


def store_hits() -> tuple[int, int]:
    """The canaries in every object of the store of the probe, in its body and its metadata; and how many objects."""
    found = count = 0
    for key, metadata, body in store.objects(store.client()):
        count += 1
        found += hits(key) + hits(json.dumps(metadata)) + hits(body.decode("latin-1"))
    return found, count


def left_of_accounts(conn: psycopg.Connection) -> dict[str, int]:
    """What J-K8 leaves of the jobs: all jobs, the runs of an account and the tickets not used up."""
    return {
        "Jobs": conn.execute("SELECT count(*) FROM public.earthx_job").fetchone()[0],
        "Laeufe eines Kontos": conn.execute(
            "SELECT count(*) FROM public.earthx_run WHERE owner IS NOT NULL OR key_owner IS NOT NULL"
        ).fetchone()[0],
        "offene Tickets": conn.execute(
            "SELECT count(*) FROM public.earthx_run WHERE key_ticket_sha IS NOT NULL OR report_ticket_sha IS NOT NULL"
        ).fetchone()[0],
    }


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
        lines.append((False, "logs api+auth+proxy+worker: Datei nicht lesbar"))
    if text is not None:
        log_hits = hits(text)
        lines.append((log_hits == 0, f"logs api+auth+proxy+worker: Fangwerte {log_hits} Treffer"))
        checks = key_checks(text)
        lines.append((as_expected(checks), f"Pruefungen von api: {describe(checks)} (erwartet {expected()})"))
        told = switches_told(text)
        lines.append((
            told == set(SWITCHES),
            f"Warnung der Schalter der Probe: {', '.join(sorted(told)) or 'keine'} (erwartet alle drei Namen)",
        ))
    try:
        found, count = store_hits()
        lines.append((found == 0, f"Objektspeicher der Probe: Fangwerte {found} Treffer in {count} Objekten"))
    except Exception as error:  # noqa: BLE001 - the class only: the text of an S3 error can carry an address
        lines.append((False, f"Objektspeicher der Probe nicht lesbar ({type(error).__name__})"))
    with psycopg.connect() as conn:
        db_hits = database_hits(conn)
        rows = conn.execute("SELECT count(*) FROM identity.user_key").fetchone()[0]
        left = left_of_accounts(conn)
    lines.append((db_hits == 0, f"Datenbank der Probe: Fangwerte {db_hits} Treffer"))
    lines.append((rows == 0, f"identity.user_key: {rows} Zeilen (nach J-K8: 0)"))
    for name, number in left.items():
        lines.append((number == 0, f"{name}: {number} (nach J-K8: 0)"))
    for good, said in lines:
        print(f"{'ok' if good else 'FEHLER'} check-keys: {said}")
    return 0 if all(good for good, _ in lines) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
