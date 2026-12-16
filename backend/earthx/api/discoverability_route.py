"""Being found by search engines (M5-25, ``docs/plans/m5/m5-25-json-ld-sitemap.md``).

* ``GET /datasets/{id}``: a small page per dataset, rendered here, with its schema.org ``Dataset`` as JSON-LD in the
  HTML itself, because not every crawler runs the app's JavaScript (plan §3.1). It does not redirect to the app; it
  links to it (plan F2).
* ``GET /sitemap.xml``: always a sitemap index; ``GET /sitemaps/datasets-{n}.xml`` its parts, each with at most
  :data:`SITEMAP_MAX_URLS` addresses.
* ``GET /robots.txt``: names the sitemap and keeps crawlers off the routes that read the sources (plan §4.5).

Only full entries, never a prototype one (adr/0024 R7) and never a retired one. Every answer comes from the registry in
memory: no database, no outgoing request. The absolute addresses come from ``EARTHX_PUBLIC_URL``, never from the
request; without it there is no sitemap and no ``robots.txt``, and a page leaves out what needs an absolute address.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import HTMLResponse, PlainTextResponse

from earthx.catalog.collection import to_stac_collection
from earthx.catalog.registry import DatasetConfig, DatasetRegistry, LegalStatus
from earthx.catalog.schema_org import to_schema_org_dataset
from earthx.public_name import public_name

__all__ = ["SITEMAP_MAX_URLS", "build_router"]

#: The sitemap protocol's limit of addresses per file.
SITEMAP_MAX_URLS = 50_000
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,127}")
_PART = re.compile(r"datasets-([1-9][0-9]{0,5})\.xml")
_CACHE_CONTROL = "public, max-age=3600"
_SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
_META_DESCRIPTION_MAX = 300
#: Routes whose answers read the sources or the database; a crawler following links would multiply their load.
_DISALLOWED = (
    "/stac/",
    "/collections/",
    "/results/",
    "/processing/",
    "/coverage",
    "/aoi",
    "/geocode",
    "/catalogue/",
    "/colormaps",
)
_STYLE = (
    "body{margin:0;background:#060c10;color:#d7f2ff;font:15px/1.4 system-ui,sans-serif}"
    "main{max-width:760px;margin:0 auto;padding:32px 16px}"
    "h1{font-size:24px;font-weight:600;margin:0 0 16px}"
    "p{white-space:pre-line}"
    "a{color:#19e0ff}"
    "table{border-collapse:collapse;margin:24px 0}"
    "th,td{text-align:left;vertical-align:top;padding:4px 16px 4px 0}"
    "th{font-weight:600;white-space:nowrap}"
    ".open{display:inline-block;padding:6px 12px;border:1px solid rgba(120,220,255,.32);border-radius:6px;"
    "text-decoration:none}"
)


def _public(config: DatasetConfig) -> bool:
    return config.legal_status is LegalStatus.CLEARED and not config.dataset_id.startswith("proto-")


def _json_ld(document: Mapping[str, Any]) -> str:
    """JSON that no text inside can end the ``<script>`` element with."""
    text = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _extent_text(collection: Mapping[str, Any]) -> tuple[str | None, str | None]:
    spatial = temporal = None
    try:
        west, south, east, north = collection["extent"]["spatial"]["bbox"][0][:4]
        spatial = f"{west}, {south}, {east}, {north}"
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    try:
        start, end = collection["extent"]["temporal"]["interval"][0][:2]
        if start or end:
            temporal = f"{(start or '')[:10] or '…'} – {(end or '')[:10] or 'ongoing'}"
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return spatial, temporal


def _page(collection: Mapping[str, Any], dataset: Mapping[str, Any], page_url: str | None, app_url: str) -> str:
    esc = html.escape
    platform = public_name()
    title = str(collection.get("title") or collection["id"])
    description = str(collection.get("description") or "")
    meta = description if len(description) <= _META_DESCRIPTION_MAX else description[: _META_DESCRIPTION_MAX - 1] + "…"
    rows: list[tuple[str, str]] = []
    providers = [p["name"] for p in collection.get("providers") or () if p.get("name")]
    if providers:
        rows.append(("Provider", esc(", ".join(dict.fromkeys(providers)))))
    licence = next((link for link in collection.get("links") or () if link.get("rel") == "license"), None)
    if licence is not None:
        name = licence.get("title") or collection.get("license") or licence["href"]
        rows.append(("License", f'<a href="{esc(licence["href"])}" rel="license">{esc(str(name))}</a>'))
    spatial, temporal = _extent_text(collection)
    if spatial:
        rows.append(("Spatial extent", esc(spatial)))
    if temporal:
        rows.append(("Temporal extent", esc(temporal)))
    if collection.get("sci:doi"):
        doi = f"https://doi.org/{collection['sci:doi']}"
        rows.append(("DOI", f'<a href="{esc(doi)}">{esc(str(collection["sci:doi"]))}</a>'))
    table = "".join(f"<tr><th>{label}</th><td>{value}</td></tr>" for label, value in rows)
    canonical = f'<link rel="canonical" href="{esc(page_url)}">' if page_url else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)} – {esc(platform)}</title>"
        f'<meta name="description" content="{esc(meta)}">{canonical}'
        f"<style>{_STYLE}</style>"
        f'<script type="application/ld+json">{_json_ld(dataset)}</script>'
        f"</head><body><main><h1>{esc(title)}</h1><p>{esc(description)}</p>"
        f"<table>{table}</table>"
        f'<a class="open" href="{esc(app_url)}">Open in {esc(platform)}</a>'
        "</main></body></html>"
    )


def _xml(body: str) -> Response:
    return Response(
        content=f'<?xml version="1.0" encoding="UTF-8"?>\n{body}',
        media_type="application/xml",
        headers={"Cache-Control": _CACHE_CONTROL},
    )


def build_router(
    registry: DatasetRegistry, public_base: str | None, *, max_urls: int = SITEMAP_MAX_URLS
) -> APIRouter:
    """The routes of this module over the public full entries of ``registry``; ``max_urls`` per sitemap part."""
    if not 1 <= max_urls <= SITEMAP_MAX_URLS:
        raise ValueError(f"max_urls must lie between 1 and {SITEMAP_MAX_URLS}")
    entries = {config.dataset_id: config for config in registry if _public(config)}
    ids = sorted(entries)
    parts = max(1, -(-len(ids) // max_urls))
    router = APIRouter()

    def _sitemap_base() -> str:
        if public_base is None:
            raise HTTPException(status_code=404)
        return public_base

    @router.get("/datasets/{dataset_id}", response_class=HTMLResponse)
    async def dataset_page(dataset_id: str) -> HTMLResponse:
        config = entries.get(dataset_id) if _ID.fullmatch(dataset_id) else None
        if config is None:
            raise HTTPException(status_code=404)
        collection = to_stac_collection(config, registry.key_provider(config))
        page_url = f"{public_base}/datasets/{dataset_id}" if public_base else None
        dataset = to_schema_org_dataset(
            collection,
            page_url=page_url,
            catalog_url=f"{public_base}/" if public_base else None,
            items_url=f"{public_base}/stac/collections/{dataset_id}/items" if public_base else None,
            catalog_name=public_name(),
        )
        app_url = f"{public_base or ''}/?dataset={dataset_id}"
        return HTMLResponse(_page(collection, dataset, page_url, app_url), headers={"Cache-Control": _CACHE_CONTROL})

    @router.get("/sitemap.xml")
    async def sitemap_index() -> Response:
        base = _sitemap_base()
        listed = "".join(
            f"<sitemap><loc>{html.escape(base)}/sitemaps/datasets-{n}.xml</loc></sitemap>" for n in range(1, parts + 1)
        )
        return _xml(f'<sitemapindex xmlns="{_SITEMAP_NS}">{listed}</sitemapindex>')

    @router.get("/sitemaps/{name}")
    async def sitemap_part(name: str) -> Response:
        base = _sitemap_base()
        match = _PART.fullmatch(name)
        if match is None or int(match[1]) > parts:
            raise HTTPException(status_code=404)
        start = (int(match[1]) - 1) * max_urls
        urls = "".join(
            f"<url><loc>{html.escape(base)}/datasets/{dataset_id}</loc></url>"
            for dataset_id in ids[start : start + max_urls]
        )
        return _xml(f'<urlset xmlns="{_SITEMAP_NS}">{urls}</urlset>')

    @router.get("/robots.txt", response_class=PlainTextResponse)
    async def robots() -> PlainTextResponse:
        base = _sitemap_base()
        lines = ["User-agent: *", *(f"Disallow: {path}" for path in _DISALLOWED), f"Sitemap: {base}/sitemap.xml", ""]
        return PlainTextResponse("\n".join(lines), headers={"Cache-Control": _CACHE_CONTROL})

    return router
