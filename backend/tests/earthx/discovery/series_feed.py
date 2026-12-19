"""A synthetic INSPIRE ATOM service feed in the shape of the BEV's, as Otto's check ``bev-atom-roh`` showed it
(19.12.2026, plan ``docs/plans/m5/m5-67-harvest-automatisch.md`` §25): every entry has a code of its own, a DOI at
``doi.org``, no namespace, and exactly two links, ``describedby`` (``application/xml``, a CSW request) and ``alternate``
(``application/atom+xml``, the dataset feed), both carrying the uuid of the code. The titles of tiles and series have
the form found there; hosts, the DOI prefix, uuids, tiles, dates and texts are made up."""

from __future__ import annotations

import uuid

HOST = "feeds.example.org"
ENDPOINT = f"https://{HOST}/geonetwork/srv/atom"
SERVICE = f"{ENDPOINT}/describe/service?uuid=1"
DOI_PREFIX = "10.99999"
#: As long as the statement of the BEV (75 characters), and as little a licence: it only speaks of access.
RIGHTS = "Public access to this synthetic product is subject to no restriction at all"
MODELS = ("DTM", "DSM")
DAYS = ("15.09.2023", "15.09.2024", "15.09.2025")
TILES = ("CRS3035RES50000mN2650000E4800000", "CRS3035RES50000mN2700000E4800000")


def entry_uuid(title: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://{HOST}/{title}"))


def doi_name(title: str) -> str:
    return f"{DOI_PREFIX}/{entry_uuid(title)}"


def series_title(model: str, day: str) -> str:
    return f"Serie ALS {model} Höhenraster 1m Stichtag {day}"


def tile_title(model: str, tile: str, day: str) -> str:
    return f"ALS {model} {tile} Höhenraster 1m Stichtag {day}"


def titles() -> tuple[list[str], list[str]]:
    """The titles of the series and of the tiles."""
    series = [series_title(model, day) for model in MODELS for day in DAYS]
    tiles = [tile_title(model, tile, day) for model in MODELS for tile in TILES for day in DAYS]
    return series, tiles


def entry(
    title: str, *, code: str | None = None, polygon: str = "46.4 9.5 46.4 17.2 49.0 17.2 49.0 9.5 46.4 9.5"
) -> str:
    """One entry as the BEV writes it; ``code`` replaces the DOI (an empty text drops the element)."""
    key = entry_uuid(title)
    code = f"https://doi.org/{doi_name(title)}" if code is None else code
    last = title.rsplit(" ", 1)[1]
    day, month, year = last.split(".") if "." in last else last.split("-")[::-1]
    identifier = (
        f"<inspire_dls:spatial_dataset_identifier_code>{code}</inspire_dls:spatial_dataset_identifier_code>"
        if code
        else ""
    )
    return (
        f"<entry><title>{title}</title><id>{ENDPOINT}/describe/dataset?uuid={key}</id>"
        f"<updated>{year}-{month}-{int(day) + 1:02d}T08:00:00Z</updated>"
        "<author><name>Jane Doe</name><email>jane@example.org</email></author>"
        "<category term='http://www.opengis.net/def/crs/EPSG/0/3035' label='EPSG:3035'/>"
        f"{identifier}<rights>{RIGHTS}</rights>"
        "<summary type='html'>&lt;p&gt;Elevation model, 1 m.&lt;/p&gt;</summary>"
        f"<georss:polygon>{polygon}</georss:polygon>"
        f"<link rel='describedby' type='application/xml' href='https://{HOST}/geonetwork/srv/ger/csw?service=CSW"
        f"&amp;request=GetRecordById&amp;id={key}&amp;outputSchema=http://www.isotc211.org/2005/gmd'/>"
        f"<link rel='alternate' type='application/atom+xml' href='{ENDPOINT}/describe/dataset?language=ger"
        f"&amp;spatial_dataset_identifier_code={key}'/></entry>"
    )


def feed(*entries: str) -> bytes:
    """The service feed with ``entries``, by default every series and tile."""
    if not entries:
        series, tiles = titles()
        entries = tuple(entry(title) for title in series + tiles)
    return (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:georss='http://www.georss.org/georss'"
        " xmlns:inspire_dls='http://inspire.ec.europa.eu/schemas/inspire_dls/1.0'>"
        f"<title>ALS EL Höhendaten</title><rights>{RIGHTS}</rights>" + "".join(entries) + "</feed>"
    ).encode()
