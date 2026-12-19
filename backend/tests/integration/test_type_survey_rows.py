"""T-C: the rows the count ``a24-typen`` reads (A24 §3): the entries whose vector service is ``type_ambiguous``, with
the identifier of their find, and every entry that may have a feature service.

Invented rows under ``example.org`` on the rolled-back connection of the test.
"""

from __future__ import annotations

import json

import psycopg

from earthx.discovery import type_survey as survey
from tests.integration.listed_rows import insert_row


def _entry(conn: psycopg.Connection, dataset_id: str, href: str, *, reason: str | None = None, state: str = "published",
           art: str = "vector") -> None:
    insert_row(conn, dataset_id, title=f"Plan {dataset_id}", state=state)
    distributions = [{"href": href, "format": "WFS", "media_type": None, "title": "WFS"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET content = content || %s::jsonb WHERE dataset_id = %s",
        (json.dumps({"earthx:distributions": distributions, "keywords": ["bauleitplanung"],
                     "earthx:listing": {"source_url": f"https://catalogue.example.org/{dataset_id}"}}), dataset_id),
    )
    if reason is not None:
        conn.execute(
            "INSERT INTO public.earthx_display_check (dataset_id, art, profile, host, outcome, reason, checked_at)"
            " VALUES (%s, %s, %s, 'a.example.org', 'noted', %s, now())",
            (dataset_id, art, "vector-service" if art == "vector" else "map-wms", reason))


def test_the_ambiguous_entries_come_with_the_identifier_of_their_find(conn: psycopg.Connection) -> None:
    for name, reason in (("e-1", "type_ambiguous"), ("e-2", "type_ambiguous"), ("e-3", "type_missing"), ("e-4", None)):
        _entry(conn, name, f"https://a.example.org/wfs?SERVICE=WFS&TYPENAMES={name}", reason=reason)
    # Neither an entry that is not published nor the check of another art counts.
    _entry(conn, "e-5", "https://a.example.org/wfs?SERVICE=WFS", reason="type_ambiguous", state="in_review")
    _entry(conn, "e-6", "https://a.example.org/wfs?SERVICE=WFS", reason="type_ambiguous", art="map")
    run = conn.execute("INSERT INTO public.earthx_harvest_run (source_id, kind, status, lease_until, finished_at)"
                       " VALUES ('src-1', 'full', 'done', now(), clock_timestamp()) RETURNING run_id").fetchone()
    conn.execute(
        "INSERT INTO public.earthx_record_state (source_id, source_key, state, extracted, extracted_sha256, extent_known,"
        " last_seen_run) VALUES ('src-1', 'e-1', 'extracted', %s::jsonb, %s, true, %s)",
        (json.dumps({"identifier": "00000000-0000-4000-8000-0000000a2402", "landing_url": None}), "0" * 64, run[0]),
    )
    rows = conn.execute(survey._AMBIGUOUS).fetchall()
    assert [(row[0], row[2], row[3], row[5]) for row in rows] == [
        ("a.example.org", "Plan e-1", ["bauleitplanung"], "00000000-0000-4000-8000-0000000a2402"),
        ("a.example.org", "Plan e-2", ["bauleitplanung"], None),
    ]
    assert rows[0][4] == "https://catalogue.example.org/e-1"
    on_service, buckets = survey.shared(conn.execute(survey._SERVICES).fetchall())
    picked, total = survey.pick_services(rows, on_service, 5)
    assert total == 2 and len(picked) == 1 and len(picked[0].entries) == 2
    assert picked[0].shared_by == 5 and buckets["src-1"] == {"2-5": {"services": 1, "entries": 5}}
