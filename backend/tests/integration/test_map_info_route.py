"""T-C: the click on a listed entry's map image (A13 plan §4, §11; adr/0039 §4.3).

Rows under ``example.org`` on the rolled-back connection of the tests; the reader and the turns are fakes that answer like
a source and note what they were asked. The answers come from ``tests/fixtures/display/info``. Nothing is asked of a
service.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field, replace
from pathlib import Path

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.access.feature_info import feature_info
from earthx.access.map_images import Refused
from earthx.api.map_image_route import MapImages, router
from earthx.catalog.display import DisplayRules
from earthx.catalog.display_tiles import Tile
from earthx.logging import RequestIdMiddleware
from earthx.readers.mapimage import MapImage, MapImageUnavailable
from tests.integration.listed_rows import AsyncFace
from tests.integration.test_map_image_route import TERMS, _shown

FIXTURES = Path(__file__).parents[1] / "fixtures" / "display" / "info"
RULES = DisplayRules(paid_offer=False)
INSIDE = "10/544/355/17/230"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
GEOJSON = MapImage(200, "application/geo+json", (FIXTURES / "geojson.json").read_bytes(), "max-age=60")
HOST = "maps.example.org"


@dataclass
class _Reader:
    answer: MapImage | MapImageUnavailable = GEOJSON
    asked: list[tuple[str, frozenset[str]]] = field(default_factory=list)

    async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
        self.asked.append((url, hosts))
        if isinstance(self.answer, MapImageUnavailable):
            raise self.answer
        return self.answer

    async def aclose(self) -> None:
        return None


@dataclass
class _Turns:
    wait: float | Exception = 0.0
    taken: list[tuple[str, float, float]] = field(default_factory=list)

    async def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        self.taken.append((host, interval_s, max_wait_s))
        if isinstance(self.wait, Exception):
            raise self.wait
        return self.wait


@dataclass
class _Rig:
    client: TestClient
    reader: _Reader
    turns: _Turns
    slept: list[float]

    def get(self, place: str = INSIDE, entry: str = "entry-a"):  # noqa: ANN201
        return self.client.get(f"/listed/{entry}/info/{place}")


def _rig(conn: psycopg.Connection, reader: _Reader | None = None, *, rules: DisplayRules = RULES,
         blocked: frozenset[str] = frozenset(), turns: _Turns | None = None) -> _Rig:
    reader, turns, slept = reader or _Reader(), turns or _Turns(), []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    app = FastAPI()
    app.include_router(router)
    app.state.earthx_map_images = MapImages(
        AsyncFace(conn), TERMS, rules, blocked, _Reader(MapImage(200, "image/png", PNG)),  # type: ignore[arg-type]
        info_reader=reader, turns=turns, sleep=sleep)  # type: ignore[arg-type]
    return _Rig(TestClient(app), reader, turns, slept)


def _offered(conn: psycopg.Connection, dataset_id: str = "entry-a", *, info: str = "offered", **block: object) -> None:
    _shown(conn, dataset_id, **block)
    conn.execute(
        "UPDATE public.earthx_listed_display SET info_endpoint = endpoint || '&map=/srv/water.map', info_layers = 'rivers,lakes', "
        "info_format = 'application/json', info_state = %s, info_checked_at = now() WHERE dataset_id = %s",
        (info, dataset_id),
    )


def test_an_offered_block_answers_with_rows_and_nothing_of_the_source(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn)
    response = rig.get()
    assert response.status_code == 200
    assert response.json() == {"features": [{"layer": "rivers", "rows": [
        {"name": "name", "value": "Example Brook"}, {"name": "length_km", "value": "12.5"}, {"name": "class", "value": ""}]}]}
    assert response.headers["x-earthx-source"] == "service" and response.headers["cache-control"] == "private, max-age=60"
    url, hosts = rig.reader.asked[0]
    assert url.startswith(f"https://{HOST}/ows?") and "map=/srv/water.map" in url
    for key in ("QUERY_LAYERS=rivers,lakes", "INFO_FORMAT=application/json", "FEATURE_COUNT=5", "I=17", "J=230", "WIDTH=256"):
        assert key in url
    assert hosts == {HOST, "legend.example.org"}
    assert HOST not in response.text and HOST not in json.dumps(dict(response.headers))


def test_while_wms_is_off_the_click_is_not_answered_and_no_source_is_asked(conn: psycopg.Connection) -> None:
    """A20: even a block that offers the click answers ``404`` while the switch is off."""
    _offered(conn)
    rig = _rig(conn, rules=replace(RULES, show_wms=False))
    assert rig.get().status_code == 404
    assert rig.reader.asked == [] and rig.turns.taken == []


def test_a_place_without_features_is_an_answer_not_a_failure(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, _Reader(MapImage(200, "application/json", (FIXTURES / "empty.json").read_bytes())))
    assert rig.get().json() == {"features": []}


def test_the_form_of_qgis_is_read_under_text_xml(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, _Reader(MapImage(200, "text/xml; charset=utf-8", (FIXTURES / "qgis.xml").read_bytes())))
    assert rig.get().json() == {"features": [{"layer": "rivers", "rows": [
        {"name": "name", "value": "Example Brook"}, {"name": "class", "value": "3"}]}]}


def test_nothing_is_kept_in_the_server(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn)
    assert rig.get().status_code == 200 and rig.get().status_code == 200
    assert len(rig.reader.asked) == 2


@pytest.mark.parametrize("state", ["failed", None])
def test_a_block_that_does_not_offer_the_click_has_none(conn: psycopg.Connection, state: str | None) -> None:
    _offered(conn)
    conn.execute("UPDATE public.earthx_listed_display SET info_state = %s", (state,))
    rig = _rig(conn)
    assert rig.get().status_code == 404 and rig.reader.asked == [] and rig.turns.taken == []
    assert rig.client.get("/listed/entry-a/map/10/544/355").status_code == 200  # the image stays


def test_k5_has_no_click_even_if_the_block_was_offered(conn: psycopg.Connection) -> None:
    """F1 = 1: for K5 only the unchanged image is allowed (KLAERUNGEN B11)."""
    _offered(conn, licence="lic-k5", tier="display_unmodified")
    rig = _rig(conn)
    assert rig.get().status_code == 404 and rig.reader.asked == []
    assert rig.client.get("/listed/entry-a/map/10/544/355").status_code == 200


def test_k4_has_the_click_only_without_a_paid_offer(conn: psycopg.Connection) -> None:
    _offered(conn, licence="lic-k4")
    assert _rig(conn).get().status_code == 200
    rig = _rig(conn, rules=replace(RULES, paid_offer=True))
    assert rig.get().status_code == 404 and rig.reader.asked == []


@pytest.mark.parametrize(
    ("entry_state", "block"),
    [
        ("link_hidden", {}), ("in_review", {}), ("needs_rule", {}),
        ("published", {"state": "display_review"}), ("published", {"state": "display_hidden"}),
        ("published", {"licence": "lic-k6"}), ("published", {"licence": "unknown-licence"}),
    ],
)
def test_no_click_where_the_entry_or_its_block_may_not_be_shown(
    conn: psycopg.Connection, entry_state: str, block: dict
) -> None:
    _offered(conn, **block)
    conn.execute("UPDATE public.earthx_listed_entry SET state = %s WHERE dataset_id = 'entry-a'", (entry_state,))
    rig = _rig(conn)
    assert rig.get().status_code == 404 and rig.reader.asked == []


def test_a_blocked_host_has_no_click(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, blocked=frozenset({HOST}))
    assert rig.get().status_code == 404 and rig.reader.asked == [] and rig.turns.taken == []


def test_a_tombstone_is_gone_and_an_unknown_entry_is_not_found(conn: psycopg.Connection) -> None:
    _offered(conn, "entry-gone")
    conn.execute(
        "UPDATE public.earthx_listed_entry SET state = 'tombstone', removed_reason = 'provider_request', "
        "removed_on = '2026-11-29', content = NULL, content_sha256 = NULL, sort_title = NULL, footprint = NULL, "
        "time_span = NULL, regions = NULL, keywords = NULL, data_kind = NULL, category = NULL, account = NULL, "
        "delivery = NULL, publisher = NULL, link_host = NULL, license_ref = NULL WHERE dataset_id = 'entry-gone'"
    )
    rig = _rig(conn)
    assert rig.get(entry="entry-gone").status_code == 410 and rig.get(entry="entry-none").status_code == 404
    assert rig.reader.asked == []


@pytest.mark.parametrize("place", ["5/17/11/3/3", "17/69632/45440/3/3", "10/100/355/3/3"])
def test_a_place_where_the_block_shows_nothing_is_empty_and_asks_no_one(conn: psycopg.Connection, place: str) -> None:
    _offered(conn)
    rig = _rig(conn)
    assert rig.get(place).status_code == 204 and rig.reader.asked == [] and rig.turns.taken == []


@pytest.mark.parametrize(
    "place",
    ["25/0/0/0/0", "2/4/0/0/0", "2/0/-1/0/0", "10/544/355/256/0", "10/544/355/0/256", "10/544/355/-1/0", "10/544/355/x/0"],
)
def test_a_place_off_the_grid_or_the_tile_is_not_found(conn: psycopg.Connection, place: str) -> None:
    _offered(conn)
    rig = _rig(conn)
    assert rig.get(place).status_code in (404, 422) and rig.reader.asked == [] and rig.turns.taken == []


_BAD_ANSWERS = [
    (MapImage(200, "text/xml", (FIXTURES / "exception.xml").read_bytes()), "service_exception"),
    (MapImage(200, "application/json", (FIXTURES / "exception.xml").read_bytes()), "service_exception"),
    (MapImage(500, None, b""), "http_500"),
    (MapImage(404, None, b""), "http_404"),
    (MapImage(429, None, b""), "http_429"),
    (MapImage(200, "image/png", b"\x89PNG\r\n\x1a\n"), "info_type"),
    (MapImage(200, "application/json", b"not json at all"), "info_unparsed"),
    (MapImage(200, "application/json", b"[" * 50 + b"]" * 50), "info_unparsed"),
    (MapImage(200, "text/plain", b"free text, no pairs"), "info_unparsed"),
    (MapImage(200, "text/xml; charset=utf-7", b"<a>+2AA-</a>"), "info_unparsed"),
    (MapImage(200, "application/json", b" " * (1024 * 1024 + 1)), "too_large"),
    (MapImageUnavailable("robots"), "robots"),
    (MapImageUnavailable("too_large"), "too_large"),
    (MapImageUnavailable("host_resting"), "host_resting"),
    (MapImageUnavailable("timeout"), "timeout"),
]


@pytest.mark.parametrize(("answer", "reason"), _BAD_ANSWERS)
def test_a_source_that_gave_nothing_to_read_is_a_code_with_its_reason(
    answer: MapImage | MapImageUnavailable, reason: str
) -> None:
    from earthx.catalog.display import DisplayKind  # noqa: PLC0415
    from earthx.catalog.display_tiles import BlockAddress  # noqa: PLC0415

    block = BlockAddress(DisplayKind.MAP_WMS, f"https://{HOST}/ows?SERVICE=WMS&VERSION=1.3.0", "1.3.0", "rivers",
                         info_endpoint=f"https://{HOST}/ows?SERVICE=WMS&VERSION=1.3.0", info_layers="rivers",
                         info_format="application/json")

    async def fetch(url: str) -> MapImage:
        if isinstance(answer, MapImageUnavailable):
            raise answer
        return answer

    result = asyncio.run(feature_info(block, Tile(10, 544, 355), 1, 1, fetch, RULES))
    assert result == Refused(502, reason)


@pytest.mark.parametrize(("answer", "_"), _BAD_ANSWERS)
def test_a_source_that_gave_nothing_to_read_is_bad_gateway_without_its_words(
    conn: psycopg.Connection, answer: MapImage | MapImageUnavailable, _: str, caplog: pytest.LogCaptureFixture
) -> None:
    _offered(conn)
    with caplog.at_level("DEBUG"):
        response = _rig(conn, _Reader(answer)).get()
    assert response.status_code == 502 and response.content == b""
    assert "secret layer text" not in response.text and "ServiceException" not in response.text
    assert "secret layer text" not in caplog.text and HOST not in caplog.text


def test_a_reader_that_breaks_on_an_answer_is_bad_gateway_not_a_trace(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def breaks(*args: object, **kwargs: object) -> None:
        raise UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")

    monkeypatch.setattr("earthx.access.feature_info.read_info", breaks)
    _offered(conn)
    response = _rig(conn).get()
    assert response.status_code == 502 and response.content == b""


def test_a_crowded_host_is_told_to_wait_and_is_not_asked(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, turns=_Turns(wait=3.2))
    response = rig.get()
    assert response.status_code == 429 and response.headers["retry-after"] == "4" and response.content == b""
    assert rig.reader.asked == []
    # the turn of the queries has a key of its own, so tiles do not wait for it, and the rules of the file
    assert rig.turns.taken == [(f"{HOST}.info.invalid", 1.0, 2.0)]


def test_a_turn_within_the_longest_wait_is_waited_for(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, turns=_Turns(wait=1.5))
    assert rig.get().status_code == 200 and rig.slept == [1.5] and len(rig.reader.asked) == 1


def test_a_free_turn_is_not_waited_for(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn)
    assert rig.get().status_code == 200 and rig.slept == []


def test_a_rate_limit_of_the_source_is_not_tried_again(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, _Reader(MapImage(429, None, b"")))
    assert rig.get().status_code == 502 and len(rig.reader.asked) == 1


def test_a_failed_shared_turn_is_bad_gateway_and_asks_no_one(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, turns=_Turns(wait=psycopg.OperationalError("postgres is away")))
    assert rig.get().status_code == 502 and rig.reader.asked == []


def test_without_the_reader_of_the_click_the_route_is_unavailable(conn: psycopg.Connection) -> None:
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get(f"/listed/entry-a/info/{INSIDE}").status_code == 503
    app.state.earthx_map_images = MapImages(AsyncFace(conn), TERMS, RULES, frozenset(), _Reader())  # type: ignore[arg-type]
    assert TestClient(app).get(f"/listed/entry-a/info/{INSIDE}").status_code == 503


def test_the_access_log_names_no_entry_and_no_place(
    conn: psycopg.Connection, access_log_lines: list[str]
) -> None:
    _offered(conn)
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    app.include_router(router)
    app.state.earthx_map_images = MapImages(
        AsyncFace(conn), TERMS, RULES, frozenset(), _Reader(), info_reader=_Reader(), turns=_Turns())  # type: ignore[arg-type]
    assert TestClient(app).get(f"/listed/entry-a/info/{INSIDE}").status_code == 200
    assert [json.loads(line)["path"] for line in access_log_lines] == ["/listed/{listedID}/info/{z}/{x}/{y}/{i}/{j}"]
    # Only the fields a name or a place could land in: `request_id` (random hex), `timestamp` and
    # `duration_ms` (measured) can hold "544" or "230" by chance without the code being wrong.
    for raw in access_log_lines:
        fields = json.loads(raw)
        assert isinstance(fields["duration_ms"], int | float)
        carried = json.dumps({k: v for k, v in fields.items() if k not in {"request_id", "timestamp", "duration_ms"}})
        assert "entry-a" not in carried and "544" not in carried and "230" not in carried


# --- at most so many at once ----------------------------------------------------------------------------------------


def _service(limit: int, reader: object, turns: _Turns | None = None) -> MapImages:
    service = MapImages(None, TERMS, replace(RULES, info_concurrent=limit), frozenset(), _Reader(),
                        info_reader=reader, turns=turns or _Turns())  # type: ignore[arg-type]
    service._hosts = (service.clock(), frozenset({HOST}))
    return service


def test_at_most_the_queries_of_the_rules_run_at_once_in_a_process() -> None:
    release = asyncio.Event()

    class Slow:
        started = 0

        async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
            self.started += 1
            await release.wait()
            return GEOJSON

    async def run() -> tuple[list[object], int]:
        slow = Slow()
        service = _service(2, slow)
        url = f"https://{HOST}/ows?x=1"
        tasks = [asyncio.create_task(service.ask(url)) for _ in range(3)]
        await asyncio.sleep(0.05)
        release.set()
        return await asyncio.gather(*tasks, return_exceptions=True), slow.started

    results, started = asyncio.run(run())
    busy = [r for r in results if isinstance(r, MapImageUnavailable)]
    assert started == 2 and len(busy) == 1 and busy[0].reason == "busy" and busy[0].retry_after_s == 1.0
    assert sum(isinstance(r, MapImage) for r in results) == 2


def test_a_query_that_failed_gives_its_place_back() -> None:
    async def run() -> MapImage:
        service = _service(1, _Reader(MapImageUnavailable("timeout")))
        with pytest.raises(MapImageUnavailable):
            await service.ask(f"https://{HOST}/ows?x=1")
        service.info_reader = _Reader()  # type: ignore[assignment]
        return await service.ask(f"https://{HOST}/ows?x=1")

    assert asyncio.run(run()).status == 200


def test_the_click_has_a_reader_of_its_own_policy_and_shares_the_turns_of_the_tiles() -> None:
    """A13 §4.2: 1 MB and ten seconds for the query, two megabytes and fifteen for a tile; one coordinator for both."""
    from earthx.api.map_image_route import open_map_images  # noqa: PLC0415

    async def run() -> tuple[tuple[int, float], tuple[int, float], bool]:
        async with open_map_images(object(), {}) as service:
            hosts = frozenset({HOST})
            assert service.info_reader is not None and service.info_reader is not service.reader
            tile, click = service.reader._policy_for(hosts), service.info_reader._policy_for(hosts)
            return ((tile.max_response_bytes, tile.read_timeout_s), (click.max_response_bytes, click.read_timeout_s),
                    service.turns is not None)

    tile, click, shared = asyncio.run(run())
    assert tile == (2 * 1024 * 1024, 15.0) and click == (RULES.max_info_bytes, 10.0) and shared


def test_a_crowd_in_the_process_is_told_to_wait_a_second_and_asks_no_one(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, rules=replace(RULES, info_concurrent=0))
    response = rig.get()
    assert response.status_code == 429 and response.headers["retry-after"] == "1"
    assert rig.reader.asked == [] and rig.turns.taken == []


def test_a_turn_exactly_at_the_longest_wait_is_still_waited_for(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn, turns=_Turns(wait=2.0))
    assert rig.get().status_code == 200 and rig.slept == [2.0]


def test_what_the_browser_adds_to_the_address_changes_nothing_of_the_query(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn)
    plain = rig.get()
    tricked = rig.client.get(f"/listed/entry-a/info/{INSIDE}?I=999&QUERY_LAYERS=x&url=https://elsewhere.example.net/&BBOX=0")
    assert plain.status_code == tricked.status_code == 200
    assert rig.reader.asked[0] == rig.reader.asked[1] and "elsewhere" not in rig.reader.asked[1][0]


def test_an_identifier_over_the_longest_is_not_found(conn: psycopg.Connection) -> None:
    _offered(conn)
    rig = _rig(conn)
    assert rig.get(entry="x" * 257).status_code == 404 and rig.reader.asked == []


def test_the_query_never_waits_longer_than_its_deadline(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    class Hangs(_Reader):
        async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
            await asyncio.sleep(60)
            return GEOJSON

    monkeypatch.setattr("earthx.api.map_image_route.INFO_DEADLINE_S", 0.05)
    _offered(conn)
    response = _rig(conn, Hangs()).get()
    assert response.status_code == 502 and response.content == b""


def test_a_click_that_is_given_up_gives_its_place_back() -> None:
    started = asyncio.Event()

    class Slow:
        async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
            started.set()
            await asyncio.sleep(60)
            return GEOJSON

    async def run() -> int:
        service = _service(1, Slow())
        task = asyncio.create_task(service.ask(f"https://{HOST}/ows?x=1"))
        await started.wait()
        assert service._asking == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return service._asking

    assert asyncio.run(run()) == 0


@pytest.mark.parametrize("host", ["maps.example.org", "xn--mnchen-3ya.example.org", "a" * 63 + ".example.org"])
def test_the_key_of_the_turn_of_queries_is_a_name_the_coordinator_takes(host: str) -> None:
    from earthx.api.map_image_route import info_key  # noqa: PLC0415
    from earthx.gateway import normalize_host  # noqa: PLC0415

    assert normalize_host(info_key(host)) == f"{host}.info.invalid"
