"""A STAC Collection as a schema.org ``Dataset``, for the JSON-LD of a dataset's own page (M5-25).

One mapping for full and listed entries alike: both are STAC Collections. Nothing is made up: a field the collection
lacks is left out. Field choice and spellings: ``docs/plans/m5/m5-25-json-ld-sitemap.md`` §3.3.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from earthx.public_name import DEFAULT_NAME

__all__ = ["DESCRIPTION_MAX", "to_schema_org_dataset"]

#: Google Dataset Search reads at most this many characters of a description.
DESCRIPTION_MAX = 5000
_ELLIPSIS = "…"
#: Kinds of access that need no account (adr/0027 §6.1).
_FREE_ACCOUNTS = frozenset({"none", "anonymous_token"})


def _organization(provider: Mapping[str, Any]) -> dict[str, object]:
    fields: dict[str, object] = {"@type": "Organization", "name": provider["name"]}
    if provider.get("url"):
        fields["url"] = provider["url"]
    return fields


def _with_role(providers: Sequence[Mapping[str, Any]], role: str) -> list[Mapping[str, Any]]:
    return [p for p in providers if role in (p.get("roles") or ())]


def _description(text: str) -> str:
    if len(text) <= DESCRIPTION_MAX:
        return text
    return text[: DESCRIPTION_MAX - len(_ELLIPSIS)].rstrip() + _ELLIPSIS


def _link(collection: Mapping[str, Any], rel: str) -> Mapping[str, Any] | None:
    return next((link for link in collection.get("links") or () if link.get("rel") == rel and link.get("href")), None)


def _license(collection: Mapping[str, Any]) -> str | None:
    link = _link(collection, "license")
    if link is not None:
        return str(link["href"])
    spdx = collection.get("license")
    if isinstance(spdx, str) and spdx and spdx not in {"proprietary", "other", "various"}:
        return f"https://spdx.org/licenses/{spdx}.html"
    return None


def _spatial(collection: Mapping[str, Any]) -> dict[str, object] | None:
    try:
        west, south, east, north = collection["extent"]["spatial"]["bbox"][0][:4]
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in (west, south, east, north)):
        return None
    # schema.org GeoShape `box`: two points "lat lon", the south-west corner first.
    return {"@type": "Place", "geo": {"@type": "GeoShape", "box": f"{south} {west} {north} {east}"}}


def _temporal(collection: Mapping[str, Any]) -> str | None:
    try:
        start, end = collection["extent"]["temporal"]["interval"][0][:2]
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if start is None and end is None:
        return None
    return f"{start or '..'}/{end or '..'}"


def to_schema_org_dataset(
    collection: Mapping[str, Any],
    *,
    page_url: str | None,
    catalog_url: str | None,
    items_url: str | None,
    catalog_name: str = DEFAULT_NAME,
) -> dict[str, object]:
    """The ``Dataset`` of ``collection``.

    ``page_url`` is the dataset's own page, ``catalog_url`` the platform's home, ``items_url`` the item list of a full
    entry in the platform's STAC API; each is ``None`` where there is no absolute address for it. ``catalog_name`` is
    the platform's public name (``earthx.public_name``).
    """
    dataset: dict[str, object] = {
        "@context": "https://schema.org/",
        "@type": "Dataset",
        "name": collection.get("title") or collection["id"],
    }
    if collection.get("description"):
        dataset["description"] = _description(str(collection["description"]))
    if page_url:
        dataset["url"] = page_url
    doi = collection.get("sci:doi")
    if doi:
        dataset["identifier"] = f"https://doi.org/{doi}"
    if collection.get("sci:citation"):
        dataset["citation"] = collection["sci:citation"]
    if collection.get("keywords"):
        dataset["keywords"] = list(collection["keywords"])
    if licence := _license(collection):
        dataset["license"] = licence
    providers = [p for p in collection.get("providers") or () if isinstance(p, Mapping) and p.get("name")]
    if creators := _with_role(providers, "producer"):
        dataset["creator"] = [_organization(p) for p in creators]
    publisher = (_with_role(providers, "licensor") or creators or [None])[0]
    if publisher is not None:
        dataset["publisher"] = _organization(publisher)
    account = (collection.get("earthx:access") or {}).get("account")
    if account is not None:
        dataset["isAccessibleForFree"] = account in _FREE_ACCOUNTS
    if spatial := _spatial(collection):
        dataset["spatialCoverage"] = spatial
    if temporal := _temporal(collection):
        dataset["temporalCoverage"] = temporal
    distribution = _distribution(collection, items_url)
    if distribution:
        dataset["distribution"] = distribution
    if collection.get("earthx:entry") == "listed" and (source := _link(collection, "via")) is not None:
        dataset["isBasedOn"] = source["href"]
    catalog: dict[str, object] = {"@type": "DataCatalog", "name": catalog_name}
    if catalog_url:
        catalog["url"] = catalog_url
    dataset["includedInDataCatalog"] = catalog
    return dataset


def _distribution(collection: Mapping[str, Any], items_url: str | None) -> list[dict[str, object]]:
    if collection.get("earthx:entry") == "listed":
        source = _link(collection, "via")
        if source is None:
            return []
        download: dict[str, object] = {"@type": "DataDownload", "contentUrl": source["href"]}
        if source.get("type"):
            download["encodingFormat"] = source["type"]
        return [download]
    if items_url is None:
        return []
    return [{"@type": "DataDownload", "contentUrl": items_url, "encodingFormat": "application/geo+json"}]
