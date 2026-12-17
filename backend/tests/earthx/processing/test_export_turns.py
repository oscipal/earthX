"""Every block an export reads takes one turn of its host (M6-26 §2.1, §5 "Läufe"); the scenes of `test_export.py`."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from earthx.readers.limits import pace_reads
from tests.earthx.processing.test_export import AOI, _crop_zip, _export, scenes, served  # noqa: F401 - fixtures
from tests.earthx.processing.test_run_turns import alternating, paced


@pytest.mark.usefixtures("served")
@pytest.mark.parametrize("groups", [[["ITEM_A"]], [["ITEM_A", "ITEM_B"]]])
def test_every_block_of_an_export_takes_one_turn(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, groups: list[list[str]]
) -> None:
    crop = zipfile.ZipFile(io.BytesIO(_crop_zip(groups, AOI)))
    turns = paced(monkeypatch)
    try:
        result = _export(groups, tmp_path, crop)
    finally:
        pace_reads(None)
    kinds = alternating(turns)
    assert kinds.count("pace") >= len(groups[0]) + result.blocks
