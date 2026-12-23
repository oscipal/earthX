"""The one warning every tile of a GCP file gives with rasterio 1.5 stays out of the log of the tiler and of api, and
nothing else does (M5-47 H21 = 1, Otto 21.12.2026)."""

from __future__ import annotations

import json
import logging

import pytest

from earthx import logging as earthx_logging
from earthx.api import tiler
from earthx.readers.cog import SPLINE_WARNING_FILTER, SPLINE_WARNINGS

OTHERS = (
    "CPLE_NotSupported in warp options does not support option NOT_AN_OPTION",
    "CPLE_NotSupported in transformer options does not support option SRC_METHOD",
    "CPLE_AppDefined in warp options does not support option SRC_METHOD",
    "CPLE_NotSupported in warp options does not support option SRC_METHOD.",
    " CPLE_NotSupported in warp options does not support option SRC_METHOD",
    "CPLE_NotSupported in warp options does not support option SRC_METHOD and more",
    "CPLE_OpenFailed in a file could not be opened",
)


def _lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [json.loads(line)["message"] for line in capsys.readouterr().out.splitlines() if line.startswith("{")]


@pytest.mark.changes_logging
@pytest.mark.parametrize("name", ["rasterio._env", "rasterio._err", "rasterio"])
def test_only_the_spline_s_lines_are_dropped(
    name: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(earthx_logging, "_RECORD_FILTERS", [])
    earthx_logging.configure_logging()
    earthx_logging.drop_records(SPLINE_WARNING_FILTER)
    logger = logging.getLogger(name)
    for message in (*SPLINE_WARNINGS, *OTHERS):
        logger.warning("%s", message)
    assert _lines(capsys) == list(OTHERS)


@pytest.mark.changes_logging
def test_the_filter_stays_through_a_later_configuration(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(earthx_logging, "_RECORD_FILTERS", [])
    earthx_logging.configure_logging()
    earthx_logging.drop_records(SPLINE_WARNING_FILTER)
    earthx_logging.configure_logging()
    logging.getLogger("rasterio._env").warning(SPLINE_WARNINGS[0])
    logging.getLogger("earthx.api").warning(SPLINE_WARNINGS[0])
    assert _lines(capsys) == [SPLINE_WARNINGS[0]], "the same text from anything but rasterio is kept"


@pytest.mark.changes_logging
def test_the_tiler_and_api_put_the_filter_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.api import main
    from tests.catalog.entries import REGISTRY

    monkeypatch.setattr(earthx_logging, "_RECORD_FILTERS", [])
    tiler.build_app(REGISTRY)
    assert earthx_logging._RECORD_FILTERS == [SPLINE_WARNING_FILTER]
    monkeypatch.setattr(earthx_logging, "_RECORD_FILTERS", [])
    main.build_app(REGISTRY)
    assert earthx_logging._RECORD_FILTERS == [SPLINE_WARNING_FILTER]
    assert all(SPLINE_WARNING_FILTER in handler.filters for handler in logging.getLogger().handlers)


def test_a_line_that_cannot_be_formatted_is_kept() -> None:
    record = logging.LogRecord("rasterio._env", logging.WARNING, __file__, 1, "%s %s", ("one",), None)
    assert SPLINE_WARNING_FILTER.filter(record)
