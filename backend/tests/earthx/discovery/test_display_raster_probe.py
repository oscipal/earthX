"""The probe of a raster file (A14 §5.2): ``HEAD``, the type before any byte, then the first 16 KB and their signature.

Every answer is made up here; the TIFFs are written by GDAL in memory, small and synthetic (adr/0002).
"""

from __future__ import annotations

import asyncio

import numpy as np
import pytest
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.listed_raster import raster_file_version
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import (
    PROBES,
    Draft,
    Note,
    RasterDraft,
    head_raster_file,
    probe_raster_file,
    vector_version,
)

PROFILE = read_display_profiles()["raster-file"]
HREF = "https://data.example.org/files/dem.tif?id=7"
RULES = DisplayRules(paid_offer=False)


SWISS = CRS.from_epsg(2056)


def _tiff(*, driver: str = "GTiff", crs: CRS | None = SWISS, width: int = 256, height: int = 256,
          **options: object) -> bytes:
    data = (np.arange(width * height, dtype="uint16") % 251).reshape(height, width)
    profile = {"driver": driver, "width": width, "height": height, "count": 1, "dtype": "uint16",
               "transform": from_origin(2_600_000, 1_200_000, 10, 10), **options}
    if crs is not None:
        profile["crs"] = crs
    with MemoryFile() as memory:
        with memory.open(**profile) as dst:
            dst.write(data, 1)
        return memory.read()


COG = _tiff(driver="COG", blocksize=128, overview_resampling="average")
COG_NO_OVERVIEWS = _tiff(driver="COG", blocksize=128, overviews="NONE")
#: 6 000 strips of one row: their offsets and counts (48 KB) lie before the values of the GeoKeys.
LONG_INDEX = _tiff(width=16, height=6000, blockysize=1)
STRIPS = _tiff()
TILED_NO_OVERVIEWS = _tiff(tiled=True, blockxsize=128, blockysize=128)
PLAIN = _tiff(crs=None)


def answers(head: Answer, get: Answer | None = None, href: str = HREF) -> tuple[object, list[str]]:
    asked: list[str] = []
    head_answer = head

    async def fetch(url: str, *, head: bool = False, first: int | None = None) -> Answer:
        assert url == href
        if head:
            asked.append("head")
            return head_answer
        asked.append(f"get:{first}")
        assert get is not None, "nothing may be read after this HEAD"
        return get

    return fetch, asked


def probe(head: Answer, get: Answer | None = None, rules: DisplayRules = RULES,
          href: str = HREF) -> tuple[Draft | Note, list[str]]:
    fetch, asked = answers(head, get, href)
    return asyncio.run(probe_raster_file({"href": href, "format": "TIFF"}, PROFILE, fetch, rules=rules)), asked


def ok(content_type: str | None = "image/tiff", size: int | None = 4_000_000, **extra: str) -> Answer:
    headers: dict[str, str] = {"ETag": '"v1"', **extra}
    if size is not None:
        headers["Content-Length"] = str(size)
    return Answer(200, content_type, b"", headers)


def part(body: bytes, total: int = 4_000_000, content_type: str | None = "image/tiff") -> Answer:
    return Answer(206, content_type, body[:16384], {"Content-Range": f"bytes 0-16383/{total}"})


def whole(body: bytes, content_type: str | None = "application/octet-stream", **headers: str) -> Answer:
    return Answer(200, content_type, body[:16384], headers)


def test_raster_file_has_its_probe() -> None:
    assert PROBES["raster-file"] is probe_raster_file
    assert PROFILE.probe_from == "A14"


def test_a_cog_from_a_server_with_range_is_read_directly() -> None:
    found, asked = probe(ok(), part(COG))
    assert isinstance(found, Draft) and found.raster == RasterDraft("direct", "cog", 4_000_000)
    assert (found.address.kind, found.address.endpoint, found.address.legend) == (DisplayKind.RASTER, HREF, "style")
    assert asked == ["head", "get:16384"]


@pytest.mark.parametrize("href", ["https://data.example.org/files/dem.php?id=7", "https://data.example.org/dem.jpg",
                                  "https://data.example.org/dem.tif/download"])
def test_a_cog_at_an_address_gdal_does_not_read_in_place_is_converted(href: str) -> None:
    """GDAL reads in place only `.tif` and `.tiff` (`gateway.gdal.ALLOWED_EXTENSIONS`); the query does not count."""
    found, _ = probe(ok(), part(COG), href=href)
    assert isinstance(found, Draft) and found.raster == RasterDraft("convert", "cog", 4_000_000)


def test_a_cog_from_a_server_without_range_is_converted() -> None:
    found, _ = probe(ok(), whole(COG))
    assert isinstance(found, Draft) and found.raster == RasterDraft("convert", "cog", 4_000_000)


@pytest.mark.parametrize("body", [STRIPS, TILED_NO_OVERVIEWS], ids=["strips", "tiled_without_overviews"])
def test_a_geotiff_without_tiles_and_overviews_is_converted(body: bytes) -> None:
    """F2 = 1: a tiled GeoTIFF without overviews is copied like one in strips."""
    found, _ = probe(ok(), part(body))
    assert isinstance(found, Draft) and found.raster == RasterDraft("convert", "geotiff", 4_000_000)


def test_a_tiff_without_geokeys_is_no_georef() -> None:
    assert probe(ok(), part(PLAIN))[0] == Note("no_georef")


def test_a_geotiff_without_an_epsg_code_is_crs_unknown() -> None:
    """Abort rule 11: a user-defined CRS has GeoKeys, but no code."""
    body = _tiff(crs=CRS.from_proj4("+proj=tmerc +lat_0=0 +lon_0=9.5 +k=1 +x_0=0 +y_0=0 +ellps=bessel +units=m"))
    assert probe(ok(), part(body))[0] == Note("crs_unknown")


def test_geokeys_beyond_the_first_bytes_leave_the_crs_to_the_worker() -> None:
    """A long strip index before the GeoKeys is no unknown CRS: the file is converted, and the worker reads its CRS."""
    found, _ = probe(ok(), part(LONG_INDEX))
    assert isinstance(found, Draft) and found.raster == RasterDraft("convert", "geotiff", 4_000_000)


@pytest.mark.parametrize(
    ("content_type", "note"),
    [
        ("text/html; charset=utf-8", Note("landing_page")),
        ("application/xhtml+xml", Note("landing_page")),
        ("application/pdf", Note("not_raster", ("pdf",))),
        ("application/xml", Note("not_raster", ("xml",))),
        ("text/xml", Note("not_raster", ("xml",))),
        ("text/csv", Note("not_raster", ("csv",))),
        ("application/json", Note("not_raster", ("json",))),
        ("application/vnd.ogc.se+xml", Note("not_raster", ("xml",))),
    ],
)
def test_the_type_of_the_head_decides_before_anything_is_read(content_type: str, note: Note) -> None:
    found, asked = probe(ok(content_type))
    assert found == note and asked == ["head"]


@pytest.mark.parametrize(
    ("body", "content_type", "note"),
    [
        (b"<!DOCTYPE html><html><body>Download</body></html>", "image/tiff", Note("landing_page")),
        (b"  <?xml version='1.0'?><csw:Record/>", "application/octet-stream", Note("not_raster", ("xml",))),
        (b"%PDF-1.7\n", None, Note("not_raster", ("pdf",))),
        (b"-----BEGIN PGP SIGNATURE-----\n", "text/plain", Note("not_raster", ("signature",))),
        (b"\x89PNG\r\n\x1a\n", "image/tiff", Note("not_raster", ("png",))),
        (b"just text", "text/plain", Note("not_raster", ("unknown",))),
        (b"", "image/tiff", Note("not_raster", ("empty",))),
        (b"PK\x03\x04" + b"\x00" * 60, "application/zip", Note("raster_zip")),
        (b"CDF\x01" + b"\x00" * 60, "application/x-netcdf", Note("raster_cube", ("netcdf",))),
        (b"\x89HDF\r\n\x1a\n" + b"\x00" * 60, None, Note("raster_cube", ("hdf5",))),
    ],
)
def test_the_first_bytes_decide_whatever_the_type_says(body: bytes, content_type: str | None, note: Note) -> None:
    assert probe(ok(content_type), part(body, content_type=content_type))[0] == note


@pytest.mark.parametrize(
    ("body", "format_"),
    [
        (b"ncols 10\nnrows 10\nxllcorner 0\n", "asciigrid"),
        (b"\x00\x00\x00\x0cjP  \r\n\x87\n" + b"\x00" * 40, "jpeg2000"),
        (b"\xffO\xffQ" + b"\x00" * 40, "jpeg2000"),
        (b"EHFA_HEADER_TAG\x00" + b"\x00" * 40, "img"),
    ],
)
def test_other_raster_formats_are_converted(body: bytes, format_: str) -> None:
    """An ASCII grid as text/plain, a TIFF behind .php: the bytes count, not the type or the extension."""
    found, _ = probe(ok("text/plain"), part(body, content_type="text/plain"))
    assert isinstance(found, Draft) and found.raster == RasterDraft("convert", format_, 4_000_000)


def test_a_wrong_type_with_a_right_signature_is_a_raster() -> None:
    found, _ = probe(ok("application/x-download"), part(COG, content_type="application/x-download"))
    assert isinstance(found, Draft) and found.raster.mode == "direct"


OVER = RULES.max_raster_bytes + 1


def test_a_file_over_the_limit_gdal_cannot_read_in_place_is_too_large_before_it_is_read() -> None:
    found, asked = probe(ok(size=OVER), href="https://data.example.org/files/dem.php?id=7")
    assert found == Note("too_large") and asked == ["head"]
    small = DisplayRules(paid_offer=False, max_raster_bytes=1024 * 1024)
    found, asked = probe(ok(size=1024 * 1024 + 1), rules=small, href="https://data.example.org/dem.jp2")
    assert found == Note("too_large") and asked == ["head"]


def test_a_cog_over_the_limit_with_internal_overviews_is_read_directly() -> None:
    """F4 (Otto 05.12.2026): the limit holds for copies; a COG over it is read in place if it has overviews."""
    found, asked = probe(ok(size=OVER), part(COG, total=OVER))
    assert isinstance(found, Draft) and found.raster == RasterDraft("direct", "cog", OVER)
    assert asked == ["head", "get:16384"]


@pytest.mark.parametrize(("get", "case"), [
    (part(COG_NO_OVERVIEWS, total=OVER), "cog_without_overviews"),
    (part(TILED_NO_OVERVIEWS, total=OVER), "tiled_without_overviews"),
    (part(STRIPS, total=OVER), "strips"),
    (whole(COG), "without_range"),
    (part(b"\x00\x00\x00\x0cjP  \r\n\x87\n" + b"\x00" * 64, total=OVER), "jpeg2000"),
    (part(b"PK\x03\x04" + b"\x00" * 64, total=OVER), "zip"),
], ids=lambda value: value if isinstance(value, str) else "")
def test_a_file_over_the_limit_that_would_be_copied_is_too_large(get: Answer, case: str) -> None:
    assert probe(ok(size=OVER), get)[0] == Note("too_large"), case


def test_without_a_size_in_the_head_the_range_names_it() -> None:
    found, _ = probe(ok(size=None), part(STRIPS, total=OVER))
    assert found == Note("too_large")
    found, _ = probe(ok(size=None), part(COG, total=OVER))
    assert isinstance(found, Draft) and found.raster == RasterDraft("direct", "cog", OVER)
    found, _ = probe(ok(size=None), part(COG, total=5000))
    assert isinstance(found, Draft) and found.raster.size == 5000


def test_a_file_without_any_size_stays_unknown() -> None:
    found, _ = probe(ok(size=None), whole(STRIPS))
    assert isinstance(found, Draft) and found.raster.size is None


def test_without_head_and_range_the_length_of_the_whole_answer_names_the_size() -> None:
    no_head = Answer(405, None, b"", {})
    found, _ = probe(no_head, whole(STRIPS, **{"Content-Length": "4000000"}))
    assert isinstance(found, Draft) and found.raster.size == 4_000_000
    found, _ = probe(no_head, whole(STRIPS, **{"Content-Length": str(RULES.max_raster_bytes + 1)}))
    assert found == Note("too_large")


@pytest.mark.parametrize("headers", [{"Content-Length": "0"}, {"Content-Length": "900", "Content-Encoding": "gzip"}],
                         ids=["zero", "encoded"])
def test_a_length_of_zero_or_of_an_encoded_body_is_no_size(headers: dict[str, str]) -> None:
    head = Answer(200, "image/tiff", b"", {"ETag": '"v1"', **headers})
    found, _ = probe(head, part(COG, total=5000))
    assert isinstance(found, Draft) and found.raster.size == 5000, "the total of the 206 names it instead"


@pytest.mark.parametrize("status", [404, 403, 500])
def test_a_head_that_is_no_200_is_a_note(status: int) -> None:
    found, asked = probe(Answer(status, None, b"", {}))
    assert found == Note(f"http_{status}") and asked == ["head"]


def test_a_server_without_head_is_asked_by_get_and_its_type_counts_there() -> None:
    assert probe(Answer(405, None, b"", {}), whole(b"<html>", "text/html"))[0] == Note("landing_page")
    found, _ = probe(Answer(501, None, b"", {}), part(COG))
    assert isinstance(found, Draft) and found.raster.mode == "direct"


def test_a_get_that_is_no_200_or_206_is_a_note() -> None:
    assert probe(ok(), Answer(416, None, b"", {}))[0] == Note("http_416")


def _version(head: Answer, get: Answer) -> str:
    found, _ = probe(head, get)
    assert isinstance(found, Draft)
    return found.address.version


def test_the_version_follows_etag_and_size_not_the_bytes_read() -> None:
    first = _version(ok(), part(COG))
    assert first == _version(ok(), whole(COG)), "the same file, whether the server ranges or not"
    assert first != _version(ok(ETag='"v2"'), part(COG))
    assert first != _version(ok(size=4_000_001), part(COG))
    no_head = Answer(405, None, b"", {})
    ranged = Answer(206, "image/tiff", COG[:16384], {"ETag": '"v1"', "Content-Range": "bytes 0-16383/4000000"})
    assert first == _version(no_head, ranged), "the same file, whether the server answers HEAD or not"


def test_a_truncated_or_broken_tiff_header_never_raises() -> None:
    for body in (COG[:12], b"II*\x00\xff\xff\xff\x7f" + b"\x00" * 40, b"MM\x00+" + b"\x00" * 4):
        found, _ = probe(ok(), part(body))
        assert isinstance(found, Draft | Note)


LAST = RasterDraft("convert", "geotiff", None)


def head_only(
    head: Answer, last: RasterDraft | None = LAST, rules: DisplayRules = RULES, version: str | None = None,
    get: Answer | None = None,
) -> tuple[Draft | Note, list[str]]:
    """The recheck with the last job's way and the version of that job (the one this ``HEAD`` gives, unless named)."""
    if version is None:
        probed, _ = probe(head, part(COG))
        version = probed.address.version if isinstance(probed, Draft) else None
    fetch, asked = answers(head, get)
    return asyncio.run(head_raster_file({"href": HREF}, fetch, rules=rules, last=last, last_version=version)), asked


@pytest.mark.parametrize("body", [COG, STRIPS], ids=["cog", "strips"])
@pytest.mark.parametrize("headers", [{"ETag": '"v1"'}, {"ETag": '"v2"', "Last-Modified": "Mon, 01 Dec 2026 10:00:00 GMT"},
                                     {}])
def test_the_head_alone_names_the_version_the_probe_computes(body: bytes, headers: dict[str, str]) -> None:
    head = ok(**headers)
    probed, _ = probe(head, part(body))
    named, asked = head_only(head)
    assert isinstance(probed, Draft) and isinstance(named, Draft)
    assert named.address == probed.address and asked == ["head"], "one HEAD, nothing read"
    assert named.raster == RasterDraft(LAST.mode, LAST.format, 4_000_000), "the way of the last job, the size of the HEAD"


def test_a_head_without_a_size_or_a_server_without_head_runs_the_whole_probe() -> None:
    """A HEAD alone gives no version there that the probe would compute: a size from the Range answer is part of it."""
    for head in (ok(size=None), Answer(405, None, b"", {"ETag": "ignored"}), Answer(501, None, b"", {})):
        fetch, asked = answers(head, part(COG))
        named = asyncio.run(head_raster_file({"href": HREF}, fetch, rules=RULES, last=LAST, last_version="v1"))
        probed, _ = probe(head, part(COG))
        assert isinstance(named, Draft) and isinstance(probed, Draft)
        assert named == probed and asked == ["head", "get:16384"], "one HEAD and the Range, as the probe asks"


def test_a_new_version_is_probed_whole_for_its_own_way_and_format() -> None:
    """A file that changed may be another kind of file: a COG that became strips is converted, not read in place."""
    cog_head = ok(ETag='"v1"')
    old, _ = probe(cog_head, part(COG))
    assert isinstance(old, Draft) and old.raster == RasterDraft("direct", "cog", 4_000_000)
    last = RasterDraft("direct", "cog", None)
    new_head = ok(ETag='"v2"')
    named, asked = head_only(new_head, last, version=old.address.version, get=part(STRIPS))
    probed, _ = probe(new_head, part(STRIPS))
    assert asked == ["head", "get:16384"], "a different version asks the first 16 KB"
    assert isinstance(named, Draft) and named == probed
    assert named.raster == RasterDraft("convert", "geotiff", 4_000_000) and named.address.version != old.address.version
    same, asked = head_only(cog_head, last, version=old.address.version)
    assert asked == ["head"] and isinstance(same, Draft) and same.raster == RasterDraft("direct", "cog", 4_000_000)


def test_a_job_whose_version_is_not_known_is_probed_whole() -> None:
    fetch, asked = answers(ok(), part(COG))
    found = asyncio.run(head_raster_file({"href": HREF}, fetch, rules=RULES, last=LAST))
    assert isinstance(found, Draft) and found.raster == RasterDraft("direct", "cog", 4_000_000)
    assert asked == ["head", "get:16384"]


def test_without_a_job_to_take_the_way_from_the_whole_probe_runs() -> None:
    fetch, asked = answers(ok(), part(COG))
    found = asyncio.run(head_raster_file({"href": HREF}, fetch, rules=RULES))
    assert isinstance(found, Draft) and found.raster == RasterDraft("direct", "cog", 4_000_000)
    assert asked == ["head", "get:16384"]


@pytest.mark.parametrize(
    ("head", "note"),
    [
        (Answer(404, None, b"", {}), Note("http_404")),
        (Answer(503, None, b"", {}), Note("http_503")),
        (ok("text/html; charset=utf-8"), Note("landing_page")),
        (ok("application/pdf"), Note("not_raster", ("pdf",))),
    ],
)
def test_a_head_that_shows_no_raster_is_the_note_of_the_probe(head: Answer, note: Note) -> None:
    named, asked = head_only(head)
    assert named == note and asked == ["head"]
    assert probe(head)[0] == note


def test_a_file_over_the_limit_at_an_address_gdal_cannot_read_is_too_large_by_its_head() -> None:
    href = "https://data.example.org/files/dem.php?id=7"
    fetch, asked = answers(ok(size=OVER), href=href)
    found = asyncio.run(head_raster_file({"href": href}, fetch, rules=RULES, last=LAST, last_version="v1"))
    assert found == Note("too_large") and asked == ["head"]


def test_a_direct_file_over_the_limit_is_probed_whole_and_stays_with_its_overviews() -> None:
    """F4: a recheck never makes a same-version direct block too_large; its 16 KB show the overviews again."""
    last = RasterDraft("direct", "cog", None)
    named, asked = head_only(ok(size=OVER), last, get=part(COG, total=OVER))
    assert isinstance(named, Draft) and named.raster == RasterDraft("direct", "cog", OVER)
    assert asked == ["head", "get:16384"]
    gone, _ = head_only(ok(size=OVER), last, version=named.address.version, get=part(COG_NO_OVERVIEWS, total=OVER))
    assert gone == Note("too_large"), "without overviews a file over the limit is no direct block"
    copied, _ = head_only(ok(size=OVER), LAST, version=named.address.version, get=part(STRIPS, total=OVER))
    assert copied == Note("too_large"), "a copy over the limit, under a lowered limit, too"


def test_the_head_changes_the_version_with_the_file() -> None:
    first, _ = head_only(ok(ETag='"a"'))
    second, _ = head_only(ok(ETag='"b"'))
    third, _ = head_only(ok(ETag='"a"', size=5_000_000))
    assert isinstance(first, Draft) and isinstance(second, Draft) and isinstance(third, Draft)
    assert len({first.address.version, second.address.version, third.address.version}) == 3


def test_the_version_of_a_raster_file_is_the_formula_of_the_vector_files_with_its_size() -> None:
    """A27: the check at a click computes the version in ``catalog.listed_raster``; it must be the probe's."""
    href = "https://files.example.org/dem.tif"
    headers = {"ETag": '"abc"', "Last-Modified": "Tue, 01 Dec 2026 10:00:00 GMT"}
    expected = vector_version(href, {"etag": '"abc"', "last-modified": "Tue, 01 Dec 2026 10:00:00 GMT",
                                     "content-length": "4096"})
    assert raster_file_version(href, headers, 4096) == expected
    assert raster_file_version(href, {}, None) == vector_version(href, {})
    assert raster_file_version(href, headers, 4097) != expected
