"""deploy/dump-prune.sh: the dumps before migrations live at most 14 days and at most two stay (M6-16 E6, L8 = 1).

Real files in tmp_path, the script as it runs on the server (bash, find, date, stat). The dumps are named as
deploy/release.sh names them, dated back from now (UTC).
"""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "dump-prune.sh"
SERVICE = REPO / "deploy" / "systemd" / "earthx-harvest-prune.service"
RELEASE = REPO / "deploy" / "release.sh"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
# The dumps of Keycloak before a new image (M6-17a F12): a folder of their own below the dumps.
KEYCLOAK_DUMPS = "/var/lib/earthx/release/dumps/keycloak"


def name_of(ago: timedelta, suffix: str = "") -> str:
    return (datetime.now(UTC) - ago).strftime("%Y%m%dT%H%M%SZ") + f"_{COMMIT}.dump" + suffix


def days(n: float) -> timedelta:
    return timedelta(days=n)


class Dumps:
    def __init__(self, root: Path) -> None:
        self.root = root

    def add(self, name: str, size: int = 100) -> Path:
        path = self.root / name
        path.write_bytes(b"x" * size)
        return path

    def names(self) -> set[str]:
        return {p.name for p in self.root.iterdir()}

    def prune(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        full = {"PATH": os.environ["PATH"], "EARTHX_DUMPS": str(self.root), **env}
        return subprocess.run(
            ["bash", str(SCRIPT), *args], env=full, capture_output=True, text=True, timeout=60, check=False
        )


@pytest.fixture
def dumps(tmp_path: Path) -> Dumps:
    root = tmp_path / "release" / "dumps"
    root.mkdir(parents=True)
    return Dumps(root)


def test_a_dump_older_than_14_days_goes_and_a_newer_one_stays(dumps: Dumps) -> None:
    old, new = name_of(days(15)), name_of(days(3))
    dumps.add(old, size=2048)
    dumps.add(new)
    result = dumps.prune()
    assert result.returncode == 0, result.stderr
    assert dumps.names() == {new}
    assert "Dumps (release): 1 geloescht (2.0KiB), 1 bleiben, Frist 14 Tage, hoechstens 2." in result.stdout


def test_the_deadline_counts_from_the_time_in_the_name_not_from_the_file(dumps: Dumps) -> None:
    just_over, just_under = name_of(days(14) + timedelta(minutes=5)), name_of(days(14) - timedelta(minutes=5))
    dumps.add(just_over)
    dumps.add(just_under)
    old_file = dumps.add(name_of(days(1)))
    past = (datetime.now(UTC) - days(400)).timestamp()
    os.utime(old_file, (past, past))
    assert dumps.prune().returncode == 0
    assert dumps.names() == {just_under, old_file.name}


def test_at_most_the_newest_two_stay_even_inside_the_deadline(dumps: Dumps) -> None:
    names = [name_of(days(n)) for n in (1, 2, 3, 4)]
    for name in names:
        dumps.add(name)
    assert dumps.prune().returncode == 0
    assert dumps.names() == set(names[:2])


def test_both_rules_together_can_leave_none(dumps: Dumps) -> None:
    for n in (20, 30, 40):
        dumps.add(name_of(days(n)))
    result = dumps.prune()
    assert result.returncode == 0 and dumps.names() == set()
    assert "3 geloescht" in result.stdout and "0 bleiben" in result.stdout


def test_a_part_of_a_failed_dump_goes_by_the_deadline_and_never_counts_as_a_dump(dumps: Dumps) -> None:
    fresh_part, old_part = name_of(days(0.1), ".partial"), name_of(days(20), ".partial")
    dumps.add(fresh_part)
    dumps.add(old_part)
    two = [name_of(days(1)), name_of(days(2))]
    for name in two:
        dumps.add(name)
    assert dumps.prune().returncode == 0
    assert dumps.names() == {fresh_part, *two}


def test_other_names_links_and_folders_stay(dumps: Dumps, tmp_path: Path) -> None:
    outside = tmp_path / "outside.dump"
    outside.write_bytes(b"keep")
    link = dumps.root / name_of(days(30))
    link.symlink_to(outside)
    folder = dumps.root / name_of(days(31))
    folder.mkdir()
    for other in (
        "notes.txt",
        f"20200101T000000Z_{COMMIT}.sql",
        "20200101T000000Z_NOTHEX.dump",
        "20201340T000000Z_abcdef0.dump",
    ):
        dumps.add(other)
    assert dumps.prune().returncode == 0
    assert dumps.names() == {
        link.name,
        folder.name,
        "notes.txt",
        f"20200101T000000Z_{COMMIT}.sql",
        "20200101T000000Z_NOTHEX.dump",
        "20201340T000000Z_abcdef0.dump",
    }
    assert outside.read_bytes() == b"keep"


def test_no_name_of_a_dump_is_in_the_output(dumps: Dumps) -> None:
    for n in (1, 2, 20):
        dumps.add(name_of(days(n)))
    result = dumps.prune()
    assert COMMIT[:7] not in result.stdout + result.stderr
    assert str(dumps.root) not in result.stdout + result.stderr


def test_without_the_folder_there_is_nothing_to_do(tmp_path: Path) -> None:
    result = Dumps(tmp_path / "none").prune()
    assert result.returncode == 0 and result.stdout == "Dumps (none): Ordner fehlt, nichts zu tun.\n"


def test_a_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / name_of(days(30))).write_bytes(b"x")
    link = tmp_path / "dumps"
    link.symlink_to(real)
    result = Dumps(link).prune()
    assert result.returncode == 1 and "Link" in result.stderr
    assert len(list(real.iterdir())) == 1


def test_a_dump_that_cannot_be_removed_fails_the_run(dumps: Dumps) -> None:
    if os.geteuid() == 0:
        pytest.skip("root removes from a read-only folder")
    dumps.add(name_of(days(30)))
    dumps.root.chmod(0o500)
    try:
        result = dumps.prune()
    finally:
        dumps.root.chmod(0o700)
    assert result.returncode == 1 and "FEHLER (release): 1 Dumps liessen sich nicht loeschen." in result.stderr


@pytest.mark.parametrize(
    ("args", "env"),
    [(["now"], {}), ([], {"EARTHX_DUMP_KEEP_DAYS": "0"}), ([], {"EARTHX_DUMP_KEEP_DAYS": "14d"})],
)
def test_wrong_arguments_remove_nothing(dumps: Dumps, args: list[str], env: dict[str, str]) -> None:
    dumps.add(name_of(days(30)))
    assert dumps.prune(*args, **env).returncode == 2
    assert len(dumps.names()) == 1


# --- where it runs, and release.sh beside it ---------------------------------------------------------------------


def test_the_timer_of_m6_22_runs_it_before_the_outputs_and_no_unit_of_its_own_exists() -> None:
    unit = SERVICE.read_text(encoding="utf-8")
    starts = [line for line in unit.splitlines() if line.startswith("ExecStart=")]
    assert starts == [
        "ExecStart=/srv/earthx/betrieb/deploy/dump-prune.sh",
        f"ExecStart=/usr/bin/env EARTHX_DUMPS={KEYCLOAK_DUMPS} /srv/earthx/betrieb/deploy/dump-prune.sh",
        "ExecStart=/srv/earthx/betrieb/deploy/harvest-prune.sh",
    ]
    assert not list((REPO / "deploy" / "systemd").glob("*dump*"))
    assert os.access(SCRIPT, os.X_OK)


def test_the_dumps_of_keycloak_go_by_the_same_rules_in_their_own_folder(dumps: Dumps) -> None:
    keycloak = dumps.root / "keycloak"
    keycloak.mkdir()
    platform = [name_of(days(n)) for n in (1, 20)]
    for name in platform:
        dumps.add(name)
    own = [name_of(days(n)) for n in (1, 2, 3, 15)]
    for name in own:
        (keycloak / name).write_bytes(b"x")
    # The unit's two calls, in its order: the folder of the platform leaves the subfolder alone, the second call
    # prunes the subfolder only.
    assert dumps.prune().returncode == 0
    assert dumps.names() == {platform[0], "keycloak"}
    assert {p.name for p in keycloak.iterdir()} == set(own)
    result = Dumps(keycloak).prune()
    assert result.returncode == 0, result.stderr
    assert {p.name for p in keycloak.iterdir()} == set(own[:2])
    assert result.stdout.startswith("Dumps (keycloak): 2 geloescht")
    assert dumps.names() == {platform[0], "keycloak"}


def test_before_the_first_dump_of_keycloak_its_missing_folder_is_no_error(dumps: Dumps) -> None:
    result = Dumps(dumps.root / "keycloak").prune()
    assert result.returncode == 0 and not (dumps.root / "keycloak").exists()
    assert result.stdout == "Dumps (keycloak): Ordner fehlt, nichts zu tun.\n"


def test_a_slash_at_the_end_of_the_folder_changes_no_name_in_the_line(dumps: Dumps) -> None:
    keycloak = dumps.root / "keycloak"
    keycloak.mkdir()
    result = dumps.prune(EARTHX_DUMPS=f"{keycloak}/")
    assert result.returncode == 0 and result.stdout.startswith("Dumps (keycloak): 0 geloescht")
    result = dumps.prune(EARTHX_DUMPS=f"{dumps.root}/")
    assert result.stdout.startswith("Dumps (release): 0 geloescht")


def test_it_reads_the_folder_and_the_names_release_sh_writes() -> None:
    release = RELEASE.read_text(encoding="utf-8")
    assert "STATE=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release}" in release and "DUMPS=$STATE/dumps" in release
    # M6-17a F5, F12: dump() writes into $DUMPS, or into $AUTH_DUMPS for Keycloak's database, the folder of the
    # second call of this script.
    assert "folder=$DUMPS" in release and "AUTH_DUMPS=$DUMPS/keycloak" in release and "folder=$AUTH_DUMPS" in release
    assert 'file="$folder/$(date -u +%Y%m%dT%H%M%SZ)_$commit' in release and "partial=$file.partial" in release
    assert "KEEP_DUMPS=2" in release
    script = SCRIPT.read_text(encoding="utf-8")
    assert "DUMPS=${EARTHX_DUMPS:-/var/lib/earthx/release/dumps}" in script and "KEEP_COUNT=2" in script


def test_the_handbook_names_the_deadline() -> None:
    handbook = (REPO / "docs" / "betrieb.md").read_text(encoding="utf-8")
    assert "dump-prune.sh" in handbook and "14 Tage" in handbook
