"""The local check ``a27-download`` (A27 F9): what it measures, and that it prints numbers only.

The measure runs on the stubbed routes of ``test_listed_raster_download`` (synthetic file, mock transport); nothing goes
out.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.responses import JSONResponse

from earthx.api import listed_raster_download_check as check
from earthx.api.listed_raster_download_check import crop_sides, main, size_class, window_around

from .test_listed_raster_download import ENTRY, ETAG, HOST, _Rig, cog  # noqa: F401 - cog is a fixture

_FORBIDDEN = re.compile(r"https?://|example\.org|[0-9a-f]{16}|dem\.tif|" + re.escape(ENTRY) + "|" + ETAG.strip('"'))


def test_a_size_is_named_by_its_class_only() -> None:
    assert size_class(None) == "unbekannt"
    assert size_class(9_999_999) == "unter 10 MB"
    assert size_class(10_000_000) == "10–100 MB"
    assert size_class(999_999_999) == "100 MB–1 GB"
    assert size_class(5_000_000_000) == "ab 1 GB"


def test_the_crops_are_the_fixed_sides_the_file_holds_and_the_largest_under_the_limit() -> None:
    assert crop_sides(20_000, 20_000, 3, 100_000_000) == [1024, 4096, 5196]
    assert crop_sides(2000, 3000, 3, 100_000_000) == [1024, 2000], "never larger than the file"
    assert crop_sides(500, 500, 3, 100_000_000) == [500]
    assert crop_sides(20_000, 20_000, 9, 500_000_000)[-1] == 6708


def test_the_window_is_at_the_middle_and_inside_the_file() -> None:
    assert window_around(100, 60, 20) == (40, 20, 20, 20)
    assert window_around(100, 60, 80) == (20, 0, 60, 60)


@pytest.mark.parametrize("sample", ["-1", "6", "two"])
def test_a_sample_outside_zero_to_five_is_refused(sample: str) -> None:
    with pytest.raises(SystemExit):
        main(["--sample", sample])


def _run(rig: _Rig, monkeypatch: pytest.MonkeyPatch, cog: Path) -> list[str]:  # noqa: F811
    from earthx.readers.cog import AssetPath

    def local(*_: object, **__: object) -> AssetPath:
        return AssetPath(str(cog), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

    async def listed(conn, dataset_id, version):  # noqa: ANN001, ANN202
        return replace(rig.entry, source_bytes=cog.stat().st_size)

    monkeypatch.setattr(check, "asset_path", local)
    monkeypatch.setattr(check, "copy_path", local)
    monkeypatch.setattr(check, "listed_file", listed)
    monkeypatch.setattr(rig.service.rasters, "resolve", lambda host, port: ("93.184.216.34", "93.184.216.35"))

    async def measure() -> list[str]:
        try:
            return await check._measure(rig.service, [ENTRY])
        finally:
            await rig.service.aclose()

    return asyncio.run(measure())


def test_the_measure_of_a_file_in_place_names_numbers_only(
    cog: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    rig = _Rig(cog, monkeypatch)
    lines = _run(rig, monkeypatch, cog)
    text = "\n".join(lines) + capsys.readouterr().err
    assert lines[0].startswith("sample 1: direkt, cog, 1 Band(e), uint16")
    assert "Größe der Datei: unter 10 MB" in text
    assert "Fassung beim Klick gleich der des Blocks: erste Frage ja" in text and "gemerkt ja" in text
    assert rig.source.heads == 1, "the second answer is the one kept"
    assert "Crawl-delay: nein" in text
    assert re.search(r"64² Pixel: Status 200, [0-9.]+ MB roh, ZIP [0-9.]+ MB", text)
    assert "host 1: 2 Adresse(n), 4 Plätze der Kacheln, 1 Platz für Zuschnitte, Crawl-delay nein" in text
    assert not _FORBIDDEN.search(text), _FORBIDDEN.search(text)


def test_a_host_with_a_crawl_delay_is_not_cropped(cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    rig = _Rig(cog, monkeypatch)
    rig.source.robots = "User-agent: *\nCrawl-delay: 3\n"
    text = "\n".join(_run(rig, monkeypatch, cog))
    assert "Crawl-delay: ja" in text and "Pixel:" not in text


def test_a_copy_is_cropped_with_the_limit_of_a_copy(cog: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    rig = _Rig(cog, monkeypatch)
    rig.as_copy()
    text = "\n".join(_run(rig, monkeypatch, cog))
    assert text.startswith("sample 1: Kopie") and "64² Pixel: Status 200" in text
    assert "Fassung" not in text and rig.source.heads == 0
    assert not _FORBIDDEN.search(text)


def test_only_entries_with_an_export_are_picked() -> None:
    drawable = [("a", "convert", True), ("b", "convert", False), ("c", "direct", True), ("d", "direct", True),
                ("e", "direct", False)]
    assert check._pick(drawable, 1) == ["a", "c"]
    assert check._counts(drawable) == ["Raster-Blöcke mit Kacheln, je Weg und Export:",
                                       "  Kopie: 1 mit Export (K1/K2), 1 ohne", "  direkt: 2 mit Export (K1/K2), 1 ohne"]


def test_a_refusal_names_its_code_and_never_its_free_text() -> None:
    assert check.refusal_code(b'{"detail": "the file cannot be cropped", "code": "rotated"}') == "rotated"
    assert check.refusal_code(b'{"detail": "busy"}') == "busy"
    assert check.refusal_code(b'{"detail": "Choose a smaller AOI or download the whole file"}') is None
    assert check.refusal_code(b'{"detail": "https://files.example.org/x.tif"}') is None
    assert check.refusal_code(b"not json") is None and check.refusal_code(b"[1]") is None


def test_the_line_of_a_refused_crop_names_the_code() -> None:
    line = check.Crop(1024, 422, 2.1, 0.0, 0.0, 0, 0, 0.01, "rotated").text
    assert line.startswith("1024² Pixel: Status 422 (rotated), 2.1 MB roh")
    assert "()" not in check.Crop(1024, 200, 2.1, 1.0, 1.0, 6, 1, 2.0).text


def _offer_of(document: dict, status: int = 200) -> str:
    async def offer(request, dataset_id):  # noqa: ANN001, ANN202
        return JSONResponse(document, status_code=status)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(check, "listed_raster_offer", offer)
        return asyncio.run(check._offer(None, "e"))  # noqa: SLF001


def test_the_line_of_the_offer_names_the_way_and_the_code_of_a_refused_crop() -> None:
    assert _offer_of({"whole": "copy", "crop": False, "reason": "rotated"}) == (
        "  Angebot: ganze Datei Kopie als ZIP, Zuschnitt nein (rotated)")
    assert _offer_of({"whole": "source", "crop": True, "reason": None}) == (
        "  Angebot: ganze Datei beim Herausgeber, Zuschnitt ja")
    assert _offer_of({"whole": None, "crop": False, "reason": "https://files.example.org/x"}) == (
        "  Angebot: ganze Datei keine, Zuschnitt nein")
    assert _offer_of({}, status=404) == "  Angebot: Status 404"
