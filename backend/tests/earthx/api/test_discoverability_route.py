"""The page with JSON-LD per dataset, the sitemap and ``robots.txt`` (M5-25, plan §4)."""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api.dependencies import PUBLIC_URL_ENV, resolve_public_base
from earthx.api.discoverability_route import SITEMAP_MAX_URLS, build_router
from earthx.catalog.registry import PROTOTYPE_PREFIX, DatasetConfig, DatasetRegistry, LegalStatus
from tests.catalog.entries import REGISTRY, RETIRED

BASE = "https://earthx.example"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
PUBLIC_IDS = sorted(entry.dataset_id for entry in REGISTRY)
_JSON_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def _prototype(entry: DatasetConfig) -> DatasetConfig:
    return replace(
        entry,
        dataset_id=PROTOTYPE_PREFIX + entry.dataset_id,
        legal_status=LegalStatus.UNCLEAR,
        legal_note="Unclear terms.",
    )


def client_for(
    registry: DatasetRegistry = REGISTRY, base: str | None = BASE, max_urls: int = SITEMAP_MAX_URLS
) -> TestClient:
    app = FastAPI()
    app.include_router(build_router(registry, base, max_urls=max_urls))
    return TestClient(app)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return client_for()


def json_ld(page: str) -> dict[str, Any]:
    (found,) = _JSON_LD.findall(page)
    return json.loads(found)


def locations(response: Any) -> list[str]:
    return [loc.text for loc in ET.fromstring(response.content).iterfind(".//s:loc", NS)]


def test_every_public_entry_has_a_page_with_its_dataset(client: TestClient) -> None:
    for dataset_id in PUBLIC_IDS:
        response = client.get(f"/datasets/{dataset_id}")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.headers["cache-control"] == "public, max-age=3600"
        dataset = json_ld(response.text)
        entry = REGISTRY.get(dataset_id)
        assert dataset["@type"] == "Dataset"
        assert dataset["name"] == entry.title
        assert dataset["url"] == f"{BASE}/datasets/{dataset_id}"
        assert dataset["distribution"][0]["contentUrl"] == f"{BASE}/stac/collections/{dataset_id}/items"
        assert f'<link rel="canonical" href="{BASE}/datasets/{dataset_id}">' in response.text
        assert f'href="{BASE}/?dataset={dataset_id}">Open in EarthX</a>' in response.text


def test_the_page_shows_the_entry_in_english_and_does_not_redirect(client: TestClient) -> None:
    page = client.get("/datasets/esa-worldcover-2021").text
    for label in ("Provider", "License", "Spatial extent", "Temporal extent"):
        assert f"<th>{label}</th>" in page
    assert 'lang="en"' in page
    assert "http-equiv" not in page.lower()
    assert "location" not in page.lower()
    assert page.count("<script") == 1


def test_text_of_the_entry_cannot_break_out_of_the_page() -> None:
    hostile = "</script><script>alert(1)</script> & <b>"
    entry = replace(REGISTRY.get("esa-worldcover-2021"), title=hostile, description=hostile + " " + "x" * 60)
    page = client_for(DatasetRegistry((entry,))).get(f"/datasets/{entry.dataset_id}").text
    assert page.count("<script") == 1
    assert "<b>" not in page
    assert json_ld(page)["name"] == hostile
    assert "&lt;/script&gt;" in page


@pytest.mark.parametrize(
    "dataset_id",
    [
        "no-such-dataset",
        RETIRED[0].dataset_id,
        "ESA-WORLDCOVER-2021",
        "..",
        "a" * 129,
        "esa-worldcover-2021.json",
    ],
)
def test_anything_but_a_public_entry_is_not_found(client: TestClient, dataset_id: str) -> None:
    assert client.get(f"/datasets/{dataset_id}").status_code == 404


def test_a_prototype_entry_has_no_page_and_is_not_in_the_sitemap() -> None:
    proto = _prototype(REGISTRY.get("esa-worldcover-2021"))
    client = client_for(DatasetRegistry((*REGISTRY, proto), providers=REGISTRY.providers))
    assert client.get(f"/datasets/{proto.dataset_id}").status_code == 404
    listed = locations(client.get("/sitemaps/datasets-1.xml"))
    assert listed == [f"{BASE}/datasets/{dataset_id}" for dataset_id in PUBLIC_IDS]


def test_the_sitemap_is_an_index_of_one_part_with_every_public_page(client: TestClient) -> None:
    index = client.get("/sitemap.xml")
    assert index.status_code == 200
    assert index.headers["content-type"].startswith("application/xml")
    assert ET.fromstring(index.content).tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}sitemapindex"
    assert locations(index) == [f"{BASE}/sitemaps/datasets-1.xml"]
    part = client.get("/sitemaps/datasets-1.xml")
    assert ET.fromstring(part.content).tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"
    assert locations(part) == [f"{BASE}/datasets/{dataset_id}" for dataset_id in PUBLIC_IDS]
    assert b"lastmod" not in part.content


def test_more_entries_than_a_part_holds_are_split_into_parts() -> None:
    client = client_for(max_urls=4)
    parts = locations(client.get("/sitemap.xml"))
    expected = -(-len(PUBLIC_IDS) // 4)
    assert parts == [f"{BASE}/sitemaps/datasets-{n}.xml" for n in range(1, expected + 1)]
    pages = [loc for n in range(1, expected + 1) for loc in locations(client.get(f"/sitemaps/datasets-{n}.xml"))]
    assert pages == [f"{BASE}/datasets/{dataset_id}" for dataset_id in PUBLIC_IDS]
    assert all(len(locations(client.get(f"/sitemaps/datasets-{n}.xml"))) <= 4 for n in range(1, expected + 1))


@pytest.mark.parametrize("name", ["datasets-0.xml", "datasets-2.xml", "datasets-01.xml", "datasets-1.txt", "other.xml"])
def test_a_part_that_does_not_exist_is_not_found(client: TestClient, name: str) -> None:
    assert client.get(f"/sitemaps/{name}").status_code == 404


@pytest.mark.parametrize("max_urls", [0, SITEMAP_MAX_URLS + 1])
def test_a_part_never_holds_more_than_the_protocol_allows(max_urls: int) -> None:
    with pytest.raises(ValueError, match="max_urls"):
        build_router(REGISTRY, BASE, max_urls=max_urls)


def test_robots_names_the_sitemap_and_keeps_crawlers_off_the_source_routes(client: TestClient) -> None:
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    lines = robots.text.splitlines()
    assert lines[0] == "User-agent: *"
    assert f"Sitemap: {BASE}/sitemap.xml" in lines
    for path in ("/stac/", "/collections/", "/results/", "/processing/"):
        assert f"Disallow: {path}" in lines
    assert not any(line in {"Disallow: /", "Disallow: /datasets/"} for line in lines)


def test_without_a_public_address_there_is_no_sitemap_and_the_page_names_none() -> None:
    client = client_for(base=None)
    for path in ("/sitemap.xml", "/sitemaps/datasets-1.xml", "/robots.txt"):
        assert client.get(path).status_code == 404
    page = client.get("/datasets/esa-worldcover-2021").text
    dataset = json_ld(page)
    assert "url" not in dataset
    assert "distribution" not in dataset
    assert "canonical" not in page
    assert 'href="/?dataset=esa-worldcover-2021">Open in EarthX</a>' in page


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_nothing_but_get(client: TestClient, method: str) -> None:
    for path in ("/datasets/esa-worldcover-2021", "/sitemap.xml", "/robots.txt"):
        assert getattr(client, method)(path).status_code == 405


def test_the_routes_write_no_log_line(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="earthx"):
        client.get("/datasets/esa-worldcover-2021")
        client.get("/datasets/no-such-dataset")
        client.get("/sitemaps/datasets-1.xml")
    assert not [r for r in caplog.records if r.name.startswith("earthx")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", None),
        ("   ", None),
        ("https://earthx.example/", "https://earthx.example"),
        ("http://localhost:5173", "http://localhost:5173"),
        ("https://earthx.example/app", "https://earthx.example/app"),
    ],
)
def test_the_public_address_comes_from_the_environment(raw: str, expected: str | None) -> None:
    assert resolve_public_base({PUBLIC_URL_ENV: raw}) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "ftp://earthx.example",
        "earthx.example",
        "https://user:secret@earthx.example",
        "https://earthx.example/?q=1",
        "https://earthx.example/#top",
        "https://earthx.example:99999",
        "javascript:alert(1)",
    ],
)
def test_an_unusable_public_address_stops_the_start_without_its_value(raw: str) -> None:
    with pytest.raises(ValueError, match=PUBLIC_URL_ENV) as raised:
        resolve_public_base({PUBLIC_URL_ENV: raw})
    assert raw not in str(raised.value)


def test_the_page_and_its_json_ld_carry_the_public_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EARTHX_PUBLIC_NAME", "Probe.Name")
    page = client_for().get("/datasets/esa-worldcover-2021").text
    assert re.search(r"<title>[^<]* \u2013 Probe\.Name</title>", page)
    assert f'href="{BASE}/?dataset=esa-worldcover-2021">Open in Probe.Name</a>' in page
    assert json_ld(page)["includedInDataCatalog"]["name"] == "Probe.Name"
    assert "EarthX" not in page


@pytest.mark.parametrize("value", ["<script>alert(1)</script>", 'a"><img src=x>', "Probe Name"])
def test_a_name_that_is_no_name_never_reaches_the_page_as_markup(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("EARTHX_PUBLIC_NAME", value)
    page = client_for().get("/datasets/esa-worldcover-2021").text
    assert "Open in EarthX</a>" in page
    assert "<script>alert" not in page and "<img src=x>" not in page


def test_a_listed_entry_has_no_page_no_json_ld_and_no_place_in_the_sitemap(client: TestClient) -> None:
    # A22: the pages, the JSON-LD and the sitemap come from the registry in memory; a listed entry never was one of them,
    # whatever its display, so there is nothing to hide there, and a listed id is not found.
    assert client.get("/datasets/some-listed-entry").status_code == 404
    names = [loc for part in locations(client.get("/sitemap.xml")) for loc in locations(client.get(part.removeprefix(BASE)))]
    assert sorted(name.rsplit("/", 1)[1] for name in names) == PUBLIC_IDS
