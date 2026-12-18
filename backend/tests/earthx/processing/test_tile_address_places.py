"""The scenes of a mosaic tile after the first take all their places at once (Takt je Adresse §12, M6-26 F6).

Two tiles whose second scene holds the same two hosts on one address, in opposite order, read at the same time. Opened
file by file, each took its first host's place and the address, then waited for the other host, which the other tile
held while it waited for the address: a ring. Under :func:`~earthx.readers.limits.read_slots` both take the hosts in
the order of their names and then the address. Nothing is opened or read: the files only hold their places as a
``CogReader`` does when it opens one.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any

import pytest

from earthx.gateway import Policy, ReadSlots
from earthx.processing import tile
from earthx.readers import cog, limits

A = "www.geoportal-a.example.org"
B = "www.geoportal-b.example.org"
SHARED = "93.184.216.34"
POLICY = Policy(allowed_hosts=frozenset({"example.org"}), max_connections_per_host=1, group_by_address=True)


def _path(host: str) -> cog.AssetPath:
    return cog.asset_path(f"https://{host}/a.tif", POLICY, dataset_id="d", item_id="i", asset="a",
                          resolve=lambda name, port: (SHARED,))


@pytest.fixture
def counter() -> Iterator[ReadSlots]:
    slots = ReadSlots(POLICY)
    limits.limit_reads(slots)
    yield slots
    limits.limit_reads(None)


@pytest.fixture
def opening(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, str | None]]:
    """``Source.open`` holds the places of its file as the reader does, and nothing is read."""
    opened: list[tuple[str | None, str | None]] = []

    def open_(entry: Any, target: cog.AssetPath, stack: ExitStack) -> SimpleNamespace:
        stack.enter_context(limits.read_slot(cog.source_host(target), cog.source_address(target)))
        opened.append((cog.source_host(target), cog.source_address(target)))
        time.sleep(0.001)  # room for the other tile between two files
        return SimpleNamespace(entry=entry)

    monkeypatch.setattr(tile.Source, "open", staticmethod(open_))
    monkeypatch.setattr(tile, "check_alike", lambda *args: None)
    monkeypatch.setattr(tile, "_read_own", lambda *args: None)
    monkeypatch.setattr(tile, "merge_images", lambda images: "image")
    monkeypatch.setattr(tile, "halo_of", lambda steps: 0)
    return opened


def _reader(second: list[str]) -> tile.MosaicOperatorTileReader:
    reader = object.__new__(tile.MosaicOperatorTileReader)
    entry = SimpleNamespace(asset=SimpleNamespace(asset="a"))
    reader._input = SimpleNamespace(scenes=[[(entry, _path(A))], [(entry, _path(host)) for host in second]], steps=())
    reader._first = [SimpleNamespace(entry=entry)] * len(second)
    reader.gdal_config = {}
    return reader


def test_two_tiles_that_open_two_hosts_of_one_address_in_opposite_order_never_wait_for_each_other(
    counter: ReadSlots, opening: list
) -> None:
    rounds = 100
    done: list[int] = []

    def run(reader: tile.MosaicOperatorTileReader) -> None:
        for _ in range(rounds):
            assert reader._scene(1, 0, 0, 1, {}) == "image"
        done.append(1)

    threads = [threading.Thread(target=run, args=(_reader(order),), daemon=True) for order in ([A, B], [B, A])]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert done == [1, 1], "two tiles wait for each other"
    assert len(opening) == 2 * 2 * rounds


def test_inside_the_scene_a_file_takes_no_place_of_its_own(counter: ReadSlots, opening: list) -> None:
    """The scene holds its hosts and the address; the files find them held (``read_slot`` counts nothing twice)."""
    reader = _reader([B, A])
    seen: list[bool] = []
    original = limits.read_slot

    def spying(host: str | None, address: str | None = None) -> Any:
        seen.append(limits._counted(host))
        return original(host, address)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(limits, "read_slot", spying)
        assert reader._scene(1, 0, 0, 1, {}) == "image"
    assert seen == [False, False]
