"""T-C: the tile and legend routes of a listed entry's map image follow the state of the entry (A1 plan §5; adr/0039
§4.2, §7.2; A3 plan §5).

Rows under ``example.org`` on the rolled-back connection of the tests, read by the route through a small async face of
that connection; the reader is a fake that answers like a source and notes the hosts it may reach. Licence classes from
a made-up catalogue.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from types import MappingProxyType

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api.map_image_route import MapImages, _SharedTurns, router
from earthx.catalog.display import DisplayRules
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.readers.mapimage import MapImage
from tests.integration.listed_rows import insert_row

RULES = DisplayRules(paid_offer=False)
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
INSIDE = "10/544/355"


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K4", "K5", "K6")})


class _AsyncFace:
    """The test's connection as ``api``'s pool hands one out: async cursors over the same transaction."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self

    @asynccontextmanager
    async def cursor(self):
        cur = self._conn.cursor()

        class _Cursor:
            async def execute(self, query, params=None) -> None:
                cur.execute(query, params)

            async def fetchone(self):
                return cur.fetchone()

            async def fetchall(self):
                return cur.fetchall()

        try:
            yield _Cursor()
        finally:
            cur.close()


@dataclass
class _Reader:
    answer: MapImage = field(default_factory=lambda: MapImage(200, "image/png", PNG, "max-age=120"))
    asked: list[tuple[str, frozenset[str]]] = field(default_factory=list)

    async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
        self.asked.append((url, hosts))
        return self.answer

    async def aclose(self) -> None:
        return None


def _client(conn: psycopg.Connection, reader: _Reader, *, rules: DisplayRules = RULES,
            blocked: frozenset[str] = frozenset()) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.earthx_map_images = MapImages(_AsyncFace(conn), TERMS, rules, blocked, reader)  # type: ignore[arg-type]
    return TestClient(app)


def _shown(conn: psycopg.Connection, dataset_id: str, *, licence: str = "lic-k1", tier: str = "display",
           state: str = "display_visible", host: str = "maps.example.org", **entry: object) -> None:
    insert_row(conn, dataset_id, **entry)
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = %s WHERE dataset_id = %s", (licence, dataset_id))
    conn.execute(
        """
        INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, format, legend, version, bounds,
            min_zoom, max_zoom, checked_at, tier, state, hidden_reason, approved_on)
        VALUES (%s, 'map_wms', %s, 'water', 'image/png', %s, 'v1', ST_MakeEnvelope(11.2, 48.2, 11.6, 48.4, 4326),
                6, 16, now(), %s, %s, %s, CASE WHEN %s = 'display_visible' THEN DATE '2026-11-30' END)
        """,
        (dataset_id, f"https://{host}/ows?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:3857",
         f"https://legend.example.org/{dataset_id}.png", tier, state,
         "check_failed" if state == "display_hidden" else None, state),
    )


def test_a_visible_block_serves_its_tile_unchanged(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    reader = _Reader()
    response = _client(conn, reader).get(f"/listed/entry-a/map/{INSIDE}")
    assert response.status_code == 200 and response.content == PNG
    assert response.headers["content-type"] == "image/png" and response.headers["x-earthx-source"] == "service"
    assert response.headers["cache-control"] == "max-age=120"
    url, hosts = reader.asked[0]
    assert url.startswith("https://maps.example.org/ows?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&CRS=EPSG:3857")
    assert hosts == {"maps.example.org", "legend.example.org"}


def test_the_legend_of_the_source_is_served(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    reader = _Reader()
    response = _client(conn, reader).get("/listed/entry-a/legend")
    assert response.status_code == 200 and reader.asked[0][0] == "https://legend.example.org/entry-a.png"


@pytest.mark.parametrize(
    ("entry_state", "block"),
    [
        ("link_hidden", {}),
        ("in_review", {}),
        ("needs_rule", {}),
        ("published", {"state": "display_review"}),
        ("published", {"state": "display_hidden"}),
        ("published", {"licence": "lic-k6"}),
        ("published", {"licence": "lic-k1+lic-k6"}),
        ("published", {"licence": "unknown-licence"}),
    ],
)
def test_no_image_where_the_entry_or_its_block_may_not_be_shown(
    conn: psycopg.Connection, entry_state: str, block: dict
) -> None:
    _shown(conn, "entry-a", **block)
    conn.execute("UPDATE public.earthx_listed_entry SET state = %s WHERE dataset_id = 'entry-a'", (entry_state,))
    reader = _Reader()
    client = _client(conn, reader)
    assert client.get(f"/listed/entry-a/map/{INSIDE}").status_code == 404
    assert client.get("/listed/entry-a/legend").status_code == 404
    assert reader.asked == []


def test_an_entry_without_a_licence_has_no_image(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = NULL WHERE dataset_id = 'entry-a'")
    assert _client(conn, _Reader()).get(f"/listed/entry-a/map/{INSIDE}").status_code == 404


def test_a_tombstone_is_gone(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-gone")
    conn.execute(
        "UPDATE public.earthx_listed_entry SET state = 'tombstone', removed_reason = 'provider_request', "
        "removed_on = '2026-11-29', content = NULL, content_sha256 = NULL, sort_title = NULL, footprint = NULL, "
        "time_span = NULL, regions = NULL, keywords = NULL, data_kind = NULL, category = NULL, account = NULL, "
        "delivery = NULL, publisher = NULL, link_host = NULL, license_ref = NULL WHERE dataset_id = 'entry-gone'"
    )
    assert _client(conn, _Reader()).get(f"/listed/entry-gone/map/{INSIDE}").status_code == 410
    assert _client(conn, _Reader()).get(f"/listed/entry-none/map/{INSIDE}").status_code == 404


def test_k4_has_an_image_only_without_a_paid_offer(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-nc", licence="lic-k4")
    assert _client(conn, _Reader()).get(f"/listed/entry-nc/map/{INSIDE}").status_code == 200
    paid = replace(RULES, paid_offer=True)
    reader = _Reader()
    client = _client(conn, reader, rules=paid)
    assert client.get(f"/listed/entry-nc/map/{INSIDE}").status_code == 404
    assert client.get("/listed/entry-nc/legend").status_code == 404
    assert reader.asked == []


def test_k5_has_the_unchanged_image(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-nd", licence="lic-k5", tier="display_unmodified")
    response = _client(conn, _Reader()).get(f"/listed/entry-nd/map/{INSIDE}")
    assert response.status_code == 200 and response.content == PNG


def test_a_blocked_host_has_no_image_and_no_legend(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    _shown(conn, "entry-b", host="tiles.example.org")
    reader = _Reader()
    client = _client(conn, reader, blocked=frozenset({"maps.example.org", "legend.example.org"}))
    assert client.get(f"/listed/entry-a/map/{INSIDE}").status_code == 404
    assert client.get(f"/listed/entry-b/map/{INSIDE}").status_code == 200
    assert client.get("/listed/entry-b/legend").status_code == 404
    assert reader.asked[0][1] == {"tiles.example.org"}


@pytest.mark.parametrize("tile", ["5/17/11", "17/69632/45440", "10/100/355"])
def test_a_tile_where_the_block_shows_nothing_is_empty(conn: psycopg.Connection, tile: str) -> None:
    _shown(conn, "entry-a")
    reader = _Reader()
    assert _client(conn, reader).get(f"/listed/entry-a/map/{tile}").status_code == 204
    assert reader.asked == []


@pytest.mark.parametrize("tile", ["25/0/0", "2/4/0", "2/0/-1", "3/x/1"])
def test_a_tile_off_the_grid_is_not_found(conn: psycopg.Connection, tile: str) -> None:
    _shown(conn, "entry-a")
    assert _client(conn, _Reader()).get(f"/listed/entry-a/map/{tile}").status_code in (404, 422)


def test_an_error_message_of_the_source_never_reaches_the_browser(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    xml = MapImage(200, "image/png", b"<?xml version='1.0'?><ServiceExceptionReport>Layer not found")
    response = _client(conn, _Reader(answer=xml)).get(f"/listed/entry-a/map/{INSIDE}")
    assert response.status_code == 502 and b"ServiceException" not in response.content


def test_the_allowlist_is_read_again_for_a_host_it_lacks(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    reader = _Reader()
    client = _client(conn, reader)
    assert client.get(f"/listed/entry-a/map/{INSIDE}").status_code == 200
    _shown(conn, "entry-b", host="tiles.example.org")
    assert client.get(f"/listed/entry-b/map/{INSIDE}").status_code == 200
    assert "tiles.example.org" in reader.asked[-1][1]


def test_without_the_service_the_route_is_unavailable() -> None:
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get(f"/listed/entry-a/map/{INSIDE}").status_code == 503


def test_the_route_sends_nothing_of_the_block_to_the_browser(conn: psycopg.Connection) -> None:
    _shown(conn, "entry-a")
    response = _client(conn, _Reader()).get(f"/listed/entry-a/map/{INSIDE}")
    assert "maps.example.org" not in json.dumps(dict(response.headers))


def test_the_shared_turns_open_their_connection_again_after_it_broke(conn: psycopg.Connection) -> None:
    async def twice() -> tuple[float, float]:
        turns = _SharedTurns()
        first = await turns.pause_left("maps.example.org")
        assert turns._conn is not None
        await turns._conn.close()
        second = await turns.pause_left("maps.example.org")
        await turns.aclose()
        return first, second

    assert asyncio.run(twice()) == (0.0, 0.0)
