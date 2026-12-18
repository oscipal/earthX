"""Synthetic tables and boundary keys for the table tests of the statistics map (A21b).

The fixtures live in ``tests/fixtures/display/table/`` (see its README); the keys start with ``99``, a state that does not
exist. Nothing here comes from a real source (adr/0002).
"""

from __future__ import annotations

from pathlib import Path

from earthx.processing.table_keys import BoundaryKeys

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "table"
NAMES = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda", "My"]


def fixture(name: str) -> bytes:
    """The file with CRLF line ends, whatever the checkout did to them (the files are stored with LF)."""
    return (FIXTURES / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def text(name: str, encoding: str = "utf-8-sig") -> str:
    return fixture(name).decode(encoding)


def districts(stand: str = "2023-12-31", *, drop: int = 0) -> BoundaryKeys:
    """Twelve districts ``99001`` to ``99012`` as a boundary set (ARS with 12 digits); ``drop`` leaves out the last ones."""
    keys = {f"99{i:03d}" + "0" * 7: f"{name}kreis" for i, name in enumerate(NAMES, start=1)}
    for key in list(keys)[len(keys) - drop :]:
        del keys[key]
    return BoundaryKeys("de-district", "DE", "district", stand, keys)


def states(stand: str = "2023-12-31") -> BoundaryKeys:
    return BoundaryKeys("de-state", "DE", "state", stand, {"99" + "0" * 10: "Testland"})


def municipalities(stand: str = "2024-12-31") -> BoundaryKeys:
    """Twelve municipalities of the district ``99001``: ARS ``99001`` + four digits of the association + three digits."""
    keys = {f"99001{'0000'}{i:03d}": f"{name}stadt" for i, name in enumerate(NAMES, start=1)}
    return BoundaryKeys("de-municipality", "DE", "municipality", stand, keys)


def swiss(stand: str = "2025-01-01") -> BoundaryKeys:
    keys = {f"CH-99{i:02d}": f"{name}wil" for i, name in enumerate(NAMES, start=1)}
    return BoundaryKeys("ch-municipality", "CH", "municipality", stand, keys)
