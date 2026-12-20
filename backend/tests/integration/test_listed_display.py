"""T-C: the display block of listed entries in Postgres (migration ``042``; adr/0039 §3, §7.2; A1 plan §3, §7).

The writers and readers run on the rolled-back connections of the tests, with invented rows under ``example.org``.
The display tier comes from a made-up licence catalogue, so that no grade of Otto's changes what these tests expect.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from types import MappingProxyType

import psycopg
import pytest
from psycopg.types.json import Jsonb

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_store import LISTED_DISPLAY, apply_display_licences, listed_display
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.listed_search import listed_documents, listed_entry
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.listed_rows import AsyncFace, insert_row

OFF = DisplayRules(paid_offer=False)
ON = DisplayRules(paid_offer=True)
ENDPOINT = "https://maps.example.org/secret-service/wms"
LEGEND = "https://maps.example.org/secret-service/legend.png"


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K3", "K4", "K5", "K6")})


def _entry(conn: psycopg.Connection, dataset_id: str, license_ref: str | None, *, state: str = "published") -> None:
    insert_row(conn, dataset_id, state=state)
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s WHERE dataset_id = %s", (license_ref, dataset_id)
    )


def _block(conn: psycopg.Connection, dataset_id: str, **values: object) -> None:
    row = {
        "kind": "map_wms", "endpoint": ENDPOINT, "layer": "layer-a", "format": "image/png", "legend": LEGEND,
        "attribution": "© Example Office", "version": "etag-1", "checked_at": "2026-11-29T10:00:00Z",
        "tier": "display", "state": "display_visible", "hidden_reason": None, "approved_on": date(2026, 11, 29),
        "min_zoom": 5, "max_zoom": 18, **values,
    }
    columns = ", ".join(["dataset_id", *row])
    marks = ", ".join(["%s"] * (len(row) + 1))
    conn.execute(f"INSERT INTO public.earthx_listed_display ({columns}) VALUES ({marks})", (dataset_id, *row.values()))


def _state(conn: psycopg.Connection, dataset_id: str) -> tuple[str | None, str, str | None] | None:
    return conn.execute(
        "SELECT tier, state, hidden_reason FROM public.earthx_listed_display WHERE dataset_id = %s", (dataset_id,)
    ).fetchone()


# --- What the table refuses -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "picture"},
        {"endpoint": "http://maps.example.org/wms"},
        {"endpoint": "ftp://maps.example.org/wms"},
        {"legend": "http://maps.example.org/legend.png"},
        {"artifact": "display/entry-a/abcd1234/"},  # a map image has no files of ours
        {"format": "image/tiff"},
        {"format": None},
        {"endpoint": "https://user:secret@maps.example.org/wms"},
        {"endpoint": "https://maps.example.org@other.example.org/wms"},
        {"legend": "https://user:secret@maps.example.org/legend.png"},
        {"layer": None},
        {"kind": "map_wmts"},  # without a tile matrix set
        {"kind": "vector", "format": None, "tier": "display_unmodified"},  # K5: only map images
        {"tier": None},  # visible without a tier
        {"approved_on": None},  # visible without an approval
        {"state": "display_hidden"},  # hidden without a reason
        {"state": "display_review", "hidden_reason": "licence"},
        {"hidden_reason": "anything", "state": "display_hidden"},
        {"min_zoom": 12, "max_zoom": 4},
        {"max_zoom": 25},
        {"version": ""},
    ],
)
def test_the_table_refuses_a_wrong_block(conn: psycopg.Connection, values: dict[str, object]) -> None:
    _entry(conn, "entry-a", "lic-k1")
    with pytest.raises(psycopg.errors.CheckViolation):
        _block(conn, "entry-a", **values)


def test_a_vector_block_with_its_files_is_taken(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a", kind="vector", layer=None, format=None, legend="style",
           artifact="display/entry-a/abcd1234/")
    assert _state(conn, "entry-a") == ("display", "display_visible", None)


def test_a_block_belongs_to_a_listed_entry(conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _block(conn, "no-such-entry")


# --- catalog-load: tier and state from the licences -------------------------------------------------------------------


def test_the_tier_follows_the_class(conn: psycopg.Connection) -> None:
    for ref in ("lic-k1", "lic-k3", "lic-k4", "lic-k5", "lic-k6"):
        _entry(conn, f"entry-{ref}", ref)
        _block(conn, f"entry-{ref}", tier="display")
    _entry(conn, "entry-k5-vector", "lic-k5")
    _block(conn, "entry-k5-vector", kind="vector", layer=None, format=None, artifact="display/e/abcd1234/")
    changes = apply_display_licences(conn, TERMS, OFF)
    assert _state(conn, "entry-lic-k1") == ("display", "display_visible", None)
    assert _state(conn, "entry-lic-k3") == ("display", "display_visible", None)
    assert _state(conn, "entry-lic-k4") == ("display", "display_visible", None)
    assert _state(conn, "entry-lic-k5") == ("display_unmodified", "display_visible", None)
    assert _state(conn, "entry-k5-vector") == (None, "display_hidden", "licence")
    assert _state(conn, "entry-lic-k6") == (None, "display_hidden", "licence")
    assert (changes.removed, changes.updated, changes.hidden) == (0, 3, {"licence": 2})


def test_an_unknown_or_missing_licence_hides_the_block(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-gone")
    _block(conn, "entry-a")
    _entry(conn, "entry-b", "lic-k1+lic-gone")
    _block(conn, "entry-b")
    _entry(conn, "entry-c", None)
    _block(conn, "entry-c")
    apply_display_licences(conn, TERMS, OFF)
    assert {_state(conn, i) for i in ("entry-a", "entry-b", "entry-c")} == {(None, "display_hidden", "licence")}


def test_the_switch_takes_k4_off_and_brings_it_back_without_a_new_import(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-k4", "lic-k4")
    _block(conn, "entry-k4")
    _entry(conn, "entry-k4-waiting", "lic-k4")
    _block(conn, "entry-k4-waiting", state="display_review", approved_on=None)
    _entry(conn, "entry-k1", "lic-k1")
    _block(conn, "entry-k1")
    changes = apply_display_licences(conn, TERMS, ON)
    assert _state(conn, "entry-k4") == (None, "display_hidden", "licence_switch")
    assert _state(conn, "entry-k4-waiting") == (None, "display_hidden", "licence_switch")
    assert _state(conn, "entry-k1") == ("display", "display_visible", None)
    assert changes.hidden == {"licence_switch": 2}
    endpoint, version = conn.execute(
        "SELECT endpoint, version FROM public.earthx_listed_display WHERE dataset_id = 'entry-k4'"
    ).fetchone()
    assert (endpoint, version) == (ENDPOINT, "etag-1")  # the block stays for its way back
    apply_display_licences(conn, TERMS, OFF)
    assert _state(conn, "entry-k4") == ("display", "display_visible", None)
    assert _state(conn, "entry-k4-waiting") == ("display", "display_review", None)


def test_a_block_hidden_for_another_reason_stays_hidden(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k4")
    _block(conn, "entry-a", state="display_hidden", hidden_reason="check_failed")
    apply_display_licences(conn, TERMS, ON)
    assert _state(conn, "entry-a") == (None, "display_hidden", "check_failed")
    apply_display_licences(conn, TERMS, OFF)
    assert _state(conn, "entry-a") == ("display", "display_hidden", "check_failed")


def test_a_class_that_allows_nothing_replaces_the_switch_as_reason(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k4")
    _block(conn, "entry-a")
    apply_display_licences(conn, TERMS, ON)
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = 'lic-k6' WHERE dataset_id = 'entry-a'")
    apply_display_licences(conn, TERMS, OFF)
    assert _state(conn, "entry-a") == (None, "display_hidden", "licence")


def test_a_narrower_class_changes_only_the_tier_of_a_map_image(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a")
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = 'lic-k1+lic-k5' WHERE dataset_id = 'entry-a'")
    changes = apply_display_licences(conn, TERMS, OFF)
    assert _state(conn, "entry-a") == ("display_unmodified", "display_visible", None)
    assert (changes.updated, changes.hidden) == (1, {})


def test_a_second_run_writes_no_row(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k6")
    _block(conn, "entry-a")
    _entry(conn, "entry-b", "lic-k1")
    _block(conn, "entry-b")
    apply_display_licences(conn, TERMS, OFF)
    before = conn.execute("SELECT dataset_id, ctid::text FROM public.earthx_listed_display ORDER BY 1").fetchall()
    changes = apply_display_licences(conn, TERMS, OFF)
    after = conn.execute("SELECT dataset_id, ctid::text FROM public.earthx_listed_display ORDER BY 1").fetchall()
    assert before == after and (changes.removed, changes.updated) == (0, 0)


def test_a_tombstone_or_a_superseded_entry_loses_its_block(conn: psycopg.Connection) -> None:
    for dataset_id in ("entry-gone", "entry-full", "entry-hidden"):
        _entry(conn, dataset_id, "lic-k1")
        _block(conn, dataset_id)
    conn.execute(
        "UPDATE public.earthx_listed_entry SET state = 'tombstone', removed_reason = 'provider_request', "
        "removed_on = '2026-11-29', content = NULL, content_sha256 = NULL, sort_title = NULL, footprint = NULL, "
        "time_span = NULL, regions = NULL, keywords = NULL, data_kind = NULL, category = NULL, account = NULL, "
        "delivery = NULL, publisher = NULL, link_host = NULL, license_ref = NULL WHERE dataset_id = 'entry-gone'"
    )
    conn.execute("UPDATE public.earthx_listed_entry SET state = 'superseded' WHERE dataset_id = 'entry-full'")
    conn.execute("UPDATE public.earthx_listed_entry SET state = 'link_hidden' WHERE dataset_id = 'entry-hidden'")
    changes = apply_display_licences(conn, TERMS, OFF)
    assert changes.removed == 2
    assert _state(conn, "entry-gone") is None and _state(conn, "entry-full") is None
    assert _state(conn, "entry-hidden") == ("display", "display_visible", None)


# --- The read path ----------------------------------------------------------------------------------------------------


def _served(conn: psycopg.Connection, dataset_id: str) -> dict:
    return conn.execute(
        f"SELECT {LISTED_DISPLAY} FROM public.earthx_listed_entry e WHERE dataset_id = %s", (dataset_id,)
    ).fetchone()[0]


def test_while_wms_is_off_a_wms_block_is_not_in_the_entry_and_any_other_stays(
    conn: psycopg.Connection, wms_switch
) -> None:
    """A20: the entry is served as before A1 and the block stays in its table."""
    for dataset_id, kind in (("entry-wms", "map_wms"), ("entry-wmts", "map_wmts")):
        _entry(conn, dataset_id, "lic-k1")
        _block(conn, dataset_id, kind=kind, **({"tile_matrix_set": "EPSG:3857"} if kind == "map_wmts" else {}))
    fragment = listed_display(wms=False)
    assert listed_display(wms=True) == LISTED_DISPLAY and fragment != LISTED_DISPLAY
    quiet = {
        dataset_id: conn.execute(f"SELECT {fragment} FROM public.earthx_listed_entry e WHERE dataset_id = %s",
                                 (dataset_id,)).fetchone()[0]
        for dataset_id in ("entry-wms", "entry-wmts")
    }
    assert quiet["entry-wms"] == {} and quiet["entry-wmts"]["earthx:display"]["kind"] == "map_wmts"
    assert _served(conn, "entry-wms")["earthx:display"]["kind"] == "map_wms"
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display WHERE kind = 'map_wms'").fetchone()[0] == 1
    # The documents of the search and of the entry follow the switch of the file.
    wms_switch(False)
    assert "earthx:display" not in asyncio.run(listed_documents(AsyncFace(conn), ["entry-wms"]))["entry-wms"]
    assert "earthx:display" not in asyncio.run(listed_entry(AsyncFace(conn), "entry-wms"))
    assert asyncio.run(listed_entry(AsyncFace(conn), "entry-wmts"))["earthx:display"]["kind"] == "map_wmts"


def test_only_a_visible_block_is_served_and_never_with_an_address(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a")
    conn.execute(
        "UPDATE public.earthx_listed_display SET bounds = ST_MakeEnvelope(11.2, 48.2, 11.6, 48.4, 4326) "
        "WHERE dataset_id = 'entry-a'"
    )
    _entry(conn, "entry-b", "lic-k1")
    _block(conn, "entry-b", state="display_review", approved_on=None, legend=None, attribution=None)
    served = _served(conn, "entry-a")["earthx:display"]
    assert served == {
        "kind": "map_wms", "tier": "display", "attribution": "© Example Office", "legend": True,
        "bounds": [11.2, 48.2, 11.6, 48.4], "min_zoom": 5, "max_zoom": 18,
    }
    assert "secret-service" not in json.dumps(served) and "layer-a" not in json.dumps(served)
    assert _served(conn, "entry-b") == {}


def _offered(conn: psycopg.Connection, dataset_id: str, state: str | None) -> None:
    conn.execute(
        "UPDATE public.earthx_listed_display SET info_endpoint = endpoint, info_layers = 'rivers', "
        "info_format = 'application/json', info_state = %s, info_checked_at = now() WHERE dataset_id = %s",
        (state, dataset_id),
    )


def test_a_block_that_offers_the_click_says_so_and_nothing_more(conn: psycopg.Connection) -> None:
    """A13 §4.1: ``info`` is a fact of the block (it passed its trial request), never its address, layers or format."""
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a")
    assert "info" not in _served(conn, "entry-a")["earthx:display"]
    _offered(conn, "entry-a", "offered")
    served = _served(conn, "entry-a")["earthx:display"]
    assert served["info"] is True
    assert "rivers" not in json.dumps(served) and "application/json" not in json.dumps(served)
    assert ENDPOINT not in json.dumps(served)


@pytest.mark.parametrize("state", ["failed", None])
def test_a_block_that_failed_or_never_tried_the_click_does_not_offer_it(conn: psycopg.Connection, state: str | None) -> None:
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a")
    _offered(conn, "entry-a", state)
    assert "info" not in _served(conn, "entry-a")["earthx:display"]


def test_k5_does_not_offer_the_click_but_keeps_its_image(conn: psycopg.Connection) -> None:
    """F1 = 1: for K5 only the unchanged image is allowed (KLAERUNGEN B11)."""
    _entry(conn, "entry-k5", "lic-k5")
    _block(conn, "entry-k5", tier="display_unmodified")
    _offered(conn, "entry-k5", "offered")
    apply_display_licences(conn, TERMS, OFF)
    served = _served(conn, "entry-k5")["earthx:display"]
    assert served["tier"] == "display_unmodified" and "info" not in served


def test_k4_stops_offering_the_click_with_the_image_while_there_is_a_paid_offer(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-k4", "lic-k4")
    _block(conn, "entry-k4")
    _offered(conn, "entry-k4", "offered")
    assert _served(conn, "entry-k4")["earthx:display"]["info"] is True
    apply_display_licences(conn, TERMS, ON)
    assert _served(conn, "entry-k4") == {}


def test_k4_is_not_served_while_there_is_a_paid_offer(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-k4", "lic-k4")
    _block(conn, "entry-k4")
    assert "earthx:display" in _served(conn, "entry-k4")
    apply_display_licences(conn, TERMS, ON)
    assert _served(conn, "entry-k4") == {}
    apply_display_licences(conn, TERMS, OFF)
    assert "earthx:display" in _served(conn, "entry-k4")


@pytest.mark.anyio
async def test_the_documents_of_api_carry_the_block(aconn: psycopg.AsyncConnection, wms_switch) -> None:
    wms_switch(True)
    await aconn.execute(
        """
        INSERT INTO public.earthx_listed_entry (dataset_id, source_id, source_key, state, content, content_sha256,
            sort_title, footprint, regions, keywords, data_kind, category, account, delivery, link_host, license_ref)
        VALUES ('entry-a', 'src-1', 'entry-a', 'published', '{"id": "entry-a"}', 'x', 'entry a',
                ST_MakeEnvelope(11.2, 48.2, 11.6, 48.4, 4326), '{}', '{example}', 'service', 'other', 'none',
                'service', 'harvest.example.org', 'lic-k1')
        """
    )
    await aconn.execute(
        "INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, format, version, checked_at, "
        "tier, state, approved_on) VALUES ('entry-a', 'map_wms', %s, 'layer-a', 'image/png', 'etag-1', now(), "
        "'display', 'display_visible', '2026-11-29')",
        (ENDPOINT,),
    )
    single = await listed_entry(aconn, "entry-a")
    many = await listed_documents(aconn, ["entry-a"])
    assert isinstance(single, dict) and single["earthx:display"] == {"kind": "map_wms", "tier": "display", "legend": False}
    assert many["entry-a"]["earthx:display"] == single["earthx:display"]


# --- The way back -----------------------------------------------------------------------------------------------------


_SHAPE = """
    SELECT (SELECT array_agg(column_name || ':' || data_type ORDER BY column_name) FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'earthx_listed_display'),
           (SELECT array_agg(pg_get_constraintdef(oid) ORDER BY pg_get_constraintdef(oid)) FROM pg_constraint
            WHERE conrelid = 'public.earthx_listed_display'::regclass)
"""


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    # The later migrations that add to the table or refer to it go first (060, A21c; 058 and 057, A23; 050, A14a; 048,
    # A13a; 047, A12e; 046, A12a).
    for name in ("060_table_import", "058_display_keys_per_art", "057_display_block_per_art", "050_display_raster", "048_display_info", "047_display_search_area", "046_display_search_extent",
                 "042_listed_display"):
        conn.execute((MIGRATIONS_DIR / "down" / f"{name}.sql").read_text(encoding="utf-8"))
    assert conn.execute("SELECT to_regclass('public.earthx_listed_display')").fetchone()[0] is None
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '042'").fetchone() is None
    assert apply_migrations(conn) == ("042", "046", "047", "048", "050", "057", "058", "060")
    assert conn.execute(_SHAPE).fetchone() == shape


def test_every_way_back_belongs_to_a_migration() -> None:
    forward = {path.name for path in MIGRATIONS_DIR.glob("*.sql")}
    back = {path.name for path in (MIGRATIONS_DIR / "down").iterdir()}
    assert back and back <= forward


def _look(conn: psycopg.Connection, **values: object) -> None:
    row = {"dataset_id": "entry-a", "version": "abcd1234", "mode": "convert", "format": "geotiff", "bands": 1,
           "data_type": "uint16", "look": "grey", "rescale_min": 0.0, "rescale_max": 10.0, **values}
    columns = ", ".join(row)
    marks = ", ".join(["%s"] * len(row))
    conn.execute(f"INSERT INTO public.earthx_display_raster ({columns}) VALUES ({marks})", tuple(row.values()))


@pytest.mark.parametrize(
    "values",
    [
        {"look": "colormap", "rescale_min": None, "rescale_max": None},
        {"colormap": Jsonb({"0": [0, 0, 0, 255]})},
        {"look": "classes", "rescale_min": None, "rescale_max": None, "classes": []},
        {"classes": [1, 2]},
        {"look": "grey", "rescale_min": None, "rescale_max": None},
        {"bands": 17},
        {"variable": "tas"},
    ],
)
def test_the_raster_look_refuses_what_its_kind_does_not_have(conn: psycopg.Connection, values: dict) -> None:
    """050: a colour table only with ``colormap``, class values only with ``classes`` (A14 §5.3, §7.1)."""
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a", kind="raster", layer=None, format=None, legend="style")
    with pytest.raises(psycopg.errors.CheckViolation):
        _look(conn, **values)


def test_a_raster_look_with_its_table_or_classes_is_kept(conn: psycopg.Connection) -> None:
    _entry(conn, "entry-a", "lic-k1")
    _block(conn, "entry-a", kind="raster", layer=None, format=None, legend="style")
    _look(conn, look="colormap", rescale_min=None, rescale_max=None, colormap=Jsonb({"0": [0, 0, 0, 255]}))
    conn.execute("DELETE FROM public.earthx_display_raster")
    _look(conn, look="classes", rescale_min=None, rescale_max=None, classes=[1, 5, 9])
    assert conn.execute("SELECT classes FROM public.earthx_display_raster").fetchone() == ([1, 5, 9],)
