"""The tables of statistics offices in the display queue (A21c; plan §8.1, §17, F30, F31, F33, F11).

Rows, titles and publishers are invented; addresses lie under ``example.org``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import MappingProxyType

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.catalog.table_scope import TableScope
from earthx.discovery.display_queue import ArtState, ListedRow, build_display_queue, queue_hosts
from earthx.discovery.steering import Steering

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
PROFILES = read_display_profiles()
SCOPE = TableScope.of([("DE", "district"), ("DE", "municipality")], {"src": "DE", "ch": "CH"}, ["Statistikamt Muster"])
CSV = {"format": "CSV", "href": "https://stat.example.org/t1.csv"}
JSON = {"format": "JSON", "href": "https://stat.example.org/t1.json"}
XLSX = {"format": "XLSX", "href": "https://stat.example.org/t1.xlsx"}
PX = {"format": "PX", "href": "https://stat.example.org/t1.px"}
OTHER_HOST = {"format": "CSV", "href": "https://mirror.example.org/t1.csv"}
WMS = {"format": "WMS", "href": "https://maps.example.org/wms?service=WMS"}
LEVEL = "Einwohner nach Gemeinden"


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({"lic-k1": _term("lic-k1", "K1"), "lic-k5": _term("lic-k5", "K5")})


def _row(dataset_id: str, *resources: dict, **values: object) -> ListedRow:
    fields = {"source_id": "src", "source_key": dataset_id, "category": "population", "publisher": "Any Office",
              "license_ref": "lic-k1", "account": "none", "approved_on": date(2026, 12, 1), "title": LEVEL,
              "arts": {}, **values}
    return ListedRow(dataset_id, resources=tuple(resources), **fields)


def _queue(rows, tables: TableScope | None = SCOPE, robots_known: frozenset[str] = frozenset(),
           steering: Steering | None = None):
    return build_display_queue(rows, profiles=PROFILES, terms=TERMS, rules=DisplayRules(paid_offer=False), blocked=(),
                               steering=steering or Steering(), probes=frozenset(PROFILES), now=NOW, tables=tables,
                               robots_known=robots_known)


def test_a_published_table_with_a_level_of_a_built_set_is_due() -> None:
    queue = _queue([_row("t", CSV)])
    assert [(c.row.dataset_id, c.profile.name, c.resource) for c in queue.due] == [("t", "table-file", CSV)]


def test_published_tables_without_level_or_set_stop_with_their_code() -> None:
    queue = _queue([_row("a", CSV, title="Haushalte insgesamt"), _row("b", CSV, title="Fläche der Länder"),
                    _row("c", CSV, source_id="ch", title="Einwohner nach Gemeinden")])
    assert {c.row.dataset_id: c.stop for c in queue.stopped} == {"a": "no_level", "b": "no_boundaries",
                                                                 "c": "no_boundaries"}
    assert queue.numbers()["stops"] == [["no_boundaries", "table-file", 2], ["no_level", "table-file", 1]]


def test_without_a_scope_the_queue_takes_no_table() -> None:
    assert {c.stop for c in _queue([_row("t", CSV)], tables=None).stopped} == {"no_boundaries"}


def test_a_hidden_entry_goes_only_with_the_table_of_a_statistics_office() -> None:
    office = _row("o", CSV, WMS, state="not_geodata", publisher="Statistikamt  MUSTER")
    other = _row("x", CSV, state="not_geodata", publisher="Bibliothek Muster")
    no_level = _row("n", CSV, state="not_geodata", publisher="Statistikamt Muster", title="Haushalte")
    map_only = _row("m", WMS, state="not_geodata", publisher="Statistikamt Muster")
    queue = _queue([office, other, no_level, map_only])
    # Only its table: the map image of a hidden entry is never probed.
    assert [(c.row.dataset_id, c.profile.name) for c in queue.due] == [("o", "table-file")]
    # Hidden entries that do not go are counted, never listed as stopped.
    assert not queue.stopped
    assert queue.numbers()["tables_outside"] == {"no_level": 1, "not_statistics": 1}


def test_the_table_and_the_map_of_a_published_entry_are_two_arts() -> None:
    queue = _queue([_row("t", WMS, CSV)])
    assert [c.profile.name for c in queue.due] + [c.profile.name for c in queue.later] in (
        ["map-wms", "table-file"], ["table-file", "map-wms"])


def test_a_table_block_keeps_the_table_out_but_not_the_map() -> None:
    row = _row("t", WMS, CSV, arts={"table": ArtState(has_block=True)})
    queue = _queue([row])
    assert [c.profile.name for c in queue.due] == ["map-wms"] and queue.with_block == 1


def test_csv_goes_first_then_xlsx_px_json_and_the_next_two_of_its_host_after_it() -> None:
    queue = _queue([_row("t", JSON, PX, CSV, OTHER_HOST, XLSX, {"format": "CSV", "href": CSV["href"]})])
    (candidate,) = queue.due
    assert candidate.resource == CSV  # of one format the first (F11)
    # The same address once; another host never, because the probe may ask only the host of its resource.
    assert candidate.more == (XLSX, PX)


def test_a_licence_of_unmodified_map_images_takes_no_table() -> None:
    assert {c.stop for c in _queue([_row("t", CSV, license_ref="lic-k5")]).stopped} == {"display_form"}


def test_the_hosts_to_plan_of_a_hidden_entry_are_those_of_its_tables() -> None:
    hidden = _row("o", CSV, WMS, state="not_geodata")
    assert queue_hosts([hidden], profiles=PROFILES) == {"stat.example.org"}
    assert queue_hosts([_row("p", CSV, WMS)], profiles=PROFILES) == {"stat.example.org", "maps.example.org"}


def test_no_table_of_a_host_whose_robots_txt_refused_us_while_it_stands() -> None:
    hidden = _row("h", CSV, state="not_geodata", publisher="Statistikamt Muster")
    rows = [_row("a", CSV), _row("b", XLSX), _row("m", OTHER_HOST), _row("w", WMS), hidden]
    queue = _queue(rows, robots_known=frozenset({"stat.example.org", "maps.example.org"}))
    # Never refused itself, still left out: the tables of the host would only be refused and stay due (F39).
    assert {c.row.dataset_id: c.stop for c in queue.stopped} == {"a": "robots_host", "b": "robots_host",
                                                                 "h": "robots_host"}
    assert sorted(c.row.dataset_id for c in queue.due) == ["m", "w"]  # another host; a map waits for its own refusal
    assert queue.numbers()["tables_robots"] == {"stat.example.org": 3}
    assert "t1.csv" not in str(queue.numbers())


def test_a_pinned_table_of_a_refused_host_is_asked_and_a_changed_robots_txt_frees_the_host() -> None:
    pinned = _queue([_row("a", CSV)], robots_known=frozenset({"stat.example.org"}), steering=Steering(pin=("a",)))
    assert [c.row.dataset_id for c in pinned.due] == ["a"]
    assert [c.row.dataset_id for c in _queue([_row("a", CSV)]).due] == ["a"]


def test_a_scope_of_chosen_tables_takes_exactly_those_by_their_address() -> None:
    chosen = TableScope.of([("DE", "district"), ("DE", "municipality")], {"src": "DE"}, ["Statistikamt Muster"],
                           chosen={"a": CSV["href"], "both": XLSX["href"], "gone": "https://stat.example.org/old.csv",
                                   "with": CSV["href"]})
    rows = [_row("a", CSV, XLSX), _row("m", OTHER_HOST), _row("both", CSV, XLSX), _row("gone", CSV), _row("w", WMS),
            _row("with", CSV, arts={"table": ArtState(has_block=True)})]
    queue = _queue(rows, tables=chosen)
    due = {c.row.dataset_id: (c.resource, c.more) for c in queue.due}
    # Of an entry its chosen table alone, no other of its host after it; a map is no table and goes as ever.
    assert due == {"a": (CSV, ()), "both": (XLSX, ()), "w": (WMS, ())}
    assert not queue.stopped  # an entry not chosen is no stop that a block would remember
    assert queue.numbers()["tables_outside"] == {"chosen_gone": 1, "chosen_with_block": 1, "not_chosen": 1}
