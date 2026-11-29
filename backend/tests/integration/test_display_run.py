"""T-C: a run of the check step, the approval by rules and what may be served (adr/0039 §8.4, §8.6; A2 plan §6).

The probe and the way of asking for tiles are made up here and hooked in like A3 will hook in its own; the gateway is a
fake that paints a map where the entry lies and nothing elsewhere. Rows under ``example.org`` on the rolled-back
connection of the tests; licence classes from a made-up catalogue.
"""

from __future__ import annotations

import json
import math
import warnings
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType

import numpy as np
import psycopg
import pytest
import yaml
from rasterio.io import MemoryFile

from earthx.catalog import display_tiles
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_approvals import read_display_approvals
from earthx.catalog.display_checks import (
    apply_display_approvals,
    apply_display_changes,
    display_hosts,
    servable_blocks,
)
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import BlockAddress, Tile
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.listed import BlockReason, BlockRule, BlockScope
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery import display_probe
from earthx.discovery.display_probe import Draft, Note
from earthx.discovery.display_run import run_display
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse, UpstreamError
from tests.integration.listed_rows import insert_row

RULES = DisplayRules(paid_offer=False)
DAY = date(2026, 11, 30)
BOX = (11.2, 48.2, 11.6, 48.4)
PROFILES = read_display_profiles()


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K4")})


def _png(cover: bool, seed: int = 0) -> bytes:
    bands = np.zeros((4, 256, 256), dtype=np.uint8)
    if cover:
        bands[:, :, 80:] = np.array([240, 230, 200, 255], dtype=np.uint8)[:, None, None]
        bands[0, 100 + seed % 50:140 + seed % 50] = 30
        bands[2, 100 + seed % 50:140 + seed % 50] = 160
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with MemoryFile() as memory:
            with memory.open(driver="PNG", width=256, height=256, count=4, dtype="uint8") as image:
                image.write(bands)
            return memory.read()


def _lon_lat(tile: Tile) -> tuple[float, float, float, float]:
    n = 2**tile.z

    def lat(y: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))

    return tile.x / n * 360 - 180, lat(tile.y + 1), (tile.x + 1) / n * 360 - 180, lat(tile.y)


class _Request:
    def tile(self, block: BlockAddress, tile: Tile, size: int) -> str:
        return f"{block.endpoint}/tile/{tile.z}/{tile.x}/{tile.y}"

    def legend(self, block: BlockAddress) -> str | None:
        return None


@dataclass
class _World:
    """What the fake source answers: a map over ``BOX`` (or nothing, or an error), and the hosts asked."""

    paint: str = "map"
    asked: list[str] = field(default_factory=list)

    def answer(self, url: str) -> GatewayResponse:
        self.asked.append(url.split("/")[2])
        if self.paint == "error":
            raise UpstreamError(500)
        z, x, y = (int(part) for part in url.rsplit("/", 3)[1:])
        west, south, east, north = _lon_lat(Tile(z, x, y))
        inside = west < BOX[2] + 1 and east > BOX[0] - 1 and south < BOX[3] + 1 and north > BOX[1] - 1
        body = _png(self.paint == "map" and inside, x + y)
        return GatewayResponse(200, {"content-type": "image/png"}, body)


def _open(world: _World) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def get(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return world.answer(url)

        yield _Gateway()

    return open_gateway


async def _probe(resource, profile, fetch) -> Draft | Note:
    href = resource["href"]
    if "broken" in href:
        return Note("no_3857")
    endpoint = href.split("?")[0]
    return Draft(BlockAddress(DisplayKind.MAP_WMS, endpoint, "v1", layer="a", format="image/png", bounds=BOX,
                              min_zoom=0, max_zoom=18), "© Example Office")


@pytest.fixture
def hooked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(display_probe.PROBES, "map-wms", _probe)
    monkeypatch.setitem(display_tiles.TILE_REQUESTS, DisplayKind.MAP_WMS, _Request())


def _entry(conn: psycopg.Connection, dataset_id: str, *, host: str = "maps.example.org", licence: str = "lic-k1",
           **values: object) -> None:
    insert_row(conn, dataset_id, **values)
    resources = [{"format": "WMS", "href": f"https://{host}/{dataset_id}/wms?service=WMS"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s,"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (licence, json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, world: _World, *, day: date = DAY, rules: DisplayRules = RULES,
         dry_run: bool = False, blocked: tuple = ()):
    return run_display(conn, rules=rules, profiles=PROFILES, terms=TERMS, blocked=blocked, steering=Steering(),
                       hosts={}, approvals=tmp_path, day=day, dry_run=dry_run, open_gateway=_open(world))


def _states(conn: psycopg.Connection) -> dict[str, tuple[str, str | None]]:
    rows = conn.execute("SELECT dataset_id, state, hidden_reason FROM public.earthx_listed_display").fetchall()
    return {row[0]: (row[1], row[2]) for row in rows}


def _load(conn: psycopg.Connection, tmp_path: Path, blocked_hosts=()):
    return apply_display_approvals(conn, read_display_approvals(tmp_path), blocked_hosts)


def _age_checks(conn: psycopg.Connection, days: int) -> None:
    conn.execute("UPDATE public.earthx_display_check SET checked_at = checked_at - make_interval(days => %s)", (days,))


def test_the_first_stack_is_a_trial_and_the_next_one_goes_by_the_rules(
    conn: psycopg.Connection, tmp_path: Path, hooked: None
) -> None:
    for name in ("entry-a", "entry-b"):
        _entry(conn, name)
    _entry(conn, "entry-broken")
    world = _World()
    first = _run(conn, tmp_path, world)
    assert first.trial and first.decision == "pending" and sum(first.blocks_made.values()) == 2
    assert first.notes == {("map-wms", "no_3857"): 1}
    trial = yaml.safe_load((tmp_path / f"{DAY}-1.yaml").read_text(encoding="utf-8"))
    assert trial["decision"] == "pending" and trial["entries"] == 2 and "Probelauf" in trial["reasons"][-1]
    assert {item["why"] for item in trial["sample"]} <= {"new_host", "new_profile", "narrow", "random"}
    assert all(item["check"] == {"outcome": "passed", "reason": "ok"} for item in trial["sample"])
    assert set(world.asked) == {"maps.example.org"}
    assert _load(conn, tmp_path).published == {}
    assert set(_states(conn).values()) == {("display_review", None)}

    second = _run(conn, tmp_path, world, day=DAY + timedelta(days=1))
    assert not second.trial and second.decision == "approved" and second.file == f"{DAY + timedelta(days=1)}-1.yaml"
    applied = _load(conn, tmp_path)
    assert applied.published == {f"{DAY + timedelta(days=1)}-1": 2}
    assert set(_states(conn).values()) == {("display_visible", None)}
    assert _load(conn, tmp_path).published == {}  # a second catalog-load writes nothing
    assert set(servable_blocks(conn, TERMS, RULES, ())) == {"entry-a", "entry-b"}
    assert display_hosts(conn, TERMS, RULES, ()) == {"maps.example.org"}
    # Nothing new is due: the blocks are visible and recently checked.
    assert _run(conn, tmp_path, world, day=DAY + timedelta(days=2)).file is None


def _visible(conn: psycopg.Connection, tmp_path: Path, names, **entry: object) -> _World:
    for name in names:
        _entry(conn, name, **entry)
    world = _World()
    _run(conn, tmp_path, world)
    _run(conn, tmp_path, world, day=DAY + timedelta(days=1))
    _load(conn, tmp_path)
    assert {s for s, _ in _states(conn).values()} == {"display_visible"}
    return world


def test_a_dry_run_keeps_nothing(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    _entry(conn, "entry-a")
    run = _run(conn, tmp_path, _World(), dry_run=True)
    assert run.file is not None and not list(tmp_path.iterdir())
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check").fetchone()[0] == 0


def test_the_recheck_hides_and_brings_back(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    world = _visible(conn, tmp_path, ["entry-a"])
    _age_checks(conn, 31)
    world.paint = "nothing"
    run = _run(conn, tmp_path, world, day=DAY + timedelta(days=32))
    assert (run.hidden, run.restored) == (1, 0) and _states(conn)["entry-a"] == ("display_hidden", "check_failed")
    assert servable_blocks(conn, TERMS, RULES, ()) == {}
    _age_checks(conn, 31)
    world.paint = "map"
    run = _run(conn, tmp_path, world, day=DAY + timedelta(days=64))
    assert (run.hidden, run.restored) == (0, 1) and _states(conn)["entry-a"] == ("display_visible", None)


def test_a_host_that_fails_for_many_is_guarded_and_hides_nothing(
    conn: psycopg.Connection, tmp_path: Path, hooked: None
) -> None:
    rules = replace(RULES, guard_min_checked=2)
    world = _visible(conn, tmp_path, ["entry-a", "entry-b"])
    _age_checks(conn, 31)
    world.paint = "error"
    run = _run(conn, tmp_path, world, day=DAY + timedelta(days=32), rules=rules)
    assert {(g.kind, g.key) for g in run.groups if g.guarded} == {("host", "maps.example.org"), ("profile", "map-wms")}
    assert run.hidden == 0 and {s for s, _ in _states(conn).values()} == {"display_visible"}


def test_a_failing_sample_keeps_the_stack_pending(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    (tmp_path / "2026-11-01-1.yaml").write_text(_file_text("a" * 64), encoding="utf-8")
    for name in ("entry-a", "entry-b"):
        _entry(conn, name)
    rules = replace(RULES, sample_max_failed=0)
    world = _World()
    original = world.answer

    def deeper_fails(url: str) -> GatewayResponse:
        z = int(url.rsplit("/", 3)[1])
        return GatewayResponse(200, {"content-type": "image/png"}, _png(False)) if z > 11 else original(url)

    world.answer = deeper_fails  # type: ignore[method-assign]
    run = _run(conn, tmp_path, world, rules=rules)
    assert run.decision == "pending" and "Stichprobe" in run.reasons[0]


def _file_text(fingerprint: str, **changes: object) -> str:
    document = {"created_on": date(2026, 11, 1), "run": 1, "entries": 1, "sources": {"src-1": 1},
                "fingerprint": fingerprint, "decision": "pending", "decided_on": None, "decided_by": None,
                "revoked_on": None, "reasons": ["Probelauf"], "sample": [], **changes}
    return yaml.safe_dump(document, sort_keys=False)


def test_otto_revokes_a_stack_and_its_blocks_wait_again(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    world = _visible(conn, tmp_path, ["entry-a"])
    path = tmp_path / f"{DAY + timedelta(days=1)}-1.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["revoked_on"] = DAY + timedelta(days=3)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    assert _load(conn, tmp_path).revoked == {path.stem: 1}
    assert _states(conn)["entry-a"] == ("display_review", None)
    assert _run(conn, tmp_path, world, day=DAY + timedelta(days=4)).file is None  # never back on its own


def test_a_stack_changed_since_its_file_is_not_applied(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    for name in ("entry-a", "entry-b"):
        _entry(conn, name)
    world = _World()
    _run(conn, tmp_path, world)
    _run(conn, tmp_path, world, day=DAY + timedelta(days=1))
    conn.execute("UPDATE public.earthx_display_check SET batch = NULL WHERE dataset_id = 'entry-b'")
    assert _load(conn, tmp_path).stale == (f"{DAY + timedelta(days=1)}-1",)
    assert {s for s, _ in _states(conn).values()} == {"display_review"}


def test_a_change_of_publisher_or_licence_hides_until_the_next_approval(
    conn: psycopg.Connection, tmp_path: Path, hooked: None
) -> None:
    world = _visible(conn, tmp_path, ["entry-a", "entry-b"])
    conn.execute("UPDATE public.earthx_listed_entry SET publisher = 'Another Office' WHERE dataset_id = 'entry-a'")
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = 'lic-k4' WHERE dataset_id = 'entry-b'")
    assert apply_display_changes(conn) == 2 and apply_display_changes(conn) == 0
    assert set(_states(conn).values()) == {("display_hidden", "changed")}
    _run(conn, tmp_path, world, day=DAY + timedelta(days=2))
    _load(conn, tmp_path)
    assert set(_states(conn).values()) == {("display_visible", None)}


@pytest.mark.parametrize(
    "spoil",
    [
        "UPDATE public.earthx_listed_entry SET state = 'link_hidden' WHERE dataset_id = 'entry-a'",
        "UPDATE public.earthx_listed_entry SET state = 'in_review' WHERE dataset_id = 'entry-a'",
        "UPDATE public.earthx_listed_entry SET license_ref = NULL WHERE dataset_id = 'entry-a'",
        "UPDATE public.earthx_listed_entry SET license_ref = 'lic-gone' WHERE dataset_id = 'entry-a'",
    ],
)
def test_only_a_published_entry_with_a_licence_is_served(
    conn: psycopg.Connection, tmp_path: Path, hooked: None, spoil: str
) -> None:
    _visible(conn, tmp_path, ["entry-a", "entry-b"])
    conn.execute(spoil)
    assert set(servable_blocks(conn, TERMS, RULES, ())) == {"entry-b"}
    assert set(servable_blocks(conn, TERMS, RULES, (), dataset_id="entry-a")) == set()


def test_k4_is_served_only_without_a_paid_offer_even_before_the_next_catalog_load(
    conn: psycopg.Connection, tmp_path: Path, hooked: None
) -> None:
    _visible(conn, tmp_path, ["entry-a"], licence="lic-k4")
    assert set(servable_blocks(conn, TERMS, RULES, ())) == {"entry-a"}
    paid = DisplayRules(paid_offer=True)
    assert servable_blocks(conn, TERMS, paid, ()) == {} and display_hosts(conn, TERMS, paid, ()) == frozenset()


def test_a_blocked_host_is_neither_approved_nor_served(conn: psycopg.Connection, tmp_path: Path, hooked: None) -> None:
    _visible(conn, tmp_path, ["entry-a"])
    assert servable_blocks(conn, TERMS, RULES, ("maps.example.org",)) == {}
    assert display_hosts(conn, TERMS, RULES, ("maps.example.org",)) == frozenset()
    _entry(conn, "entry-c", host="other.example.org")
    line = BlockRule(BlockScope.HOST, BlockReason.OTHER, date(2026, 11, 1), host="other.example.org")
    run = _run(conn, tmp_path, _World(), day=DAY + timedelta(days=5), blocked=(line,))
    assert run.queue["stops"] == [["blocked_host", "map-wms", 1]] and run.file is None
