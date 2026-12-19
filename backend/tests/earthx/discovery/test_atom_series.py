"""QS-5: an INSPIRE ATOM source whose entries each carry a code of their own keeps only its series (F24) and takes the
DOI of the newest series entry as ``doi`` and link "Source" (F23). The feed is synthetic in the shape Otto's check
``bev-atom-roh`` showed (plan m5-67 §25); nothing here reaches a source."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from earthx.catalog.sources import AtomFilter, SourceConfig, SourceProtocol
from earthx.discovery import extract as extract_module
from earthx.discovery.atom import NOT_SERIES, Skipped, extract_dataset, feed_pages
from earthx.discovery.extract import Invalid
from earthx.discovery.links import LinkRank
from earthx.discovery.stac import StacListing
from tests.earthx.discovery import series_feed
from tests.earthx.discovery.series_feed import DAYS, MODELS, RIGHTS, SERVICE, doi_name, entry, feed, series_title
from tests.earthx.discovery.test_geosphere_atom import Fake, _collect, _response, _source

PLAIN = _source(
    SourceProtocol.INSPIRE_ATOM,
    series_feed.ENDPOINT,
    "https://feeds.example.org/geonetwork/srv/api/records/{id}",
    AtomFilter(SERVICE, "Example Office"),
)
SERIES = replace(PLAIN, filter=AtomFilter(SERVICE, "Example Office", "Serie"))


async def _pages(source: SourceConfig, body: bytes) -> list[tuple[str | None, Any]]:
    return await _collect(feed_pages(Fake({SERVICE: _response(200, body)}), source, StacListing()))


def _finds(pages: list[tuple[str | None, Any]]) -> dict[str, Any]:
    return {key: document for key, document in pages if key is not None}


def _uuids() -> set[str]:
    series, tiles = series_feed.titles()
    return {series_feed.entry_uuid(title) for title in series + tiles}


class TestSeries:
    @pytest.mark.anyio
    async def test_only_the_series_become_finds_one_per_model_and_the_tiles_are_skipped(self) -> None:
        pages = await _pages(SERIES, feed())
        finds = _finds(pages)
        skipped = [document for key, document in pages if key is None]
        assert len(finds) == len(MODELS) and all(key.startswith("t-") for key in finds)
        assert skipped == [Skipped(NOT_SERIES)] * (len(MODELS) * len(series_feed.TILES) * len(DAYS))
        for document in finds.values():
            assert document["series"] is True and document["count"] == len(DAYS) and document["titles_total"] == 1
            assert document["states"] == ["2023-09-15", "2024-09-15", "2025-09-15"]

    @pytest.mark.anyio
    async def test_the_doi_of_the_newest_series_entry_is_doi_and_link(self) -> None:
        found = {
            (e := extract_dataset(key, document, SERIES)).title: e
            for key, document in _finds(await _pages(SERIES, feed())).items()
        }
        # F25: the word "Stichtag" its date left at the end is gone.
        assert sorted(found) == ["Serie ALS DSM Höhenraster 1m", "Serie ALS DTM Höhenraster 1m"]
        for model in MODELS:
            one = found[f"Serie ALS {model} Höhenraster 1m"]
            newest = doi_name(series_title(model, DAYS[-1]))
            assert one.doi == newest and (one.source_url, one.source_rank) == (f"https://doi.org/{newest}", 2)
            assert one.landing_url == one.source_url and one.link_candidates[0] == (
                int(LinkRank.DATASET_PAGE),
                one.source_url,
            )
            assert one.identifier is None and one.publisher == "Example Office"
            assert "States: 2023-09-15, 2024-09-15, 2025-09-15." in one.description
            # No link names a tile: neither the link "Source" nor a distribution nor anything kept.
            tiles = {
                series_feed.entry_uuid(series_feed.tile_title(model, t, d)) for t in series_feed.TILES for d in DAYS
            }
            assert not any(key in json.dumps(one.to_document()) for key in tiles)
            assert "jane" not in json.dumps(one.to_document()).lower()

    @pytest.mark.anyio
    async def test_the_rights_are_kept_word_for_word_and_graded_by_no_one_here(self) -> None:
        (key, document), _ = list(_finds(await _pages(SERIES, feed())).items())
        found = extract_dataset(key, document, SERIES)
        assert len(RIGHTS) == 75 and found.licence_statements == (RIGHTS,)

    @pytest.mark.anyio
    async def test_a_raw_answer_kept_before_the_rule_is_never_valid_under_it(self) -> None:
        # The 672 finds of the BEV were judged without the rule, one per entry; `_settle` derives them again from these
        # raw answers once the extractor changed, also in a run that never reaches the feed.
        before = _finds(await _pages(PLAIN, feed()))
        assert len(before) == len(_uuids()) and all(key.startswith("c-") for key in before)
        for key, document in before.items():
            with pytest.raises(Invalid, match="no_link"):
                extract_dataset(key, document, PLAIN)
            with pytest.raises(Invalid, match="shape"):
                extract_dataset(key, document, SERIES)

    @pytest.mark.anyio
    async def test_without_the_setting_an_atom_source_is_judged_as_before(self) -> None:
        # Another ATOM source changes nothing: no skipping, no DOI link, no `series` in its raw answer.
        pages = await _pages(PLAIN, feed())
        assert all(key is not None for key, _ in pages)
        for key, document in _finds(pages).items():
            assert "series" not in document
            with pytest.raises(Invalid) as raised:
                extract_dataset(key, document, PLAIN)
            assert raised.value.args[0] == "no_link"

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "code",
        [
            "",
            "series-dtm",
            "http://doi.org/10.99999/abc",
            "https://dx.doi.org/10.99999/abc",
            "https://doi.org/10.99999/abc?x=1",
            "https://doi.org/11.99999/abc",
            "https://doi.org/10.99999/a b",
            "https://doi.org.example.net/10.99999/abc",
        ],
    )
    async def test_a_series_entry_whose_code_is_no_doi_has_no_doi_and_no_doi_link(self, code: str) -> None:
        body = feed(*(entry(series_title("DTM", day), code=code) for day in DAYS))
        ((key, document),) = _finds(await _pages(SERIES, body)).items()
        try:
            found = extract_dataset(key, document, SERIES)
        except Invalid as invalid:
            assert invalid.args[0] == "no_link"
        else:
            # A plain code still gives the record page of the catalogue, as for any ATOM source.
            assert found.doi is None and found.source_rank == int(LinkRank.CATALOGUE_PAGE)
            assert "doi.org" not in (found.source_url or "")

    @pytest.mark.anyio
    async def test_the_newest_series_entry_wins_even_when_the_feed_lists_it_first_or_last(self) -> None:
        entries = [entry(series_title("DSM", day)) for day in DAYS]
        for order in (entries, entries[::-1]):
            ((key, document),) = _finds(await _pages(SERIES, feed(*order))).items()
            assert extract_dataset(key, document, SERIES).doi == doi_name(series_title("DSM", DAYS[-1]))

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "title",
        ["Serienmodell ALS DTM Stichtag 15.09.2025", "serie ALS DTM Stichtag 15.09.2025", "ALS Serie DTM 15.09.2025"],
    )
    async def test_a_title_that_only_looks_like_a_series_is_skipped(self, title: str) -> None:
        pages = await _pages(SERIES, feed(entry(title)))
        assert pages == [(None, Skipped(NOT_SERIES))]

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        ("titles", "expected"),
        [
            (("Serie ALS DTM Höhenraster 1m Stichtag {day}",), "Serie ALS DTM Höhenraster 1m"),
            (("Serie ALS DTM Höhenraster 1m, Stichtag: {day}",), "Serie ALS DTM Höhenraster 1m"),
            (("Serie ALS DTM Höhenraster 1m - stichtag {day}",), "Serie ALS DTM Höhenraster 1m"),
            (("Serie ALS DTM Höhenraster 1m; Stichtag {iso}",), "Serie ALS DTM Höhenraster 1m"),
            # Only a bare word at the end goes: a "Stichtag" inside the title or in another word stays.
            (("Serie Stichtag DTM {day}",), "Serie Stichtag DTM"),
            (("Serie ALS DTM Stichtagsmodell {day}",), "Serie ALS DTM Stichtagsmodell"),
            (("Serie ALS DTM {day}",), "Serie ALS DTM"),
        ],
    )
    async def test_a_series_title_drops_the_word_its_date_left_at_the_end(
        self, titles: tuple[str, ...], expected: str
    ) -> None:
        body = feed(*(entry(t.format(day=day, iso="-".join(day.split(".")[::-1]))) for t in titles for day in DAYS))
        ((key, document),) = _finds(await _pages(SERIES, body)).items()
        assert extract_dataset(key, document, SERIES).title == expected

    @pytest.mark.anyio
    async def test_without_the_setting_the_title_keeps_its_last_word(self) -> None:
        # F25 holds for series sources only: another ATOM source keeps "Stichtag" (catalogue page by a plain code).
        body = feed(*(entry(series_title("DTM", day), code="dtm-series") for day in DAYS))
        ((key, document),) = _finds(await _pages(PLAIN, body)).items()
        assert extract_dataset(key, document, PLAIN).title == "Serie ALS DTM Höhenraster 1m Stichtag"

    @pytest.mark.anyio
    async def test_a_feed_without_any_series_gives_no_find(self) -> None:
        _, tiles = series_feed.titles()
        pages = await _pages(SERIES, feed(*(entry(title) for title in tiles)))
        assert pages == [(None, Skipped(NOT_SERIES))] * len(tiles)


def test_the_rule_reaches_the_version_of_atom_finds_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # QS-5: the fix may judge no find of another source again. A find is judged again when its extractor version
    # changes; the version of the other protocols reads neither the ATOM extractor nor the source settings.
    read: list[str] = []
    original = Path.read_bytes

    def recording(path: Path) -> bytes:
        read.append(path.name)
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", recording)
    for protocol in SourceProtocol:
        read.clear()
        extract_module._code_fingerprint.__wrapped__(protocol)
        assert "sources.py" not in read and "harvest.py" not in read
        assert ("atom.py" in read) is (protocol is SourceProtocol.INSPIRE_ATOM)
