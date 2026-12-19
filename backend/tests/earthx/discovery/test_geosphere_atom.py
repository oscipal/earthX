"""The extractors of GeoSphere Austria and of INSPIRE ATOM service feeds (M5-21 plan §4, §5). Synthetic answers in the
form of the documentation [S]; nothing here reaches a source."""

from __future__ import annotations

import json
from typing import Any

import pytest

from earthx.catalog.registry import Maturity
from earthx.catalog.sources import AtomFilter, GeosphereFilter, SourceConfig, SourceProtocol
from earthx.discovery.atom import extract_dataset, feed_pages, group_entries, title_without_dates
from earthx.discovery.extract import Invalid, ShapeError, extractor_version
from earthx.discovery.geosphere import extract_resource, resource_key, resource_pages
from earthx.discovery.links import LinkRank
from earthx.discovery.stac import StacListing
from earthx.gateway import GatewayResponse, UpstreamError


def _source(protocol: SourceProtocol, endpoint: str, page: str | None, filter_: Any) -> SourceConfig:
    return SourceConfig(
        source_id="example",
        protocol=protocol,
        endpoint=endpoint,
        catalog_page=page,
        filter=filter_,
        max_requests_per_run=150,
        max_pages_per_run=None,
        rows_per_page=None,
        full_every_days=1,
        robots_exception=None,
        maturity=Maturity.STABLE,
        enabled=True,
        country="AT",
        dedupe_rank=1,
    )


GEOSPHERE = _source(
    SourceProtocol.GEOSPHERE,
    "https://api.example.org/v1",
    "https://hub.example.org/dataset/{id}",
    GeosphereFilter(("historical", "current"), "https://docs.example.org/licence"),
)
FEED_URL = "https://feeds.example.org/atom/describe/service?uuid=1"
ATOM = _source(
    SourceProtocol.INSPIRE_ATOM,
    "https://feeds.example.org/atom",
    "https://feeds.example.org/records/{id}",
    AtomFilter(FEED_URL, "Example Office"),
)


def _response(status: int, body: object = None) -> GatewayResponse:
    content = body if isinstance(body, bytes) else b"" if body is None else json.dumps(body).encode()
    return GatewayResponse(status, {}, content)


class Fake:
    """Answers by address; counts what was asked. An address it does not know answers 404 as the gateway raises it."""

    def __init__(self, answers: dict[str, GatewayResponse]) -> None:
        self.answers, self.asked = answers, []

    async def __call__(self, url: str, *, headers: Any = None, params: Any = None) -> GatewayResponse:
        self.asked.append(url)
        if url not in self.answers:
            raise UpstreamError(404)
        return self.answers[url]


async def _collect(pages: Any) -> list[tuple[str | None, Any]]:
    return [find async for page in pages for find in page]


# --- GeoSphere -----------------------------------------------------------------------------------------------------

LISTING = {
    "/grid/historical/spartacus-v2-1d-1km": {
        "type": "grid",
        "mode": "historical",
        "response_formats": ["netcdf", "geojson"],
        "url": "https://elsewhere.example.net/v1/grid/historical/spartacus-v2-1d-1km",
    },
    "/timeseries/current/tawes-v1-10min": {"type": "timeseries", "mode": "current", "response_formats": ["csv"]},
    "/grid/forecast/nwp-v1-1h-2500m": {"type": "grid", "mode": "forecast"},
    "../../etc/passwd": {"type": "grid", "mode": "historical"},
}
# The fields of a grid's metadata as Otto's capture of 28.11.2026 shows them; the values are synthetic.
METADATA = {
    "title": "SPARTACUS v2 daily 1 km",
    "type": "grid",
    "mode": "historical",
    "response_formats": ["netcdf", "geojson"],
    "crs": "EPSG:3416",
    "bbox": [46.3, 9.5, 49.1, 17.2],
    "bbox_outer": [46.2, 9.4, 49.2, 17.3],
    "grid_bounds": [107000.0, 286000.0, 693000.0, 576000.0],
    "spatial_resolution": [1000, 1000],
    "spatial_resolution_m": 1000,
    "spatial_resolution_unit": "m",
    "frequency": "1d",
    "start_time": "1961-01-01T00:00+00:00",
    "end_time": "2026-11-27T00:00+00:00",
    "parameters": [
        {"name": "TN", "long_name": "Minimum temperature", "desc": "Daily minimum", "unit": "degree_Celsius"},
        {"name": "RR", "long_name": "Precipitation", "desc": "Daily sum", "unit": "kg m-2"},
        {"name": "x"},
        "noise",
    ],
}


class TestGeosphere:
    @pytest.mark.anyio
    async def test_one_page_per_resource_of_the_chosen_modes_with_its_metadata(self) -> None:
        fetch = Fake(
            {
                "https://api.example.org/v1/datasets": _response(200, LISTING),
                "https://api.example.org/v1/grid/historical/spartacus-v2-1d-1km/metadata": _response(200, METADATA),
            }
        )
        listing = StacListing()
        pages = [page async for page in resource_pages(fetch, GEOSPHERE, listing)]
        assert all(len(page) == 1 for page in pages) and listing.complete
        finds = [find for page in pages for find in page]
        assert [key for key, _ in finds] == [
            None,
            "grid.historical.spartacus-v2-1d-1km",
            "timeseries.current.tawes-v1-10min",
        ]
        # The metadata address is built from the source's endpoint, never from the address in the answer.
        assert not any("elsewhere" in url for url in fetch.asked)
        assert "https://api.example.org/v1/grid/forecast/nwp-v1-1h-2500m/metadata" not in fetch.asked
        # A resource without metadata (404) is a find, the run goes on.
        assert finds[2][1]["metadata"] is None

    @pytest.mark.anyio
    async def test_a_server_error_on_the_metadata_ends_the_run(self) -> None:
        class Failing(Fake):
            async def __call__(self, url: str, *, headers: Any = None, params: Any = None) -> GatewayResponse:
                if url.endswith("/metadata"):
                    raise UpstreamError(503)
                return await super().__call__(url)

        fetch = Failing({"https://api.example.org/v1/datasets": _response(200, LISTING)})
        with pytest.raises(UpstreamError):
            await _collect(resource_pages(fetch, GEOSPHERE, StacListing()))

    @pytest.mark.anyio
    @pytest.mark.parametrize("answer", [_response(500), _response(200, b"<html>"), _response(200, [LISTING])])
    async def test_a_list_of_another_shape_ends_the_run(self, answer: GatewayResponse) -> None:
        with pytest.raises(ShapeError):
            await _collect(
                resource_pages(Fake({"https://api.example.org/v1/datasets": answer}), GEOSPHERE, StacListing())
            )

    def test_a_resource(self) -> None:
        found = extract_resource(
            "grid.historical.spartacus-v2-1d-1km", {"listing": {}, "metadata": METADATA}, GEOSPHERE
        )
        assert found.title == "SPARTACUS v2 daily 1 km" and found.publisher == "GeoSphere Austria"
        assert found.source_url == "https://hub.example.org/dataset/spartacus-v2-1d-1km"
        assert found.source_rank == LinkRank.CATALOGUE_PAGE
        assert "Minimum temperature (degree_Celsius)" in found.description and "frequency 1d" in found.description
        assert found.temporal == ("1961-01-01T00:00+00:00", "2026-11-27T00:00+00:00")
        assert (found.data_kind, found.delivery, found.account) == ("raster", "service", "none")
        assert found.licence_statements == ("https://docs.example.org/licence",)
        assert "resolution 1000 m" in found.description
        assert found.extent_known and found.bbox == (9.5, 46.3, 17.2, 49.1)

    @pytest.mark.parametrize(
        ("bbox", "box"),
        [
            ([46.3, 9.5, 49.1, 17.2], (9.5, 46.3, 17.2, 49.1)),  # south, west, north, east
            ([9.5, 46.3, 17.2, 49.1], (9.5, 46.3, 17.2, 49.1)),  # west, south, east, north
            ([12.0, 9.0, 48.0, 47.0], None),  # meets Austria in both orders: no order is guessed
            ([8.5, 8.5, 49.0, 49.0], (8.5, 8.5, 49.0, 49.0)),  # both orders give the same box
            ([-30.0, 100.0, -20.0, 110.0], None),  # meets Austria in neither
            ([107000.0, 286000.0, 693000.0, 576000.0], None),  # metres, no degrees
            ([46.3, 9.5, 49.1], None),
            ("46.3,9.5,49.1,17.2", None),
            ([46.3, 9.5, True, 17.2], None),
        ],
    )
    def test_the_order_of_the_box_is_the_one_that_meets_austria(self, bbox: object, box: object) -> None:
        found = extract_resource(
            "grid.historical.x", {"listing": {}, "metadata": {**METADATA, "bbox": bbox}}, GEOSPHERE
        )
        assert found.bbox == box and found.extent_known is (box is not None)

    def test_the_stations_give_the_box_by_their_named_coordinates(self) -> None:
        stations = [
            {"id": "1", "name": "A", "lat": 47.0, "lon": 10.0, "altitude": None, "is_active": True},
            {"id": "2", "name": "B", "lat": 48.5, "lon": 16.4, "altitude": 170.0, "is_active": False},
            {"id": "3", "name": "C", "lat": 95.0, "lon": 16.4},
            {"id": "4", "name": "D", "lat": "48", "lon": 16.4},
            "noise",
        ]
        metadata = {"title": "TAWES", "id_type": "Station", "stations": stations, "parameters": []}
        found = extract_resource("station.historical.klima-v2-1d", {"listing": {}, "metadata": metadata}, GEOSPHERE)
        assert found.bbox == (10.0, 47.0, 16.4, 48.5) and found.data_kind == "table"
        bare = {**metadata, "stations": [], "bbox": [46.3, 9.5, 49.1, 17.2]}
        assert extract_resource("station.historical.x", {"listing": {}, "metadata": bare}, GEOSPHERE).bbox is None

    def test_a_time_series_is_a_table(self) -> None:
        found = extract_resource("timeseries.current.t", {"listing": {}, "metadata": METADATA}, GEOSPHERE)
        assert found.data_kind == "table"

    @pytest.mark.parametrize(
        "document",
        [
            {"listing": {}, "metadata": None},
            {"listing": {}, "metadata": {"title": " "}},
            {"listing": {}, "metadata": {"title": 7}},
            {"listing": [], "metadata": METADATA},
        ],
    )
    def test_a_resource_without_title(self, document: dict[str, Any]) -> None:
        with pytest.raises(Invalid, match="no_title"):
            extract_resource("grid.historical.x", document, GEOSPHERE)

    def test_without_a_catalogue_page_there_is_no_link(self) -> None:
        source = _source(SourceProtocol.GEOSPHERE, GEOSPHERE.endpoint, None, GEOSPHERE.filter)
        with pytest.raises(Invalid, match="no_link"):
            extract_resource("grid.historical.x", {"listing": {}, "metadata": METADATA}, source)

    def test_huge_metadata_are_bounded(self) -> None:
        metadata = {**METADATA, "parameters": [{"long_name": "P" * 500, "unit": "u" * 100}] * 500, "end_time": "9" * 99}
        found = extract_resource("grid.historical.x", {"listing": {}, "metadata": metadata}, GEOSPHERE)
        assert found.description.count("; ") == 39 and found.temporal == ("1961-01-01T00:00+00:00", None)

    @pytest.mark.parametrize(
        ("path", "key"),
        [
            ("/grid/historical/a-1", "grid.historical.a-1"),
            ("/grid/historical/A", None),
            ("/grid/historical", None),
            ("/grid/historical/a/b", None),
            ("grid/historical/a", None),
            (7, None),
        ],
    )
    def test_the_key_of_a_resource(self, path: object, key: str | None) -> None:
        assert resource_key(path) == key


# --- INSPIRE ATOM --------------------------------------------------------------------------------------------------


def _entry(title: str, code: str | None, updated: str, **extra: str) -> str:
    identifier = (
        f"<inspire_dls:spatial_dataset_identifier_code>{code}</inspire_dls:spatial_dataset_identifier_code>"
        f"<inspire_dls:spatial_dataset_identifier_namespace>{extra.get('ns', 'https://feeds.example.org')}"
        "</inspire_dls:spatial_dataset_identifier_namespace>"
        if code
        else ""
    )
    return (
        f"<entry><title>{title}</title><updated>{updated}</updated>{identifier}"
        f"<summary type='html'>&lt;p&gt;Elevation model of the country.&lt;/p&gt;</summary>"
        f"<rights>{extra.get('rights', 'CC BY 4.0')}</rights>"
        f"<georss:polygon>{extra.get('polygon', '46.4 9.5 46.4 17.2 49.0 17.2 49.0 9.5 46.4 9.5')}</georss:polygon>"
        "<link rel='alternate' type='application/atom+xml' href='https://feeds.example.org/atom/dataset?id=1'/>"
        "<link rel='describedby' type='application/xml' href='https://feeds.example.org/csw?id=1'/>"
        f"{extra.get('links', '')}</entry>"
    )


def _feed(*entries: str, rights: str = "Open", title: str = "ALS EL Höhendaten") -> bytes:
    return (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:georss='http://www.georss.org/georss'"
        " xmlns:inspire_dls='http://inspire.ec.europa.eu/schemas/inspire_dls/1.0'>"
        f"<title>{title}</title><rights>{rights}</rights>"
        "<author><name>Jane Doe</name><email>jane@example.org</email></author>" + "".join(entries) + "</feed>"
    ).encode()


async def _finds(feed: bytes) -> dict[str | None, Any]:
    finds = await _collect(feed_pages(Fake({FEED_URL: _response(200, feed)}), ATOM, StacListing()))
    return dict(finds)


class TestAtom:
    @pytest.mark.anyio
    async def test_the_states_of_a_dataset_are_one_find(self) -> None:
        finds = await _finds(
            _feed(
                _entry("ALS DTM Höhenraster 1m Stichtag 15.09.2021", "dtm-at", "2021-10-01T00:00:00Z"),
                _entry("ALS DTM Höhenraster 1m Stichtag 15.09.2025", "dtm-at", "2025-10-01T00:00:00Z"),
                _entry("ALS DSM Höhenraster 1m Stichtag 15.09.2025", "dsm-at", "2025-10-01T00:00:00Z"),
            )
        )
        assert sorted(finds) == ["dsm-at", "dtm-at"]
        found = extract_dataset("dtm-at", finds["dtm-at"], ATOM)
        assert found.title == "ALS DTM Höhenraster 1m Stichtag"
        assert "States: 2021-09-15, 2025-09-15." in found.description
        assert found.description.startswith("Elevation model of the country.")
        assert found.identifier == "dtm-at" and found.publisher == "Example Office"
        assert found.bbox == (9.5, 46.4, 17.2, 49.0) and found.extent_known
        assert found.licence_statements == ("CC BY 4.0", "Open")
        # The CSW record is no page for people; the record page of the source is the link.
        assert found.source_url == "https://feeds.example.org/records/dtm-at"
        assert [d.href for d in found.distributions] == ["https://feeds.example.org/atom/dataset?id=1"]
        assert "jane" not in json.dumps(found.to_document()).lower()

    @pytest.mark.anyio
    async def test_without_an_identifier_the_title_without_dates_groups(self) -> None:
        finds = await _finds(
            _feed(
                _entry("Orthophoto 2023-05-01", None, "2023-06-01T00:00:00Z"),
                _entry("Orthophoto 2024-05-01", None, "2024-06-01T00:00:00Z"),
            )
        )
        (key,) = finds
        assert key.startswith("t-") and finds[key]["count"] == 2
        with pytest.raises(Invalid, match="no_link"):
            # Without a code there is no record page, and the entry names no page of its own.
            extract_dataset(key, finds[key], ATOM)

    @pytest.mark.anyio
    async def test_a_page_for_people_in_the_entry_is_the_link(self) -> None:
        page = "<link rel='describedby' type='text/html' href='https://feeds.example.org/metadata/dtm-at'/>"
        finds = await _finds(_feed(_entry("DTM", "dtm-at", "2025-10-01T00:00:00Z", links=page)))
        found = extract_dataset("dtm-at", finds["dtm-at"], ATOM)
        assert (found.source_url, found.source_rank) == ("https://feeds.example.org/metadata/dtm-at", 2)

    @pytest.mark.anyio
    async def test_tiles_of_one_dataset_are_one_find_named_after_the_feed(self) -> None:
        # A feed that names one dataset identifier in all its entries, one per tile, model and reference date. (M5-21
        # §8 read the BEV feed so; Otto's check of 19.12.2026 found a code per entry, see test_atom_series.py.)
        entries = [
            _entry(
                f"ALS {model} CRS3035RES50000mN{north}E4800000 Höhenraster 1m Stichtag 15.09.{year}",
                "https://data.example.org/id/als-el",
                f"{year}-10-01T00:00:00Z",
                polygon=f"{lat} 9.5 {lat} 10.0 {lat + 0.5} 10.0 {lat + 0.5} 9.5 {lat} 9.5",
            )
            for model in ("DTM", "DSM")
            for year in range(2019, 2026)
            for north, lat in ((2650000, 46.5), (2700000, 48.5))
        ]
        finds = await _finds(_feed(*entries))
        (key,) = finds
        # A code that is a URI groups by its hash; it gives no record page, so the entry needs a page of its own.
        assert key.startswith("c-") and finds[key]["count"] == 28 and finds[key]["titles_total"] == 4
        assert len(json.dumps(finds[key])) < 20_000
        page = "<link rel='describedby' type='text/html' href='https://feeds.example.org/metadata/als'/>"
        entries = [entry.replace("</entry>", page + "</entry>") for entry in entries]
        found = extract_dataset(key, (await _finds(_feed(*entries)))[key], ATOM)
        assert found.title == "ALS EL Höhendaten" and found.bbox == (9.5, 46.5, 10.0, 49.0)
        assert "Entries in the download service: 28." in found.description
        assert "States: 2019-09-15, 2020-09-15" in found.description and found.description.endswith("2025-09-15.")
        assert found.data_kind == "service" and found.identifier is None

    def test_one_code_in_two_namespaces_is_two_datasets(self) -> None:
        entries = [
            {"title": "A", "updated": None, "code": "x", "namespace": "https://a.example.org"},
            {"title": "B", "updated": None, "code": "x", "namespace": "https://b.example.org"},
        ]
        assert len(group_entries(entries)) == 2

    @pytest.mark.anyio
    async def test_an_entry_without_title_counts_without_a_key(self) -> None:
        finds = await _collect(
            feed_pages(
                Fake({FEED_URL: _response(200, _feed("<entry><updated>2025</updated></entry>"))}), ATOM, StacListing()
            )
        )
        assert finds == [(None, {})]

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "body",
        [
            b"no xml",
            b"<rss/>",
            b"<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><feed xmlns='http://www.w3.org/2005/Atom'>&a;</feed>",
        ],
    )
    async def test_a_feed_of_another_shape_or_with_entities_ends_the_run(self, body: bytes) -> None:
        with pytest.raises(ShapeError):
            await _finds(body)

    @pytest.mark.anyio
    async def test_a_feed_that_answers_an_error_ends_the_run(self) -> None:
        with pytest.raises(ShapeError):
            await _collect(feed_pages(Fake({FEED_URL: _response(204)}), ATOM, StacListing()))

    @pytest.mark.anyio
    @pytest.mark.parametrize("polygon", ["46.4 9.5 46.4", "a b c d", "95 9.5 96 10 97 11 98 12", ""])
    async def test_a_position_off_the_globe_gives_no_box(self, polygon: str) -> None:
        finds = await _finds(_feed(_entry("DTM", "x", "2025-10-01T00:00:00Z", polygon=polygon)))
        found = extract_dataset("x", finds["x"], ATOM)
        assert found.bbox is None and not found.extent_known

    @pytest.mark.anyio
    async def test_a_georss_box_gives_its_box(self) -> None:
        box = "<georss:box>46.4 9.5 49.0 17.2</georss:box>"
        entry = _entry("DTM", "x", "2025-10-01T00:00:00Z", polygon="").replace("<georss:polygon></georss:polygon>", box)
        finds = await _finds(_feed(entry))
        assert extract_dataset("x", finds["x"], ATOM).bbox == (9.5, 46.4, 17.2, 49.0)

    @pytest.mark.parametrize(
        "document",
        [{"entries": []}, {"entries": "x"}, {"entries": [7]}, {}],
    )
    def test_a_find_of_another_shape(self, document: dict[str, Any]) -> None:
        with pytest.raises(Invalid, match="shape"):
            extract_dataset("x", document, ATOM)

    @pytest.mark.parametrize(
        ("title", "plain"),
        [
            ("ALS DTM Stichtag 15.09.2022", "ALS DTM Stichtag"),
            ("Orthophoto 2023-05-01T00:00:00Z", "Orthophoto"),
            ("Model - 2020-01-01", "Model"),
            ("Version 2.1", "Version 2.1"),
        ],
    )
    def test_the_title_without_dates(self, title: str, plain: str) -> None:
        assert title_without_dates(title) == plain


def test_every_protocol_has_its_own_extractor_version() -> None:
    versions = {extractor_version(GEOSPHERE), extractor_version(ATOM)}
    assert len(versions) == 2
