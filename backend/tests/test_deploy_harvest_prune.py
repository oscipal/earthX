"""deploy/harvest-prune.sh: the deadline of the harvest outputs (M6-22, docs/plans/m6/m6-22-frist-harvest-ausgaben.md).

Real folders in tmp_path, the script as it runs on the server (bash, flock, find, du). Nothing here reaches outside
tmp_path; the outputs are named like the runs of deploy/harvest-cycle.sh, dated from today (UTC).
"""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "harvest-prune.sh"
SERVICE = REPO / "deploy" / "systemd" / "earthx-harvest-prune.service"
TIMER = REPO / "deploy" / "systemd" / "earthx-harvest-prune.timer"
SETUP = REPO / "deploy" / "setup.sh"
CYCLE = REPO / "deploy" / "harvest-cycle.sh"


def name_of(days_ago: int, suffix: str = "") -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%d_1015") + suffix


class Outputs:
    def __init__(self, root: Path, lock: Path) -> None:
        self.root, self.lock = root, lock

    def run_dir(self, name: str, *, done: bool = False, size: int = 100) -> Path:
        folder = self.root / name
        folder.mkdir()
        (folder / "protokoll.txt").write_bytes(b"x" * size)
        if done:
            (folder / "fertig").touch()
        return folder

    def names(self) -> set[str]:
        return {p.name for p in self.root.iterdir()}

    def prune(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        full = {"PATH": os.environ["PATH"], "EARTHX_HARVEST_OUT": str(self.root), "EARTHX_LOCK": str(self.lock),
                "EARTHX_HARVEST_PRUNE_LOCK_WAIT": "1", **env}
        return subprocess.run(["bash", str(SCRIPT), *args], env=full, capture_output=True, text=True, timeout=60,
                              check=False)


@pytest.fixture
def out(tmp_path: Path) -> Iterator[Outputs]:
    root = tmp_path / "ausgaben"
    root.mkdir()
    lock = tmp_path / "earthx.lock"
    lock.touch()
    yield Outputs(root, lock)


def test_an_old_run_goes_and_a_new_one_stays(out: Outputs) -> None:
    out.run_dir(name_of(120))
    out.run_dir(name_of(5))
    result = out.prune()
    assert result.returncode == 0, result.stderr
    assert out.names() == {name_of(5), "lauf.lock"}
    assert "1 Laeufe geloescht" in result.stdout and "1 bleiben" in result.stdout


def test_the_deadline_counts_in_days_from_the_name(out: Outputs) -> None:
    out.run_dir(name_of(91))
    out.run_dir(name_of(90))
    out.run_dir(name_of(89))
    assert out.prune().returncode == 0
    assert out.names() == {name_of(90), name_of(89), "lauf.lock"}


def test_the_age_is_the_name_not_the_time_of_the_file(out: Outputs) -> None:
    old, new = out.run_dir(name_of(200)), out.run_dir(name_of(1))
    for folder, stamp in ((old, 4_000_000_000), (new, 1_000_000_000)):  # a fresh mtime on the old, an old one on the new
        os.utime(folder, (stamp, stamp))
    assert out.prune().returncode == 0
    assert out.names() == {name_of(1), "lauf.lock"}


def test_the_deadline_is_a_parameter(out: Outputs) -> None:
    out.run_dir(name_of(40))
    assert out.prune(EARTHX_HARVEST_KEEP_DAYS="90").returncode == 0
    assert name_of(40) in out.names()
    assert out.prune(EARTHX_HARVEST_KEEP_DAYS="30").returncode == 0
    assert name_of(40) not in out.names()


def test_a_second_run_of_the_same_minute_and_the_first_are_both_runs(out: Outputs) -> None:
    out.run_dir(name_of(300))
    out.run_dir(name_of(300, "-2"))
    out.run_dir(name_of(300, "-10"))
    assert out.prune().returncode == 0
    assert out.names() == {"lauf.lock"}


@pytest.mark.parametrize("name", [
    "2020-01-01", "2020-01-01_10", "2020-01-01_10150", "2020-01-01_1015x", "x2020-01-01_1015", "2020-01-01_1015 ",
    "2020-13-45_1015", "2020-02-30_1015", "20200101_1015", "alt", "backup", "2020-01-01_1015-", "2020-01-01_1015-a",
    "12-1-1_1015", "2020-01-01_1015.old",
])
def test_a_folder_of_another_name_stays(out: Outputs, name: str) -> None:
    folder = out.run_dir(name)
    out.run_dir(name_of(300))
    result = out.prune()
    assert result.returncode == 0, result.stderr
    assert (folder / "protokoll.txt").is_file()
    assert out.names() == {name, "lauf.lock"}


def test_a_file_named_like_a_run_stays_and_the_lock_file_stays(out: Outputs) -> None:
    (out.root / name_of(300)).write_text("no folder")
    (out.root / "lauf.lock").write_text("")
    assert out.prune().returncode == 0
    assert out.names() == {name_of(300), "lauf.lock"}


def test_a_link_named_like_an_old_run_is_not_followed_and_not_removed(out: Outputs, tmp_path: Path) -> None:
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "data.txt").write_text("keep")
    (out.root / name_of(300)).symlink_to(precious, target_is_directory=True)
    result = out.prune()
    assert result.returncode == 0
    assert (precious / "data.txt").read_text() == "keep"
    assert (out.root / name_of(300)).is_symlink()


def test_a_link_inside_an_old_run_goes_as_a_link_and_its_target_stays(out: Outputs, tmp_path: Path) -> None:
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "data.txt").write_text("keep")
    folder = out.run_dir(name_of(300))
    (folder / "link-to-dir").symlink_to(precious, target_is_directory=True)
    (folder / "link-to-file").symlink_to(precious / "data.txt")
    assert out.prune().returncode == 0
    assert name_of(300) not in out.names()
    assert (precious / "data.txt").read_text() == "keep"


def test_an_outputs_folder_that_is_a_link_is_refused_untouched(out: Outputs, tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / name_of(300)).mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    result = Outputs(link, out.lock).prune()
    assert result.returncode == 1 and "nichts geloescht" in result.stderr
    assert (real / name_of(300)).is_dir()


def test_a_lock_file_that_is_a_link_is_refused(out: Outputs, tmp_path: Path) -> None:
    out.run_dir(name_of(300))
    target = tmp_path / "elsewhere"
    (out.root / "lauf.lock").symlink_to(target)
    result = out.prune()
    assert result.returncode == 1 and not target.exists()
    assert name_of(300) in out.names()


def test_missing_outputs_or_shared_lock_stop_before_anything_goes(out: Outputs, tmp_path: Path) -> None:
    out.run_dir(name_of(300))
    assert Outputs(tmp_path / "nowhere", out.lock).prune().returncode == 1
    out.lock.unlink()
    result = out.prune()
    assert result.returncode == 1 and name_of(300) in out.names()


def test_nothing_goes_while_a_run_holds_its_lock(out: Outputs) -> None:
    out.run_dir(name_of(300))
    with open(out.root / "lauf.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = out.prune()
    assert result.returncode == 0, result.stderr
    assert "Uebersprungen" in result.stdout and name_of(300) in out.names()
    assert out.prune().returncode == 0 and name_of(300) not in out.names()  # the next day catches up


@pytest.mark.parametrize("mode", [fcntl.LOCK_EX, fcntl.LOCK_SH])
def test_the_shared_lock_is_waited_for_only_against_an_exclusive_holder(out: Outputs, mode: int) -> None:
    # A deploy or reboot holds it exclusive (skip); a backup or run holds it shared (the prune may go on).
    out.run_dir(name_of(300))
    with open(out.lock) as held:
        fcntl.flock(held, mode)
        result = out.prune()
    assert result.returncode == 0, result.stderr
    gone = name_of(300) not in out.names()
    assert gone is (mode == fcntl.LOCK_SH)
    assert ("Uebersprungen" in result.stdout) is (not gone)


def test_the_run_lock_is_free_again_afterwards(out: Outputs) -> None:
    assert out.prune().returncode == 0
    with open(out.root / "lauf.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)


# --- the newest successful run stays ---------------------------------------------------------------------------

def test_the_newest_finished_run_stays_even_beyond_the_deadline(out: Outputs) -> None:
    out.run_dir(name_of(400), done=True)
    out.run_dir(name_of(300), done=True)
    out.run_dir(name_of(200))  # newer, but never finished: removable
    out.run_dir(name_of(150, "-2"))
    result = out.prune()
    assert result.returncode == 0
    assert out.names() == {name_of(300), "lauf.lock"}
    assert "juengste erfolgreiche Lauf" in result.stdout


def test_a_second_run_in_the_same_minute_counts_as_newer(out: Outputs) -> None:
    out.run_dir(name_of(300), done=True)
    out.run_dir(name_of(300, "-2"), done=True)
    out.run_dir(name_of(300, "-10"), done=True)
    assert out.prune().returncode == 0
    assert out.names() == {name_of(300, "-10"), "lauf.lock"}


def test_without_a_finished_run_everything_old_goes(out: Outputs) -> None:
    out.run_dir(name_of(300))
    out.run_dir(name_of(100))
    result = out.prune()
    assert out.names() == {"lauf.lock"} and "juengste erfolgreiche" not in result.stdout


def test_a_finished_recent_run_protects_no_old_one(out: Outputs) -> None:
    out.run_dir(name_of(300), done=True)
    out.run_dir(name_of(2), done=True)
    result = out.prune()
    assert out.names() == {name_of(2), "lauf.lock"} and "juengste erfolgreiche" not in result.stdout


def test_a_mark_that_is_a_link_or_a_folder_is_no_mark(out: Outputs, tmp_path: Path) -> None:
    link_mark = out.run_dir(name_of(300))
    (link_mark / "fertig").symlink_to(tmp_path)
    folder_mark = out.run_dir(name_of(250))
    (folder_mark / "fertig").mkdir()
    assert out.prune().returncode == 0
    assert out.names() == {"lauf.lock"}


def test_the_mark_of_a_folder_with_the_wrong_name_protects_nothing(out: Outputs) -> None:
    out.run_dir("alt-lauf", done=True)
    out.run_dir(name_of(300))
    assert out.prune().returncode == 0
    assert out.names() == {"alt-lauf", "lauf.lock"}


# --- output, errors, arguments ---------------------------------------------------------------------------------

def test_the_output_has_counts_and_sizes_but_no_name_or_path(out: Outputs) -> None:
    for days in (300, 200, 100):
        out.run_dir(name_of(days), size=4000)
    result = out.prune()
    text = result.stdout + result.stderr
    assert re.fullmatch(r"Ausgaben: 3 Laeufe geloescht \(\d+(\.\d)?(B|KiB|MiB)\), 0 bleiben, Frist 90 Tage\.\n", text), text
    assert str(out.root) not in text and not re.search(r"\d{4}-\d{2}-\d{2}", text) and "protokoll" not in text


def test_an_empty_outputs_folder_is_fine(out: Outputs) -> None:
    result = out.prune()
    assert result.returncode == 0 and "0 Laeufe geloescht (0B), 0 bleiben" in result.stdout


def test_a_second_pass_finds_nothing_more(out: Outputs) -> None:
    out.run_dir(name_of(300))
    assert out.prune().returncode == 0
    assert "0 Laeufe geloescht" in out.prune().stdout


@pytest.mark.parametrize("days", ["0", "-5", "abc", "9 days", "1e2", "90.5", "$(id)", "100000"])
def test_a_wrong_deadline_stops_before_anything_goes(out: Outputs, days: str) -> None:
    out.run_dir(name_of(300))
    result = out.prune(EARTHX_HARVEST_KEEP_DAYS=days)
    assert result.returncode == 2 and name_of(300) in out.names()


@pytest.mark.parametrize("args", [("now",), ("--help",), ("a", "b")])
def test_arguments_are_refused(out: Outputs, args: tuple[str, ...]) -> None:
    out.run_dir(name_of(300))
    result = out.prune(*args)
    assert result.returncode == 2 and name_of(300) in out.names()


def test_a_wrong_wait_is_refused(out: Outputs) -> None:
    assert out.prune(EARTHX_HARVEST_PRUNE_LOCK_WAIT="soon").returncode == 2


def test_a_folder_that_cannot_be_removed_is_an_error_and_the_others_still_go(out: Outputs, tmp_path: Path) -> None:
    out.run_dir(name_of(300))
    out.run_dir(name_of(250))
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "rm").write_text(f'#!/bin/sh\ncase "$*" in *{name_of(300)}*) exit 1;; esac\nexec /bin/rm "$@"\n')
    (stub / "rm").chmod(0o755)
    result = out.prune(PATH=f"{stub}:{os.environ['PATH']}")
    assert result.returncode == 1 and "1 Laeufe liessen sich nicht loeschen" in result.stderr
    assert name_of(250) not in out.names() and name_of(300) in out.names()
    assert str(out.root) not in result.stderr + result.stdout and "1 Laeufe geloescht" in result.stdout


def test_the_script_looks_again_before_it_removes_and_removes_nothing_but_the_folder(out: Outputs) -> None:
    code = SCRIPT.read_text(encoding="utf-8")
    assert 'if [ -L "$dir" ] || [ ! -d "$dir" ]; then continue; fi' in code
    assert code.count("rm ") == 1 and 'rm -rf --one-file-system -- "$dir"' in code
    assert 'find "$OUT_ROOT" -mindepth 1 -maxdepth 1 -type d' in code


# --- the unit, the timer, setup, the mark of the run -----------------------------------------------------------

def test_the_script_is_executable_and_documented() -> None:
    assert os.access(SCRIPT, os.X_OK)
    handbook = (REPO / "docs" / "betrieb.md").read_text(encoding="utf-8")
    assert "earthx-harvest-prune.timer" in handbook and "harvest-prune.sh" in handbook


def test_the_service_runs_the_script_of_the_operation_as_the_owner_of_the_outputs() -> None:
    unit = SERVICE.read_text(encoding="utf-8")
    for line in ("Type=oneshot", "User=earthx", "Group=earthx", "ExecStart=/srv/earthx/betrieb/deploy/harvest-prune.sh",
                 "SyslogIdentifier=earthx-harvest-prune", "NoNewPrivileges=yes"):
        assert f"\n{line}\n" in unit, line
    assert "Environment" not in unit and "SuccessExitStatus" not in unit  # a failed removal is a failed unit


def test_the_timer_is_daily_outside_the_runs_and_made_up_after_a_stop() -> None:
    timer = TIMER.read_text(encoding="utf-8")
    assert "\nOnCalendar=*-*-* 03:15:00 UTC\n" in timer and "\nPersistent=true\n" in timer
    assert "\nWantedBy=timers.target\n" in timer
    analyze = shutil.which("systemd-analyze")
    if analyze is not None:
        subprocess.run([analyze, "calendar", "*-*-* 03:15:00 UTC"], check=True, capture_output=True)


def test_setup_installs_both_units_and_switches_the_timer_on() -> None:
    setup = SETUP.read_text(encoding="utf-8")
    for unit in ("service", "timer"):
        needle = (f'put /etc/systemd/system/earthx-harvest-prune.{unit} 0644 '
                  f'<"$HERE/systemd/earthx-harvest-prune.{unit}"')
        assert needle in setup, unit
    assert "\nsystemctl enable -q --now earthx-harvest-prune.timer\n" in setup


def test_the_run_names_the_mark_the_prune_reads() -> None:
    cycle = CYCLE.read_text(encoding="utf-8")
    assert ': >"$RUN_DIR/fertig"' in cycle and "/fertig" in SCRIPT.read_text(encoding="utf-8")


def test_the_prune_reads_the_same_folder_pattern_as_the_run_writes() -> None:
    cycle, prune = CYCLE.read_text(encoding="utf-8"), SCRIPT.read_text(encoding="utf-8")
    assert "STAMP=$(date -u +%F_%H%M)" in cycle and 'STAMP=$stamp-$n' in cycle
    assert "RUN_NAME='^([0-9]{4}-[0-9]{2}-[0-9]{2})_[0-9]{4}(-[0-9]+)?$'" in prune


def test_the_lock_paths_are_those_of_the_run() -> None:
    cycle, prune = CYCLE.read_text(encoding="utf-8"), SCRIPT.read_text(encoding="utf-8")
    for var in ("OUT_ROOT=${EARTHX_HARVEST_OUT:-/var/lib/earthx/ausgaben}", "LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}"):
        assert var in cycle and var in prune
    assert 'exec 8>>"$OUT_ROOT/lauf.lock"' in cycle and 'exec 8>>"$OUT_ROOT/lauf.lock"' in prune


