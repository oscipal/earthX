"""The seed of the harvest, ``backend/catalog/sources/`` (M5-19 plan §4.1, F7)."""

from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.listed import load_regions
from earthx.catalog.sources import (
    CkanFilter,
    RobotsException,
    SourceProtocol,
    StacFilter,
    read_source,
    read_sources,
)
from earthx.discovery.links import checked_link

STAC = """\
source_id: example-stac
protocol: stac-api
endpoint: https://stac.example.org/api/v1
catalog_page: https://stac.example.org/browser/#/collections/{id}
filter:
  collection_prefixes: []
max_requests_per_run: 20
max_pages_per_run: null
rows_per_page: null
full_every_days: 1
robots_exception: null
maturity: stable
enabled: true
country: null
dedupe_rank: 1
"""


def _write(tmp_path: Path, text: str, name: str = "example-stac.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


class TestRegisters:
    """M5-21 plan §3.1: the STAC Index is a register; its finds are sources, never listed entries."""

    def test_the_stac_index_is_a_register_without_filter_or_page(self) -> None:
        source = read_sources()["stac-index"]
        assert source.protocol is SourceProtocol.STAC_INDEX and source.protocol.register
        assert source.catalog_page is None and source.host == "stacindex.org"
        assert not any(p.register for p in SourceProtocol if p is not SourceProtocol.STAC_INDEX)

    def test_a_register_takes_no_filter_and_no_catalogue_page(self, tmp_path: Path) -> None:
        text = STAC.replace("example-stac", "example-index").replace("protocol: stac-api", "protocol: stac-index")
        with pytest.raises(EntryFileError, match="catalog_page of a register is null"):
            read_source(_write(tmp_path, text, "example-index.yaml"))
        text = text.replace("catalog_page: https://stac.example.org/browser/#/collections/{id}", "catalog_page: null")
        with pytest.raises(EntryFileError, match=r"filter of a stac-index source is \{\}"):
            read_source(_write(tmp_path, text, "example-index.yaml"))
        text = text.replace("filter:\n  collection_prefixes: []", "filter: {}")
        assert read_source(_write(tmp_path, text, "example-index.yaml")).protocol is SourceProtocol.STAC_INDEX


class TestGeosphereAndAtom:
    """M5-21 plan §4, §5: the filters of the two new protocols."""

    @staticmethod
    def _text(protocol: str, endpoint: str, filter_text: str) -> str:
        return (
            STAC.replace("example-stac", "example-new")
            .replace("protocol: stac-api", f"protocol: {protocol}")
            .replace("endpoint: https://stac.example.org/api/v1", f"endpoint: {endpoint}")
            .replace("catalog_page: https://stac.example.org/browser/#/collections/{id}", "catalog_page: null")
            .replace("filter:\n  collection_prefixes: []", filter_text)
        )

    def test_the_released_files(self) -> None:
        sources = read_sources()
        geosphere, atom = sources["geosphere"], sources["bev-atom"]
        assert geosphere.protocol is SourceProtocol.GEOSPHERE and geosphere.filter.modes == ("historical", "current")
        assert geosphere.host == "dataset.api.hub.geosphere.at"
        assert atom.protocol is SourceProtocol.INSPIRE_ATOM and atom.filter.publisher == "BEV"
        assert atom.filter.service_feed.startswith(atom.endpoint + "/") and atom.host == "data.bev.gv.at"
        # Only the series of the BEV become finds, its tiles are skipped (QS-5, F24).
        assert atom.filter.series_prefix == "Serie"

    @pytest.mark.parametrize(
        ("filter_text", "message"),
        [
            ("filter: {}", "has modes and licence_statement"),
            ("filter:\n  modes: []\n  licence_statement: null", "non-empty list"),
            ("filter:\n  modes: [daily]\n  licence_statement: null", "non-empty list"),
            ("filter:\n  modes: [current, current]\n  licence_statement: null", "each mode once"),
            ("filter:\n  modes: [current]\n  licence_statement: '  '", "licence_statement is null or"),
            ("filter:\n  modes: [current]\n  licence_statement: 7", "licence_statement is null or"),
        ],
    )
    def test_a_wrong_geosphere_filter(self, tmp_path: Path, filter_text: str, message: str) -> None:
        text = self._text("geosphere", "https://api.example.org/v1", filter_text)
        with pytest.raises(EntryFileError, match=message):
            read_source(_write(tmp_path, text, "example-new.yaml"))

    @pytest.mark.parametrize(
        ("feed", "message"),
        [
            ("https://feeds.example.org/atom/service?uuid=1", None),
            ("https://other.example.org/atom/service", "under endpoint"),
            ("http://feeds.example.org/atom/service", "under endpoint"),
            ("https://feeds.example.org/atomic/service", "under endpoint"),
            ("https://feeds.example.org/atom/service?a=<b>", "under endpoint"),
            ("https://feeds.example.org/atom/service#x", "under endpoint"),
        ],
    )
    def test_the_service_feed_lies_under_the_endpoint(self, tmp_path: Path, feed: str, message: str | None) -> None:
        text = self._text(
            "inspire-atom", "https://feeds.example.org/atom", f"filter:\n  service_feed: '{feed}'\n  publisher: Office"
        )
        path = _write(tmp_path, text, "example-new.yaml")
        if message is None:
            assert read_source(path).filter.service_feed == feed
        else:
            with pytest.raises(EntryFileError, match=message):
                read_source(path)

    def test_an_atom_source_names_its_publisher(self, tmp_path: Path) -> None:
        text = self._text(
            "inspire-atom", "https://f.example.org/atom", "filter:\n  service_feed: https://f.example.org/atom/s"
        )
        with pytest.raises(EntryFileError, match="has service_feed, publisher and series_prefix"):
            read_source(_write(tmp_path, text, "example-new.yaml"))

    @staticmethod
    def _atom(tmp_path: Path, line: str) -> Path:
        text = TestGeosphereAndAtom._text(
            "inspire-atom",
            "https://f.example.org/atom",
            "filter:\n  service_feed: https://f.example.org/atom/s\n  publisher: Office" + line,
        )
        return _write(tmp_path, text, "example-new.yaml")

    @pytest.mark.parametrize(
        ("line", "prefix"),
        [
            ("", None),
            ("\n  series_prefix: null", None),
            ("\n  series_prefix: Serie", "Serie"),
            ("\n  series_prefix: Série-2", "Série-2"),
        ],
    )
    def test_the_series_prefix_of_an_atom_source(self, tmp_path: Path, line: str, prefix: str | None) -> None:
        assert read_source(self._atom(tmp_path, line)).filter.series_prefix == prefix

    @pytest.mark.parametrize(
        ("line", "message"),
        [
            *(
                (f"\n  series_prefix: {value}", "series_prefix is null or a word")
                for value in ("'Serie '", "' Serie'", "'^Serie.*'", "''", "7", "[Serie]", "a" * 51)
            ),
            ("\n  series: Serie", "has service_feed, publisher and series_prefix"),
        ],
    )
    def test_a_wrong_series_prefix(self, tmp_path: Path, line: str, message: str) -> None:
        with pytest.raises(EntryFileError, match=message):
            read_source(self._atom(tmp_path, line))

    def test_the_link_check_asks_an_api_only_of_stac_and_ckan(self, tmp_path: Path) -> None:
        text = self._text(
            "geosphere", "https://api.example.org/v1", "filter:\n  modes: [current]\n  licence_statement: null"
        )
        text = text.replace("catalog_page: null", "catalog_page: https://hub.example.org/dataset/{id}")
        text += "catalog_page_check:\n  via: api\n  form_confirmed_on: null\n"
        with pytest.raises(EntryFileError, match="via api is for a stac-api or ckan source"):
            read_source(_write(tmp_path, text, "example-new.yaml"))


class TestTheReleasedSeed:
    def test_the_five_sources_otto_released(self) -> None:
        sources = read_sources()
        assert set(sources) == {
            *("fsdi-stac", "earth-search", "govdata", "opendata-swiss", "data-gv-at"),
            *("stac-index", "geosphere", "bev-atom"),
        }
        assert {s.source_id for s in sources.values() if s.protocol is SourceProtocol.STAC_API} == {
            "fsdi-stac",
            "earth-search",
        }

    def test_data_gv_at_is_held_until_ottos_first_run(self) -> None:
        # F7 = 1: the endpoint is not confirmed from a session.
        sources = read_sources()
        held = {"data-gv-at"}
        assert not any(sources[key].enabled for key in held)
        assert all(source.enabled for key, source in sources.items() if key not in held)

    def test_no_ckan_source_filters_on_the_spatial_field(self) -> None:
        # Otto, 17.11.2026: finds without an extent are kept, so no source drops them on the server either.
        for source in read_sources().values():
            if isinstance(source.filter, CkanFilter):
                assert source.filter.fq is None or "spatial" not in source.filter.fq

    def test_earth_search_links_to_the_stac_browser(self) -> None:
        # F9 = 1: its collections carry no page for people, so the source names one; a valid link "Source".
        page = read_sources()["earth-search"].catalog_page
        assert page is not None and page.startswith("https://radiantearth.github.io/stac-browser/#/external/")
        assert checked_link(page.replace("{id}", "sentinel-2-l2a")) is not None

    def test_robots_txt_is_strict_but_for_the_metadata_apis_of_the_ckan_sources(self) -> None:
        # Otto, 18.11.2026: an exception only in the file of a source, for its metadata API, with the provider's docs.
        sources = read_sources()
        assert sources["opendata-swiss"].robots_exception == RobotsException(
            "/api/3/action/", "https://handbook.opendata.swiss/de/content/nutzen/api-nutzen.html"
        )
        assert sources["govdata"].robots_exception == RobotsException(
            "/api/3/action/", "https://www.govdata.de/daten/-/details/govdata-metadatenkatalog"
        )
        assert all(s.robots_exception is None for key, s in sources.items() if key not in ("opendata-swiss", "govdata"))

    def test_the_pages_a_run_of_the_ckan_sources(self) -> None:
        # Otto, 18.11.2026: opendata.swiss refused for hours after some 100 pages; GovData's value comes after its run.
        sources = read_sources()
        # 19.11.2026: by key, a full pass of opendata.swiss fits one run; GovData reads 400 pages a run too.
        assert sources["opendata-swiss"].max_pages_per_run == sources["govdata"].max_pages_per_run == 400
        assert all(
            s.max_pages_per_run is None for key, s in sources.items() if key not in ("opendata-swiss", "govdata")
        )

    def test_govdata_reads_its_page_from_uri_else_guid(self) -> None:
        # F12 = 1 (Otto, 19.11.2026).
        sources = read_sources()
        assert sources["govdata"].filter == CkanFilter(None, "publisher_name", ("uri", "guid"))
        assert sources["opendata-swiss"].filter == CkanFilter(None, "organization", ())

    def test_govdata_is_asked_on_its_api_host(self) -> None:
        # Otto, 18.11.2026: www.govdata.de disallows all but the large search engines; the API lives on its own host.
        govdata = read_sources()["govdata"]
        assert (govdata.host, govdata.endpoint) == ("ckan.govdata.de", "https://ckan.govdata.de/api/3/action")

    def test_a_full_govdata_run_fits_its_budget(self) -> None:
        # 165 427 datasets at 100 per page (plan §4.3).
        govdata = read_sources()["govdata"]
        assert govdata.max_requests_per_run >= govdata.max_pages_per_run


class TestReading:
    def test_a_valid_file(self, tmp_path: Path) -> None:
        source = read_source(_write(tmp_path, STAC))
        assert source.host == "stac.example.org"
        assert source.filter == StacFilter(())

    def test_a_missing_directory_has_no_sources(self, tmp_path: Path) -> None:
        assert read_sources(tmp_path / "none") == {}

    def test_a_readme_is_allowed_a_stray_file_not(self, tmp_path: Path) -> None:
        shutil.copy(CATALOG_DIR / "sources" / "README.md", tmp_path / "README.md")
        _write(tmp_path, STAC)
        assert set(read_sources(tmp_path)) == {"example-stac"}
        (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
        with pytest.raises(EntryFileError, match="only <source_id>.yaml"):
            read_sources(tmp_path)

    @pytest.mark.parametrize(
        ("old", "new", "message"),
        [
            ("enabled: true\n", "", "exactly the fields"),
            ("enabled: true\n", "enabled: true\nextra: 1\n", "exactly the fields"),
            ("protocol: stac-api", "protocol: oai-pmh", "protocol is one of"),
            ("https://stac.example.org/api/v1\n", "http://stac.example.org/api/v1\n", "endpoint is an https"),
            ("https://stac.example.org/api/v1\n", "https://stac.example.org/api/v1/\n", "endpoint is an https"),
            ("https://stac.example.org/api/v1\n", "https://192.0.2.1/api\n", "not a host name"),
            ("{id}", "{name}", "names {id} once"),
            ("{id}", "{id}/{id}", "names {id} once"),
            ("https://stac.example.org/browser", "ftp://stac.example.org/browser", "catalog_page is null or an https"),
            ("collection_prefixes: []", "fq: null", "collection_prefixes, nothing else"),
            ("collection_prefixes: []", "collection_prefixes: ['a b']", "list of collection id prefixes"),
            ("max_requests_per_run: 20", "max_requests_per_run: 0", "max_requests_per_run is a whole number"),
            ("max_requests_per_run: 20", "max_requests_per_run: true", "max_requests_per_run is a whole number"),
            ("full_every_days: 1", "full_every_days: 400", "full_every_days is a whole number"),
            ("maturity: stable", "maturity: great", "maturity is a maturity"),
            ("enabled: true", "enabled: yes", "enabled is true or false"),
        ],
    )
    def test_a_wrong_field_is_named_never_its_value(self, tmp_path: Path, old: str, new: str, message: str) -> None:
        assert old in STAC
        with pytest.raises(EntryFileError, match=message):
            read_source(_write(tmp_path, STAC.replace(old, new)))

    def test_the_file_is_named_after_its_source(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="named after it"):
            read_source(_write(tmp_path, STAC, name="other.yaml"))

    @pytest.mark.parametrize("source_id", ["listed", "proto-stac"])
    def test_reserved_ids(self, tmp_path: Path, source_id: str) -> None:
        # M5-40 A10: `listed` belongs to the hand entries; `proto-` to adr/0024.
        text = STAC.replace("source_id: example-stac", f"source_id: {source_id}")
        with pytest.raises(EntryFileError, match="reserved"):
            read_source(_write(tmp_path, text, name=f"{source_id}.yaml"))

    def test_a_ckan_filter(self, tmp_path: Path) -> None:
        text = (
            STAC.replace("protocol: stac-api", "protocol: ckan")
            .replace("{id}", "{name}")
            .replace(
                "  collection_prefixes: []",
                "  fq: 'res_format:CSV'\n  publisher_field: organization\n  page_extras: []",
            )
        )
        assert read_source(_write(tmp_path, text)).filter == CkanFilter("res_format:CSV", "organization")

    @pytest.mark.parametrize(
        "body",
        [
            "  fq: ''\n  publisher_field: organization\n  page_extras: []",
            "  fq: null\n  publisher_field: author\n  page_extras: []",
            "  fq: null\n  publisher_field: organization\n  page_extras: uri",
            "  fq: null\n  publisher_field: organization\n  page_extras: [uri, uri]",
            "  fq: null\n  publisher_field: organization\n  page_extras: ['a b']",
            "  fq: null\n  publisher_field: organization",
        ],
    )
    def test_a_wrong_ckan_filter(self, tmp_path: Path, body: str) -> None:
        text = (
            STAC.replace("protocol: stac-api", "protocol: ckan")
            .replace("{id}", "{name}")
            .replace("  collection_prefixes: []", body)
        )
        with pytest.raises(EntryFileError, match="fq is null|publisher_field is|page_extras|nothing else"):
            read_source(_write(tmp_path, text))


EXCEPTION = "robots_exception:\n  path: /api/v1/\n  evidence: https://docs.example.org/api\n"


class TestRobotsException:
    def test_the_path_of_the_endpoint_with_its_documentation(self, tmp_path: Path) -> None:
        source = read_source(_write(tmp_path, STAC.replace("robots_exception: null\n", EXCEPTION)))
        assert source.robots_exception == RobotsException("/api/v1/", "https://docs.example.org/api")

    @pytest.mark.parametrize(
        ("exception", "message"),
        [
            ("robots_exception: true\n", "null or has path and evidence"),
            ("robots_exception:\n  path: /api/v1/\n", "null or has path and evidence"),
            (EXCEPTION + "  note: x\n", "null or has path and evidence"),
            (EXCEPTION.replace("/api/v1/", "/"), "plain segments"),
            (EXCEPTION.replace("/api/v1/", "/api/../v1/"), "plain segments"),
            (EXCEPTION.replace("/api/v1/", "/api/v1"), "plain segments"),
            # Only the metadata API the harvest reads, never more of the host.
            (EXCEPTION.replace("/api/v1/", "/api/"), "path of endpoint"),
            (EXCEPTION.replace("/api/v1/", "/api/v1/collections/"), "path of endpoint"),
            (EXCEPTION.replace("https://docs", "http://docs"), "evidence is the https address"),
            (EXCEPTION.replace("https://docs.example.org/api", "''"), "evidence is the https address"),
        ],
    )
    def test_a_wrong_exception(self, tmp_path: Path, exception: str, message: str) -> None:
        with pytest.raises(EntryFileError, match=message):
            read_source(_write(tmp_path, STAC.replace("robots_exception: null\n", exception)))

    def test_the_field_is_required(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="exactly the fields"):
            read_source(_write(tmp_path, STAC.replace("robots_exception: null\n", "")))


CKAN = (
    STAC.replace("protocol: stac-api", "protocol: ckan")
    .replace("{id}", "{name}")
    .replace("  collection_prefixes: []", "  fq: null\n  publisher_field: organization\n  page_extras: []")
)


class TestPagesPerRun:
    def test_a_ckan_source_may_cap_its_pages(self, tmp_path: Path) -> None:
        text = CKAN.replace("max_pages_per_run: null", "max_pages_per_run: 40")
        assert read_source(_write(tmp_path, text)).max_pages_per_run == 40

    @pytest.mark.parametrize("value", ["0", "-1", "true", "'40'", "1.5", "10001"])
    def test_a_wrong_cap(self, tmp_path: Path, value: str) -> None:
        with pytest.raises(EntryFileError, match="max_pages_per_run is null or a whole number"):
            read_source(_write(tmp_path, CKAN.replace("max_pages_per_run: null", f"max_pages_per_run: {value}")))

    def test_a_stac_source_has_no_cap(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="max_pages_per_run is for a ckan source"):
            read_source(_write(tmp_path, STAC.replace("max_pages_per_run: null", "max_pages_per_run: 5")))


class TestRowsPerPage:
    def test_opendata_swiss_asks_fifty_rows_a_page(self) -> None:
        # Otto, 19.11.2026: keyset pages of 100 took 4-14 s.
        sources = read_sources()
        assert sources["opendata-swiss"].rows_per_page == 50
        assert sources["govdata"].rows_per_page == 50
        assert all(s.rows_per_page is None for key, s in sources.items() if key not in ("opendata-swiss", "govdata"))

    def test_a_ckan_source_may_set_its_rows(self, tmp_path: Path) -> None:
        assert (
            read_source(_write(tmp_path, CKAN.replace("rows_per_page: null", "rows_per_page: 50"))).rows_per_page == 50
        )

    @pytest.mark.parametrize("value", ["0", "1001", "true", "'50'", "2.5"])
    def test_wrong_rows(self, tmp_path: Path, value: str) -> None:
        with pytest.raises(EntryFileError, match="rows_per_page is null or a whole number"):
            read_source(_write(tmp_path, CKAN.replace("rows_per_page: null", f"rows_per_page: {value}")))

    def test_a_stac_source_has_no_rows(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="rows_per_page is for a ckan source"):
            read_source(_write(tmp_path, STAC.replace("rows_per_page: null", "rows_per_page: 50")))


class TestCountryAndDedupeRank:
    def test_the_released_seed(self) -> None:
        # M5-20 F1 = 1, F4 = 1: the state of a national catalogue, the provider's catalogue before the portals.
        sources = read_sources()
        assert {key: (s.country, s.dedupe_rank) for key, s in sources.items()} == {
            "fsdi-stac": ("CH", 1),
            "earth-search": (None, 1),
            "opendata-swiss": ("CH", 2),
            "data-gv-at": ("AT", 2),
            "govdata": ("DE", 3),
            # M5-21: a register lists no datasets, so no precedence among duplicates applies; the lowest rank.
            "stac-index": (None, 9),
            "geosphere": ("AT", 1),
            "bev-atom": ("AT", 1),
        }

    def test_every_country_is_a_state_of_the_region_outlines(self) -> None:
        states = {region.code for region in load_regions() if region.level == "state"}
        assert {s.country for s in read_sources().values() if s.country is not None} <= states

    @pytest.mark.parametrize("value", ["ch", "CHE", "'C1'", "1", "true"])
    def test_a_wrong_country(self, tmp_path: Path, value: str) -> None:
        with pytest.raises(EntryFileError, match="country is null or an ISO 3166-1 code"):
            read_source(_write(tmp_path, STAC.replace("country: null", f"country: {value}")))

    @pytest.mark.parametrize("value", ["0", "10", "null", "'1'", "true"])
    def test_a_wrong_dedupe_rank(self, tmp_path: Path, value: str) -> None:
        with pytest.raises(EntryFileError, match="dedupe_rank is a whole number from 1 to 9"):
            read_source(_write(tmp_path, STAC.replace("dedupe_rank: 1", f"dedupe_rank: {value}")))

    def test_only_opendata_swiss_reads_collection_links(self) -> None:
        # Otto, 24.11.2026: the narrow rule for the viewer links of the FSDI.
        sources = read_sources()
        assert {key for key, s in sources.items() if s.dedupe_collection_links} == {"opendata-swiss"}

    def test_the_switch_is_optional_and_off_without_it(self, tmp_path: Path) -> None:
        assert read_source(_write(tmp_path, STAC)).dedupe_collection_links is False

    def test_the_switch_can_be_set(self, tmp_path: Path) -> None:
        assert read_source(_write(tmp_path, STAC + "dedupe_collection_links: true\n")).dedupe_collection_links is True

    @pytest.mark.parametrize("value", ["1", "'true'", "null", "yes please"])
    def test_a_wrong_switch(self, tmp_path: Path, value: str) -> None:
        with pytest.raises(EntryFileError, match="dedupe_collection_links is true or false"):
            read_source(_write(tmp_path, STAC + f"dedupe_collection_links: {value}\n"))

    def test_both_are_required(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="needs exactly the fields"):
            read_source(_write(tmp_path, STAC.replace("dedupe_rank: 1\n", "")))


CKAN = (
    STAC.replace("protocol: stac-api", "protocol: ckan")
    .replace("https://stac.example.org/browser/#/collections/{id}", "https://portal.example.org/dataset/{name}")
    .replace("  collection_prefixes: []", "  fq: null\n  publisher_field: organization\n  page_extras: []")
)


class TestCatalogPageAliases:
    """Older forms of the catalogue page (M5-67 Fix 3, Otto 25.11.2026)."""

    def test_without_them_none(self, tmp_path: Path) -> None:
        assert read_source(_write(tmp_path, CKAN)).catalog_page_aliases == ()

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (STAC + "catalog_page_aliases:\n  - https://stac.example.org/old/{id}\n", "only for a CKAN source"),
            (CKAN + "catalog_page_aliases: []\n", "a list of older forms"),
            (CKAN + "catalog_page_aliases: https://portal.example.org/old/{name}\n", "a list of older forms"),
            (CKAN + "catalog_page_aliases:\n  - http://portal.example.org/old/{name}\n", "null or an https"),
            (CKAN + "catalog_page_aliases:\n  - https://portal.example.org/old/{id}\n", "names {name} once"),
            (CKAN + "catalog_page_aliases:\n  - null\n", "each older form once"),
            (
                CKAN + "catalog_page_aliases:\n  - https://portal.example.org/dataset/{name}\n",
                "not catalog_page itself",
            ),
            (
                CKAN + "catalog_page_aliases:\n  - https://portal.example.org/a/{name}\n"
                "  - https://portal.example.org/a/{name}\n",
                "each older form once",
            ),
            (
                CKAN.replace("https://portal.example.org/dataset/{name}", "null")
                + "catalog_page_aliases:\n  - https://portal.example.org/a/{name}\n",
                "with a catalog_page",
            ),
        ],
    )
    def test_a_wrong_setting(self, tmp_path: Path, text: str, message: str) -> None:
        with pytest.raises(EntryFileError, match=re.escape(message)):
            read_source(_write(tmp_path, text))


class TestCatalogPageCheck:
    """M5-67 F12 = 2 (Otto, 24.11.2026): how the link check verifies a link to the catalogue's own page."""

    def test_govdata_asks_its_api_with_the_form_otto_opened(self) -> None:
        # Otto, 25.11.2026: /suche/daten/<name> leads to the page; the two older forms do not.
        sources = read_sources()
        govdata = sources["govdata"]
        check = govdata.catalog_page_check
        assert (check.via, check.form_confirmed_on) == ("api", date(2026, 11, 25))
        assert govdata.catalog_page == "https://www.govdata.de/suche/daten/{name}"
        assert govdata.catalog_page_aliases == (
            "https://www.govdata.de/web/guest/suchen/-/details/{name}",
            "https://www.govdata.de/daten/-/details/{name}",
        )
        assert {key for key, s in sources.items() if s.catalog_page_check.via == "api"} == {"govdata", "fsdi-stac"}

    def test_the_fsdi_asks_its_collections_with_the_form_otto_opened(self) -> None:
        # F13 = 1: the 30 links of stack 1, all in order (Otto, 21.11.2026).
        check = read_sources()["fsdi-stac"].catalog_page_check
        assert (check.via, check.form_confirmed_on) == ("api", date(2026, 11, 21))

    def test_without_it_the_page_itself_is_checked(self, tmp_path: Path) -> None:
        check = read_source(_write(tmp_path, CKAN)).catalog_page_check
        assert (check.via, check.form_confirmed_on) == ("page", None)

    def test_a_confirmed_form(self, tmp_path: Path) -> None:
        text = CKAN + "catalog_page_check:\n  via: api\n  form_confirmed_on: 2026-11-24\n"
        assert read_source(_write(tmp_path, text)).catalog_page_check.form_confirmed_on == date(2026, 11, 24)

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (CKAN + "catalog_page_check:\n  via: browser\n  form_confirmed_on: null\n", "via is page or api"),
            (CKAN + "catalog_page_check:\n  via: api\n", "has via and form_confirmed_on"),
            (CKAN + "catalog_page_check:\n  via: api\n  form_confirmed_on: 2999-01-01\n", "not in the future"),
            (CKAN + "catalog_page_check:\n  via: api\n  form_confirmed_on: gestern\n", "null or a day"),
            (
                CKAN.replace("https://portal.example.org/dataset/{name}", "null")
                + "catalog_page_check:\n  via: api\n  form_confirmed_on: null\n",
                "needs a catalog_page",
            ),
        ],
    )
    def test_a_wrong_setting(self, tmp_path: Path, text: str, message: str) -> None:
        with pytest.raises(EntryFileError, match=message):
            read_source(_write(tmp_path, text))

    def test_a_stac_source_may_ask_its_collections(self, tmp_path: Path) -> None:
        text = STAC + "catalog_page_check:\n  via: api\n  form_confirmed_on: 2026-11-21\n"
        assert read_source(_write(tmp_path, text)).catalog_page_check.via == "api"
