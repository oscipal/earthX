"""Rows for the tests of the search for display blocks: entries with a visible block under ``example.org``, and a
made-up licence catalogue, so that no grade of Otto's changes what a test expects (adr/0039 A12a)."""

from __future__ import annotations

from datetime import date
from types import MappingProxyType

import psycopg

from earthx.catalog.display import DisplayRules
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from tests.integration.listed_rows import insert_row

OFF = DisplayRules(paid_offer=False)
ON = DisplayRules(paid_offer=True)


def term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": term(f"lic-{c.lower()}", c) for c in ("K1", "K2", "K3", "K4", "K5", "K6")})
BAVARIA = (11.2, 48.2, 11.6, 48.4)


def area_of(west: float, south: float, east: float, north: float) -> dict:
    """A search area: a rectangle as GeoJSON."""
    return {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]]}


def entry(conn: psycopg.Connection, dataset_id: str, *, licence: str | None = "lic-k1", span: str | None = None,
           category: str | None = None, **row: object) -> None:
    insert_row(conn, dataset_id, **row)
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s, time_span = %s::tstzrange, "
        "category = coalesce(%s, category) WHERE dataset_id = %s",
        (licence, span, category, dataset_id),
    )


def block(conn: psycopg.Connection, dataset_id: str, *, bounds: tuple[float, float, float, float] | None = BAVARIA,
           kind: str = "map_wms", host: str = "maps.example.org", tier: str = "display",
           state: str = "display_visible", approved: bool = True) -> None:
    vector = kind == "vector"
    conn.execute(
        """
        INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, format, legend, version, bounds,
            min_zoom, max_zoom, checked_at, tier, state, hidden_reason, approved_on, artifact, tile_matrix_set)
        VALUES (%s, %s, %s, %s, %s, 'style', 'v1', CASE WHEN %s::float8 IS NOT NULL THEN ST_MakeEnvelope(%s, %s, %s, %s, 4326) END,
                4, 18, now(), %s, %s, %s, %s, %s, %s)
        """,
        (dataset_id, kind, f"https://{host}/ows?SERVICE=WMS", None if vector else "layer-a",
         None if vector else "image/png", *((bounds[0], *bounds) if bounds else (None,) * 5), tier, state,
         "check_failed" if state == "display_hidden" else None, date(2026, 11, 30) if approved else None,
         f"display/{dataset_id}/abcd1234/" if vector else None, "GoogleMapsCompatible" if kind == "map_wmts" else None),
    )


def shown(conn: psycopg.Connection, dataset_id: str, *, bbox: tuple[float, float, float, float] | None = BAVARIA,
           bounds: tuple[float, float, float, float] | None = BAVARIA, licence: str | None = "lic-k1",
           span: str | None = None, **block_values: object) -> None:
    """An entry and its visible block; ``bbox`` the footprint of the entry, ``bounds`` the extent of the source."""
    entry(conn, dataset_id, licence=licence, span=span, bbox=bbox, title=f"Entry {dataset_id}")
    block(conn, dataset_id, bounds=bounds, **block_values)


RASTER_VERSION = "abcd1234"


def raster_ready(conn: psycopg.Connection, dataset_id: str, *, mode: str = "convert", job_version: str | None = None,
                 values_version: str = RASTER_VERSION) -> None:
    """Make the raster block of ``dataset_id`` one a tile can be drawn of (A14b): a version as the step writes it, its
    values (migration 050) and the files of a copy; for a block read in place, the job of the entry in ``job_version``
    (the same version unless named)."""
    conn.execute(
        "UPDATE public.earthx_listed_display SET version = %s, artifact = %s WHERE dataset_id = %s AND kind = 'raster'",
        (RASTER_VERSION, f"display/{dataset_id}/{RASTER_VERSION}/" if mode == "convert" else None, dataset_id),
    )
    conn.execute(
        "INSERT INTO public.earthx_display_raster (dataset_id, version, mode, format, bands, data_type, look,"
        " rescale_min, rescale_max) VALUES (%s, %s, %s, 'geotiff', 1, 'uint16', 'grey', 0, 100)",
        (dataset_id, values_version, mode),
    )
    if mode == "direct":
        conn.execute(
            "INSERT INTO public.earthx_display_convert (dataset_id, profile, version, source, host, mode, format, status)"
            " VALUES (%s, 'raster-file', %s, 'https://files.example.org/x.tif', 'files.example.org', 'direct', 'geotiff',"
            " 'queued')",
            (dataset_id, job_version or RASTER_VERSION),
        )
