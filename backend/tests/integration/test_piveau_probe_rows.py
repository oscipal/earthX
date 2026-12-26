"""T-C: the rows the check ``a29-probe`` reads (A29 plan §9): runs, finds and listed entries of ``data-gv-at``, and
how many finds one dataset of the listing names. Invented rows on the rolled-back connection of the test."""

from __future__ import annotations

import json

import psycopg

from earthx.catalog.licences import LicenceCatalogue
from earthx.discovery import piveau_probe as probe
from tests.integration.listed_rows import insert_row


def _find(conn: psycopg.Connection, run: int, key: str, state: str, identifier: str | None = None) -> None:
    extracted = json.dumps({"identifier": identifier}) if state == "extracted" else None
    conn.execute(
        "INSERT INTO public.earthx_record_state (source_id, source_key, state, reason, extracted, extracted_sha256,"
        " extent_known, last_seen_run) VALUES ('data-gv-at', %s, %s, %s, %s::jsonb, %s, %s, %s)",
        (key, state, "no_link" if state == "invalid" else None, extracted, "0" * 64 if extracted else None,
         True if extracted else None, run),
    )


def test_database_counts_names_only_numbers_and_the_unique_matches(conn: psycopg.Connection) -> None:
    run = conn.execute("INSERT INTO public.earthx_harvest_run (source_id, kind, status, lease_until, finished_at)"
                       " VALUES ('data-gv-at', 'full', 'done', now(), clock_timestamp()) RETURNING run_id"
                       ).fetchone()[0]
    _find(conn, run, "k-same-id", "extracted")
    _find(conn, run, "k-by-identifier", "extracted", identifier="ident-1")
    _find(conn, run, "k-ambiguous", "extracted", identifier="shared")
    _find(conn, run, "k-invalid", "invalid")
    _find(conn, run, "k-gone", "gone")
    insert_row(conn, "gv-1", source_id="data-gv-at", source_key="k-same-id", state="published")
    insert_row(conn, "gv-2", source_id="data-gv-at", source_key="k-left", state="in_review")
    # Another source with the same keys counts for nothing.
    insert_row(conn, "other-1", source_id="govdata", source_key="k-same-id")

    listing = probe.Listing(LicenceCatalogue({}, {}, {}))
    for dataset in ({"id": "k-same-id"}, {"id": "p-2", "identifier": ["ident-1"]}, {"id": "p-3", "identifier": "shared"},
                    {"id": "p-4", "adms_identifier": [{"identifier": "shared"}]}):
        probe.dataset_counts(listing, dataset)
    found = probe.database_counts(conn, listing)
    assert found == {
        "runs": {"done": 1},
        "finds": {"extracted": 3, "invalid": 1, "gone": 1},
        "entries": {"published": 1, "in_review": 1},
        "entries_without_find": 1,
        "match": {"unique": 2, "ambiguous": 1, "none": 1},
    }
    assert "k-" not in json.dumps(found)
