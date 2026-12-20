"""Stage 1 of the check ``a21-probe`` (A21c, plan §17.2, F32, F34): counts by title, the sample by strata and hosts, the
``HEAD`` per host. Entries, titles and publishers are invented; addresses lie under ``example.org``; no source is asked.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import yaml

from earthx.catalog.display_profiles import DISPLAY_PROFILES_DIR
from earthx.catalog.table_scope import TableScope
from earthx.discovery import table_trial_probe as probe
from earthx.discovery.display_probe import Draft, Note
from earthx.gateway import GatewayResponse

SCOPE = TableScope.of([("DE", "district"), ("DE", "municipality"), ("DE", "state")], {"de": "DE", "ch": "CH"},
                      ["Statistikamt Muster"])


def _candidate(n: int, *, host: str = "stat.example.org", title: str = "Einwohner nach Gemeinden", state: str = "published",
               publisher: str = "Any Office", source: str = "de", fmt: str = "CSV", path: str = "t") -> probe.Candidate:
    resource = {"format": fmt, "href": f"https://{host}/{path}{n}.{fmt.lower()}"}
    return probe.Candidate(f"e{n}", source, state, publisher, title, (resource,))


def test_the_formats_are_those_of_the_profile() -> None:
    profile = yaml.safe_load((DISPLAY_PROFILES_DIR / "table-file.yaml").read_text(encoding="utf-8"))
    assert tuple(profile["recognizes"]["formats"]) == probe.FORMATS
    assert profile["probe"]["max_bytes"] == probe.MAX_TABLE_BYTES
    others = {extension for path in DISPLAY_PROFILES_DIR.glob("*.yaml") if path.name != "table-file.yaml"
              for extension in yaml.safe_load(path.read_text(encoding="utf-8"))["recognizes"].get("extensions", [])}
    assert set(probe.OTHER_EXTENSIONS) == others


@pytest.mark.parametrize(
    ("resource", "table"),
    [({"format": "CSV", "href": "https://s.example.org/t.csv"}, True),
     ({"format": "JSON", "href": "https://s.example.org/a.GeoJSON?x=1"}, False),
     ({"format": "CSV", "href": "https://s.example.org/points.zip"}, False),
     ({"format": "PDF", "href": "https://s.example.org/t.pdf"}, False),
     ({"media_type": "text/csv", "href": "https://s.example.org/t"}, True),
     ({"href": "https://s.example.org/t.xlsx"}, True),
     ({"href": "https://s.example.org/t.zip"}, False)],
)
def test_a_table_is_what_the_profile_recognises(resource: dict, table: bool) -> None:
    assert probe._is_table(resource) is table


@pytest.mark.parametrize(
    ("title", "stand"),
    [
        ("Einwohner, Gebietsstand 31.12.2022", "2022"),
        ("Einwohner (GS 2021)", "2021"),
        ("Einwohner nach Gemeinden, jeweiliger Gebietsstand", "annual"),
        ("Einwohner, Gebietsstand 31.12.", "annual"),
        ("Einwohner, Gebietsstand", "undated"),
        ("Einwohner nach Gemeinden", "-"),
        (None, "-"),
    ],
)
def test_the_stand_of_a_title_is_read_as_a21_bestand_did(title: str | None, stand: str) -> None:
    assert probe.stand_of(title) == stand


def test_the_titles_are_counted_without_naming_one() -> None:
    items = [
        _candidate(1, title="Einwohner nach Gemeinden, jeweiliger Gebietsstand"),
        _candidate(2, title="Schüler an Grundschulen (GS) nach Kreisen", state="not_geodata",
                   publisher="Statistikamt Muster"),
        _candidate(3, title="Einwohner nach Kreisen (GS 2020)", state="not_geodata", publisher="Statistisches Amt Anders"),
        _candidate(4, title="Haushalte", source="ch"),
    ]
    counts = probe.count_titles(items, SCOPE, ["Statistikamt Muster"])
    assert counts["gs"] == {"school": 1, "stand": 1}
    assert counts["offices"] == {"Statistikamt Muster": 1}
    assert counts["other_offices"] == [["Statistisches Amt Anders", 1]]
    assert ["municipality", "annual", "none", 1] in counts["stands"]
    assert counts["taken"] == [["not_geodata", "DE", 1], ["published", "DE", 1]]
    assert "Einwohner" not in json.dumps(counts) and "e1" not in json.dumps(counts)


def test_the_sample_keeps_its_strata_and_limits_and_repeats_itself() -> None:
    items = (
        [_candidate(i, host=f"genesis{i % 6}.example.org", path="genesis/t") for i in range(60)]
        + [_candidate(100 + i, title="Einwohner nach Gemeinden, jeweiliger Gebietsstand", host="a.example.org")
           for i in range(30)]
        + [_candidate(200 + i, title="Haushalte", host=f"h{i}.example.org") for i in range(30)]
        + [_candidate(300 + i, fmt="XLSX", publisher="Statistikamt Muster", state="not_geodata", host="o.example.org")
           for i in range(10)]
        + [_candidate(400 + i, fmt="PX", publisher="Bundesamt für Statistik BFS", source="ch", host="bfs.example.org")
           for i in range(10)]
        + [_candidate(500 + i, host="g.example.org") for i in range(40)]
        + [_candidate(600 + i, state="not_geodata", publisher="Bibliothek", host="lib.example.org") for i in range(10)]
    )
    picked = probe.pick_sample(items, SCOPE, "a21")
    assert len(picked) == probe.MAX_TABLES and [p.number for p in picked] == list(range(1, 61))
    strata = Counter(p.stratum for p in picked)
    assert strata["genesis"] == 20 and strata["annual"] == 8  # the host a.example.org is full at 8
    assert strata["published_no_level"] == 10 and strata["office_xlsx_json"] == 6 and strata["bfs_px"] == 6
    assert max(Counter(p.host for p in picked).values()) <= probe.PER_HOST
    assert max(Counter(p.host for p in picked if p.stratum == "genesis").values()) <= probe.GENESIS_PER_HOST
    assert not any(p.host == "lib.example.org" for p in picked)
    assert {p.country for p in picked if p.stratum == "bfs_px"} == {"CH"}
    assert all(p.href.endswith(".px") for p in picked if p.stratum == "bfs_px")
    assert probe.pick_sample(items, SCOPE, "a21") == picked
    assert probe.pick_sample(items, SCOPE, "other") != picked


def _open(answers: dict[str, GatewayResponse | Exception], seen: list, delays: dict[str, float] | None = None) -> object:
    delays = delays or {}

    @asynccontextmanager
    async def open_gateway(policy):  # noqa: ANN001, ANN202
        seen.append(policy)

        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                answer = answers[url.rsplit("/", 1)[-1]]
                if isinstance(answer, Exception):
                    raise answer
                return answer

            async def get(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("stage 1 reads no table")

            def crawl_delay(self, host: str) -> float | None:
                return delays.get(host)

        yield _Gateway()

    return open_gateway


def test_the_head_of_each_table_is_judged_and_its_marks_counted_per_host() -> None:
    picked = [probe.Picked(1, "genesis", "stat.example.org", "https://stat.example.org/a.csv", "DE"),
              probe.Picked(2, "general", "stat.example.org", "https://stat.example.org/b.csv", "DE"),
              probe.Picked(3, "general", "page.example.org", "https://page.example.org/c.csv", "DE")]
    answers = {"a.csv": GatewayResponse(200, {"etag": '"1"', "content-length": "100", "content-type": "text/csv"}, b""),
               "b.csv": GatewayResponse(200, {"content-type": "text/csv"}, b""),
               "c.csv": GatewayResponse(200, {"content-type": "text/html"}, b"")}
    seen: list = []
    probed = asyncio.run(probe.probe_sample(picked, _open(answers, seen), {}, deadline=float("inf")))
    assert seen[0].max_connections_per_host == 1 and seen[0].min_interval_s >= 1.0 and seen[0].obey_robots
    assert [type(p.found) for p in probed] == [Draft, Draft, Note]
    heads = probe.head_counts(probed)
    assert heads["stat.example.org"]["marks"] == {"content-length": 1, "etag": 1, "none": 1}
    assert heads["page.example.org"]["status"] == {"200": 1}
    drafts = probe.drafts_of(probed, {})
    assert [(d["number"], d["spacing"], d["size"]) for d in drafts] == [(1, 1.0, 100), (2, 1.0, None)]
    summaries = json.dumps([p.summary() for p in probed])
    assert "a.csv" not in summaries and probed[2].summary()["detail"] == ["html"]


def test_a_crawl_delay_of_robots_txt_becomes_the_spacing_of_stage_two() -> None:
    # Each child of stage 2 opens a new gateway that has not read robots.txt before its download.
    picked = [probe.Picked(1, "general", "slow.example.org", "https://slow.example.org/a.csv", "DE"),
              probe.Picked(2, "general", "stat.example.org", "https://stat.example.org/b.csv", "DE")]
    answers = {name: GatewayResponse(200, {"content-type": "text/csv"}, b"") for name in ("a.csv", "b.csv")}
    probed = asyncio.run(probe.probe_sample(picked, _open(answers, [], {"slow.example.org": 7.5}), {},
                                            deadline=float("inf")))
    assert [d["spacing"] for d in probe.drafts_of(probed, {})] == [7.5, 1.0]


def test_nothing_is_asked_after_the_deadline() -> None:
    picked = [probe.Picked(1, "general", "stat.example.org", "https://stat.example.org/a.csv", "DE")]
    assert asyncio.run(probe.probe_sample(picked, _open({}, []), {}, deadline=0.0, clock=lambda: 1.0)) == []


def test_the_drafts_file_is_readable_by_its_owner_only(tmp_path: Path) -> None:
    path = tmp_path / "drafts.json"
    probe._write_private(path, "[]")
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("argv", [["--max-tables", "61"], ["--max-tables", "0"], ["--minutes", "21"], ["--minutes", "0"]])
def test_limits_beyond_the_check_are_refused(argv: list[str], tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        probe.main(["--drafts", str(tmp_path / "d.json"), *argv])
