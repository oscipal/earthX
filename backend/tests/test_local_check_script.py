"""The script that runs a plan's local check block (`scripts/local-check.ps1`, docs/lokale-pruefung.md): checked as text.

The session has no PowerShell and the script runs only on Otto's computer (Windows PowerShell 5.1, no local Python), so
nothing here runs it. What a text can show is checked instead:

* the search for blocks: the patterns are read out of the script and applied with Python's `re`, to a block, several,
  none, a block outside `docs/plans/` and malformed ones (the patterns use only what both engines read the same way);
* the rules a block must keep, again with the patterns of the script;
* that nothing in the script needs PowerShell 7, and that the scanner for that catches what it should;
* the order of the steps and the promises of the task: it goes back to the branch in `finally`, writes nothing into the
  repository, fetches no source itself and starts no service.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "local-check.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")
HELP = re.compile(r"<#.*?#>", re.DOTALL)
CODE = "\n".join(line for line in HELP.sub("", TEXT).splitlines() if not line.lstrip().startswith("#"))
DOC = (REPO / "docs" / "lokale-pruefung.md").read_text(encoding="utf-8")


def literal(name: str) -> str:
    """The single-quoted value of `$name = '...'` in the script, `''` read as `'`."""
    found = re.search(rf"^\${name} = '((?:[^']|'')*)'", CODE, re.MULTILINE)
    assert found, name
    return found.group(1).replace("''", "'")


BLOCK = re.compile(literal("BlockPattern"))
MARKER = re.compile(literal("MarkerPattern"))
PLAN_PATH = re.compile(literal("PlanPathPattern"))
REFUSED = [re.compile(p.replace("''", "'")) for p in re.findall(r"(?<=\s)Pattern = '((?:[^']|'')*)'", CODE)]


def find_blocks(files: dict[str, str]) -> tuple[list[tuple[str, str, str]], int]:
    """What `Find-LocalChecks` finds in these (path, text) pairs: (name, file, body) and the markers without a block."""
    found: list[tuple[str, str, str]] = []
    unmatched = 0
    for path, text in files.items():
        if not PLAN_PATH.match(path):
            continue
        blocks = list(BLOCK.finditer(text))
        unmatched += max(0, len(MARKER.findall(text)) - len(blocks))
        found += [(m.group(1), path, m.group(2)) for m in blocks]
    return found, unmatched


def plan(*blocks: tuple[str, str], intro: str = "# Plan\n\nText.\n") -> str:
    parts = [intro]
    for name, body in blocks:
        parts.append(f"<!-- local-check:{name} -->\n```powershell\n{body}\n```\n<!-- /local-check -->\n")
    return "\n".join(parts)


def refused(body: str) -> bool:
    return any(rule.search(body) for rule in REFUSED)


# --- the search for blocks -------------------------------------------------------------------------------------

def test_one_block_is_found_with_its_name_file_and_body() -> None:
    body = "$ErrorActionPreference = 'Stop'\nWrite-Host \"fertig\""
    found, unmatched = find_blocks({"docs/plans/anzeige/a3.md": plan(("a3-zaehlung", body))})
    assert found == [("a3-zaehlung", "docs/plans/anzeige/a3.md", body)]
    assert unmatched == 0


def test_several_blocks_are_all_found_in_the_order_of_their_files() -> None:
    files = {
        "docs/plans/m5/a.md": plan(("eins", "Write-Host 1"), ("zwei", "Write-Host 2")),
        "docs/plans/m5/b.md": plan(("drei", "Write-Host 3")),
    }
    found, _ = find_blocks(files)
    assert [(name, path) for name, path, _ in found] == [
        ("eins", "docs/plans/m5/a.md"), ("zwei", "docs/plans/m5/a.md"), ("drei", "docs/plans/m5/b.md"),
    ]
    assert [body for _, _, body in found] == ["Write-Host 1", "Write-Host 2", "Write-Host 3"]


def test_a_plan_without_a_block_finds_none() -> None:
    assert find_blocks({"docs/plans/m5/a.md": "# Plan\n\n```powershell\nWrite-Host 1\n```\n"}) == ([], 0)
    assert find_blocks({}) == ([], 0)


def test_a_block_outside_docs_plans_does_not_count() -> None:
    text = plan(("probe", "Write-Host 1"))
    files = {
        "docs/lokale-pruefung.md": text,
        "CLAUDE.md": text,
        "scripts/notes.md": text,
        "backend/README.md": text,
        "docs/plans/m5/a.txt": text,
        "docs/plans/m5/a.md.bak": text,
        "docs/plans-alt/a.md": text,
        "docs/plan/a.md": text,
        "docs/Plans/a.md": text,
        "docs/plans/.md": text,
    }
    assert find_blocks(files) == ([], 0)
    assert find_blocks({**files, "docs/plans/m5/a.md": text})[0][0][:2] == ("probe", "docs/plans/m5/a.md")


def test_this_repos_own_instructions_hold_no_block_a_run_would_pick_up() -> None:
    # The page that explains the marker shows it as an example; only docs/plans/ is searched.
    assert "local-check:" in DOC
    assert find_blocks({"docs/lokale-pruefung.md": DOC}) == ([], 0)


def test_a_missing_closing_marker_gives_no_block_and_a_warning() -> None:
    text = "<!-- local-check:offen -->\n```powershell\nWrite-Host 1\n```\n\nText ohne Ende.\n"
    assert find_blocks({"docs/plans/m5/a.md": text}) == ([], 1)


def test_an_unclosed_block_does_not_swallow_the_next_one() -> None:
    # The fence of the first block ends it: a block with a fence inside is no block, and the next one stays its own.
    text = "<!-- local-check:erst -->\n```powershell\nWrite-Host 1\n```\n\n" + plan(("zweit", "Write-Host 2"))
    found, unmatched = find_blocks({"docs/plans/m5/a.md": text})
    assert [(name, body) for name, _, body in found] == [("zweit", "Write-Host 2")]
    assert unmatched == 1


@pytest.mark.parametrize("name", ["Gross", "mit_unterstrich", "-vorn", "mit leer", "", "ae\u00e4"])
def test_a_bad_name_gives_no_block(name: str) -> None:
    text = f"<!-- local-check:{name} -->\n```powershell\nWrite-Host 1\n```\n<!-- /local-check -->\n"
    assert find_blocks({"docs/plans/m5/a.md": text})[0] == []


@pytest.mark.parametrize("text", [
    "<!-- local-check:x -->\n```powershell\n```\n<!-- /local-check -->\n",             # empty block
    "<!-- local-check:x -->\n```bash\nls\n```\n<!-- /local-check -->\n",               # not powershell
    "<!-- local-check:x -->\n```powershell\nls\n```\ntext\n<!-- /local-check -->\n",    # text before the close
    "<!-- LOCAL-CHECK:x -->\n```powershell\nls\n```\n<!-- /local-check -->\n",         # the marker is lower case
    "<!-- local-check:x -->\n```powershell\nls\n```\n",                                # no closing marker
])
def test_malformed_blocks_are_not_found(text: str) -> None:
    assert find_blocks({"docs/plans/m5/a.md": text})[0] == []


def test_windows_line_endings_and_blank_lines_around_the_fence_are_read() -> None:
    text = "<!-- local-check:crlf -->\r\n\r\n```powershell\r\nWrite-Host 1\r\nWrite-Host 2\r\n```\r\n\r\n<!-- /local-check -->\r\n"
    found, _ = find_blocks({"docs/plans/m5/a.md": text})
    assert [(name, body) for name, _, body in found] == [("crlf", "Write-Host 1\r\nWrite-Host 2")]


def test_the_marker_named_in_a_sentence_is_neither_a_block_nor_a_warning() -> None:
    text = "Der Marker `<!-- local-check:name -->` steht im Plan, siehe docs/lokale-pruefung.md.\n"
    assert find_blocks({"docs/plans/m5/a.md": text}) == ([], 0)


def test_every_block_in_the_plans_of_this_repo_follows_the_rules() -> None:
    names: dict[str, list[str]] = {}
    files = {p.relative_to(REPO).as_posix(): p.read_text(encoding="utf-8") for p in (REPO / "docs" / "plans").rglob("*.md")}
    found, _ = find_blocks(files)
    for name, path, body in found:
        names.setdefault(path, []).append(name)
        assert not refused(body), f"{path}: {name}"
        assert "Read-Host" not in body, f"{path}: {name}"
    for path, in_file in names.items():
        assert len(in_file) == len(set(in_file)), f"{path}: a name twice"


# --- what a block must not do ----------------------------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "docker compose up -d postgres",
    "docker compose --profile harvest up",
    "docker  compose start api",
    "docker compose restart postgres",
    "docker compose stop",
    "docker compose down",
    "docker compose create backend",
    "docker compose run --rm backend python -m earthx.x",
    "docker compose run --build --rm harvest-display --dry-run",
    "docker compose run --rm --no-deps catalog-load",
    "docker compose exec -T postgres psql -c 'select 1'\npypgstac migrate",
    "docker compose run --rm --no-deps backend python -m earthx.catalog.load",
    "$ErrorActionPreference = 'Stop'\ndocker compose up -d --build api",
])
def test_a_block_that_starts_a_service_or_migrates_is_refused(body: str) -> None:
    assert refused(body), body


@pytest.mark.parametrize("body", [
    "docker compose run --rm --no-deps harvest-display --dry-run",
    "docker compose run --build --rm --no-deps harvest-display --json /run/x.json",
    "docker compose run --rm --no-deps backend python -m earthx.discovery.queue start",
    "docker compose exec -T postgres psql -X -q -U $u -d $d",
    "docker compose config --services",
    "docker compose build harvest-display",
    "# docker compose up -d postgres",
    "docker compose run --rm --no-deps backend python -m x  # not: docker compose up",
    "Write-Host 'Dienst start und Ende'",
    "git rev-parse --short HEAD",
])
def test_a_block_that_only_reads_is_not_refused(body: str) -> None:
    assert not refused(body), body


def test_every_rule_has_a_reason_and_the_doc_names_it() -> None:
    reasons = re.findall(r"Why = '([^']+)'", CODE)
    assert len(reasons) == len(REFUSED) == 3
    for word in ("--no-deps", "catalog-load", "depends_on", "docker compose up", "$out", "Read-Host", "J/N"):
        assert word in DOC, word


# --- PowerShell 5.1 --------------------------------------------------------------------------------------------

def blank_strings(code: str) -> str:
    """The code with its string literals emptied, so that only syntax is left to scan (no here-strings in the script)."""
    code = re.sub(r"'(?:[^']|'')*'", "''", code)
    return re.sub(r'"(?:`.|[^"`])*"', '""', code)


PS7_ONLY = {
    "ternary operator": r"\s\?\s[^\n]*\s:\s",
    "null-coalescing ??": r"\?\?",
    "null-conditional ?. or ?[": r"[\w)\]}]\?[.\[]",
    "pipeline chain &&": r"&&",
    "pipeline chain ||": r"\|\|",
    "-Parallel": r"-Parallel\b",
    "-AsHashtable": r"-AsHashtable\b",
    "-AsByteStream": r"-AsByteStream\b",
    "-Encoding utf8NoBOM": r"utf8NoBOM",
    "-LeafBase / -Extension of Split-Path": r"Split-Path\b[^\n]*-(LeafBase|Extension)\b",
    "-SkipCertificateCheck": r"-SkipCertificateCheck\b",
    "-Depth of ConvertFrom-Json": r"ConvertFrom-Json\b[^\n]*-Depth\b",
    "Join-String / Get-Error / Test-Json": r"\b(Join-String|Get-Error|Test-Json)\b",
    "-AdditionalChildPath": r"-AdditionalChildPath\b",
    "$IsWindows / $IsLinux / $IsMacOS / $PSStyle": r"\$(IsWindows|IsLinux|IsMacOS|PSStyle)\b",
    "GetRelativePath (.NET Core only)": r"GetRelativePath",
    "[System.IO.Path]::Join (.NET Core only)": r"\[System\.IO\.Path\]::Join\b",
    "StringComparison overload of Contains/Replace (.NET Core only)": r"\.(Contains|Replace)\([^)]*StringComparison",
    "three positional arguments of Join-Path": r"Join-Path[ \t]+(?:\([^()]*\)|[^\s()|-][^\s()|]*)[ \t]+(?:\([^()]*\)|[^\s()|-][^\s()|]*)[ \t]+[^\s()|-]",
    "-Encoding UTF8 writers (BOM differs between 5.1 and 7)": r"\b(Set-Content|Out-File|Add-Content)\b",
    "requires 7": r"#requires\s+-Version\s+[6-9]",
}


def ps7_findings(code: str) -> list[str]:
    stripped = blank_strings(code)
    return [what for what, pattern in PS7_ONLY.items() if re.search(pattern, stripped)]


@pytest.mark.parametrize("snippet, what", [
    ("$a = if ($x) { 1 } else { 2 }\n$b = $x ? 1 : 2", "ternary operator"),
    ("$a = $x ?? 'y'", "null-coalescing ??"),
    ("$a = $o?.Name", "null-conditional ?. or ?["),
    ("$a = $o?[0]", "null-conditional ?. or ?["),
    ("git pull && git push", "pipeline chain &&"),
    ("git pull || exit 1", "pipeline chain ||"),
    ("1..3 | ForEach-Object -Parallel { $_ }", "-Parallel"),
    ("$j = $t | ConvertFrom-Json -AsHashtable", "-AsHashtable"),
    ("Get-Content $p -AsByteStream", "-AsByteStream"),
    ("Set-Content -Encoding utf8NoBOM $p $t", "-Encoding utf8NoBOM"),
    ("Split-Path -LeafBase $p", "-LeafBase / -Extension of Split-Path"),
    ("Invoke-WebRequest $u -SkipCertificateCheck", "-SkipCertificateCheck"),
    ("$t | ConvertFrom-Json -Depth 10", "-Depth of ConvertFrom-Json"),
    ("$a | Join-String -Separator ','", "Join-String / Get-Error / Test-Json"),
    ("if ($IsWindows) { 1 }", "$IsWindows / $IsLinux / $IsMacOS / $PSStyle"),
    ("[System.IO.Path]::GetRelativePath($a, $b)", "GetRelativePath (.NET Core only)"),
    ("[System.IO.Path]::Join($a, $b)", "[System.IO.Path]::Join (.NET Core only)"),
    ("$s.Contains('x', [System.StringComparison]::Ordinal)", "StringComparison overload of Contains/Replace (.NET Core only)"),
    ("Join-Path $a 'b' 'c'", "three positional arguments of Join-Path"),
    ("'x' | Set-Content $p", "-Encoding UTF8 writers (BOM differs between 5.1 and 7)"),
    ("#requires -Version 7.0", "requires 7"),
])
def test_the_scanner_for_powershell_7_syntax_catches_it(snippet: str, what: str) -> None:
    assert what in ps7_findings(snippet), snippet


@pytest.mark.parametrize("snippet", [
    "$a = if ($x) { 1 } else { 2 }",
    "$p = Join-Path $a 'b'\n$q = Join-Path (Split-Path -Parent $a) 'earthx-ausgaben'",
    "Write-Host 'a ? b : c and && and || and ?? inside a string'",
    'Write-Host "ist das so? ja: nein"',
    "if ($a -and $b) { 1 }",
    "$s.StartsWith($y + '\\', [System.StringComparison]::OrdinalIgnoreCase)",
    "[System.IO.File]::WriteAllText($p, $t, $Utf8)",
    "$x = $o.Name",
])
def test_the_scanner_leaves_syntax_of_windows_powershell_5_alone(snippet: str) -> None:
    assert ps7_findings(snippet) == [], snippet


def test_the_script_needs_nothing_from_powershell_7() -> None:
    assert ps7_findings(CODE) == []


def test_it_is_ascii_for_windows_powershell_5() -> None:
    # Windows PowerShell 5.1 reads a file without BOM in the ANSI code page: no umlauts, no dash.
    assert SCRIPT.read_bytes().isascii()


def test_it_names_no_other_shell_and_starts_the_block_with_the_shell_it_runs_in() -> None:
    assert "pwsh" not in CODE and "powershell.exe" not in CODE
    assert "$shell = (Get-Process -Id $PID).Path" in CODE
    assert "@($shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $blockFile)" in CODE


# --- the steps and the promises --------------------------------------------------------------------------------

def test_the_steps_come_in_the_order_of_the_task() -> None:
    order = [
        "$Step = 'Pruefen'", "Assert-No-Harvest", "$Step = 'Branch'", "'git', 'branch', '--show-current'",
        "@('gh', 'pr', 'view', \"$Pr\"", "@('gh', 'pr', 'checkout', \"$Pr\")", "@('gh', 'pr', 'diff', \"$Pr\", '--name-only')", "Find-LocalChecks $changed",
        "$Refused", "Read-Host 'Diesen Block ausfuehren? (J/N)'", "Is-Inside $OutDir $Repo", "New-Item -ItemType Directory",
        "Native-Show \"block $($block.Name)\"", "Restore-Branch", "Restore-Images", "Release-Lock",
    ]
    positions = [CODE.index(item, CODE.index("$ExitCode = 1")) for item in order]  # calls, not the definitions above
    assert positions == sorted(positions), order


def test_it_checks_root_clean_state_gh_and_a_running_harvest_before_it_touches_the_branch() -> None:
    before = CODE[CODE.index("$Step = 'Pruefen'") : CODE.index("$Step = 'Branch'")]
    assert "Same-Path $here $Repo" in before and "'docker-compose.yml'" in before
    assert "@('git', 'status', '--porcelain')" in before and "if ($dirty.Count) { throw" in before
    assert "@('gh', 'auth', 'status')" in before
    assert "Assert-No-Harvest" in before
    assert "checkout" not in before and "switch" not in before


def test_a_running_harvest_is_seen_by_its_lock_and_by_its_containers() -> None:
    check = CODE[CODE.index("function Assert-No-Harvest") : CODE.index("function Release-Lock")]
    assert "$Lock = Join-Path $OutRoot 'lauf.lock'" in CODE and "Get-Process -Id" in check
    assert "label=com.docker.compose.service=$service" in check
    # Where Docker does not answer, a harvest cannot be ruled out: that stops the check.
    assert "if ($null -eq $running) { throw" in check and "if ($running.Count) { throw" in check
    harvest = (REPO / "scripts" / "harvest-cycle.ps1").read_text(encoding="utf-8")
    assert "$Lock = Join-Path $OutRoot 'lauf.lock'" in harvest


def test_the_services_it_watches_are_the_services_of_the_profile_harvest() -> None:
    services = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    profile = {name for name, service in services.items() if service.get("profiles") == ["harvest"]}
    declared = re.search(r"^\$HarvestServices = @\(([^)]*)\)", CODE, re.MULTILINE)
    assert declared
    assert set(re.findall(r"'([^']+)'", declared.group(1))) == profile


def test_it_holds_the_lock_of_the_harvest_run_while_it_runs_and_the_harvest_run_stops_at_it() -> None:
    harvest = (REPO / "scripts" / "harvest-cycle.ps1").read_text(encoding="utf-8")
    take = CODE[CODE.index("function Take-Lock") : CODE.index("function Assert-No-Harvest")]
    # The same file, the same atomic making and the same content (the process id) as in the harvest run ...
    assert "[System.IO.FileMode]::CreateNew" in take and '$bytes = $Utf8.GetBytes("$PID")' in take
    assert "$Lock = Join-Path $OutRoot 'lauf.lock'" in harvest and "[System.IO.FileMode]::CreateNew" in harvest
    # ... and the harvest run stops at a lock whose process lives, so it cannot start under a check.
    stop = harvest[harvest.index("if (-not (Take-Lock)) {") :]
    assert "'^[0-9]+$'" in stop and "Get-Process -Id ([int]$other)" in stop
    assert "Ein Lauf laeuft schon" in stop and stop.index("Ein Lauf laeuft schon") < stop.index("exit 1")
    # The lock is taken before the containers are looked at (no gap between the look and the lock), a stale one is taken over.
    check = CODE[CODE.index("function Assert-No-Harvest") : CODE.index("function Release-Lock")]
    assert check.index("Take-Lock") < check.index("'docker', 'ps', '-q'")
    assert "Remove-Item -LiteralPath $Lock" in check and "Get-Process -Id ([int]$other)" in check
    assert "$script:LockTaken = $true" in check


def test_the_lock_is_released_last_in_finally_and_only_when_it_was_taken() -> None:
    final = CODE[CODE.rindex("} finally {") : CODE.index("exit $ExitCode")]
    assert final.index("Restore-Branch") < final.index("Restore-Images") < final.index("Release-Lock")
    assert final.index("Release-Lock") < final.index("[Console]::OutputEncoding = $PreviousConsoleEncoding")
    release = CODE[CODE.index("function Release-Lock") : CODE.index("function Get-BuiltImages")]
    assert "if ($script:LockTaken)" in release and "Remove-Item -LiteralPath $Lock" in release


def test_images_the_block_built_are_built_again_from_the_branch_it_goes_back_to() -> None:
    # F1 = 1 (Otto, 30.11.2026): note the image id of every built service, build again only those whose id changed.
    before = CODE.index("$script:ImagesBefore = Get-BuiltImages")
    assert CODE.index("$Step = 'Branch'") < before < CODE.index("@('gh', 'pr', 'checkout'")
    assert "throw 'Images: " in CODE[before : before + 400]
    state = CODE[CODE.index("function Get-BuiltImages") : CODE.index("function Restore-Images")]
    assert "'docker', 'compose', '--profile', 'harvest', 'config', '--format', 'json'" in state
    assert "if (-not $entry.Value.build) { continue }" in state
    assert "'docker', 'image', 'inspect', '--format', '{{.Id}}', $image" in state
    restore = CODE[CODE.index("function Restore-Images") : CODE.index("function Restore-Branch")]
    assert "$now[$service] -ne $was" in restore and "if ($was -and" in restore
    assert "@('docker', 'compose', '--profile', 'harvest', 'build') + $changed" in restore
    # Nothing is built for a service that did not change, and nothing where the branch is not back.
    assert "if (-not $changed.Count) { return $true }" in restore
    final = CODE[CODE.rindex("} finally {") : CODE.index("exit $ExitCode")]
    assert "if ($branchBack) {" in final and "if (-not (Restore-Images)) { $ExitCode = 1 }" in final


def test_it_remembers_a_branch_or_a_detached_head_and_goes_back_in_finally() -> None:
    assert "'git', 'branch', '--show-current'" in CODE and "'git', 'rev-parse', 'HEAD'" in CODE
    assert "@('git', 'switch', '--detach', $script:Original)" in CODE
    assert "@('git', 'switch', $script:Original)" in CODE
    final = CODE[CODE.rindex("} finally {") :]
    assert "Restore-Branch" in final.split("exit $ExitCode")[0]
    assert "$branchBack = Restore-Branch" in final and "if (-not $branchBack) { $ExitCode = 1 }" in final
    # The exit comes after the finally, not out of the try.
    assert CODE.index("exit $ExitCode") > CODE.rindex("} finally {")
    assert "exit" not in CODE[: CODE.rindex("} finally {")].replace("exit $ExitCode", "")


def test_it_changes_nothing_but_the_branch_and_never_forces() -> None:
    for forbidden in ("'--force'", "'-f'", "'reset'", "'clean'", "'stash'", "'push'", "'commit'", "'merge'", "'add'",
                      "'--hard'", "'-D'", "'-d'"):
        assert forbidden not in CODE, forbidden
    # The one thing it deletes is its own lock.
    assert set(re.findall(r"Remove-Item ([^\n]*)", CODE)) == {"-LiteralPath $Lock -ErrorAction SilentlyContinue"}
    # git: only status, branch, rev-parse and switch; fetch and show for the plan files of a merged pull request.
    assert set(re.findall(r"@\('git', '([a-z-]+)'", CODE)) == {"status", "branch", "rev-parse", "switch", "fetch", "show"}
    assert "@('git', 'fetch', 'origin', 'main')" in CODE


def test_it_fetches_no_source_and_starts_no_service_itself() -> None:
    for forbidden in ("Invoke-WebRequest", "Invoke-RestMethod", "curl", "wget", "WebClient", "Start-BitsTransfer", "http://", "https://"):
        assert forbidden not in CODE, forbidden
    assert set(re.findall(r"'gh', '([a-z]+)', '([a-z-]+)'", CODE)) == {("auth", "status"), ("pr", "view"), ("pr", "checkout"), ("pr", "diff")}
    assert set(re.findall(r"'docker', '([a-z]+)'", CODE)) == {"ps", "compose", "image"}
    # compose: read the configuration, and build again what a block overwrote; never up/start/run/exec/down.
    verbs = set(re.findall(r"'docker', 'compose', '--profile', 'harvest', '([a-z]+)'", CODE))
    assert verbs == {"config", "build"}
    assert CODE.count("'build')") == 1
    assert "'image', 'inspect'" in CODE and set(re.findall(r"'image', '([a-z]+)'", CODE)) == {"inspect"}


def test_the_output_goes_next_to_the_checkout_and_is_proved_to_be_outside_the_repo() -> None:
    harvest = (REPO / "scripts" / "harvest-cycle.ps1").read_text(encoding="utf-8")
    expression = "$OutRoot = Join-Path (Split-Path -Parent $Repo) 'earthx-ausgaben'"
    assert expression in CODE and expression in harvest
    assert '$OutDir = Join-Path $OutRoot "$Pr-$($block.Name)"' in CODE
    assert CODE.index("if (Is-Inside $OutDir $Repo) { throw") < CODE.index("New-Item -ItemType Directory -Force -Path $OutDir")
    for call in re.findall(r"\[System\.IO\.File\]::(?:Write|Append)All(?:Text|Lines)\(([^,]+),", CODE):
        assert call.strip().startswith(("$script:Log", "$blockFile")), call


def test_the_encoding_is_utf_8_for_the_console_the_pipe_the_log_and_the_block() -> None:
    assert "$Utf8 = New-Object System.Text.UTF8Encoding $false" in CODE
    assert "[Console]::OutputEncoding = $Utf8" in CODE and "$OutputEncoding = $Utf8" in CODE
    # The caller's settings come back, and the block sets its own (a process of its own does not inherit $OutputEncoding).
    assert "[Console]::OutputEncoding = $PreviousConsoleEncoding" in CODE and "$OutputEncoding = $PreviousOutputEncoding" in CODE
    assert "`$OutputEncoding = New-Object System.Text.UTF8Encoding `$false" in CODE
    # 5.1 reads the block file as UTF-8 only with a BOM; the log is without one.
    assert "$Utf8Bom = New-Object System.Text.UTF8Encoding $true" in CODE
    assert "WriteAllText($blockFile, $preface + $block.Body + \"`n\", $Utf8Bom)" in CODE
    assert "$script:Log = Join-Path $OutDir 'lauf.txt'" in CODE


def test_the_block_gets_out_and_its_own_process() -> None:
    assert "`$out = '$quoted'" in CODE and "$OutDir.Replace(\"'\", \"''\")" in CODE
    assert "Native-Show \"block $($block.Name)\"" in CODE
    assert "if ($code -ne 0) { throw \"Block: " in CODE


def test_a_repo_changed_by_the_block_is_an_error() -> None:
    after = CODE[CODE.index("$code = Native-Show") : CODE.index("} catch {\n    Say")]
    assert "@('git', 'status', '--porcelain')" in after and "throw 'Block: " in after
    assert after.index("throw 'Block: ") < after.index("$ExitCode = 0")


def test_no_confirmation_no_block() -> None:
    answer = CODE[CODE.index("$answer = Read-Host") :]
    assert answer.index("-notmatch '^\\s*[jJ]([aA])?\\s*$'") < answer.index("Say 'Abgebrochen, nichts ausgefuehrt.'")
    assert answer.index("Say 'Abgebrochen, nichts ausgefuehrt.'") < answer.index("Native-Show")
    # A refusal by the rules and a missing name stop before the question.
    assert CODE.index("foreach ($rule in $Refused)") < CODE.index("Read-Host")
    assert CODE.index("throw 'Suche: Mehrere Bloecke, bitte -Name angeben.'") < CODE.index("Read-Host")


def test_several_blocks_need_a_name_and_a_wrong_name_lists_the_blocks() -> None:
    assert "[ValidatePattern('^[a-z0-9][a-z0-9-]*$')]" in CODE
    assert "$_.Name -ceq $Name" in CODE
    assert CODE.count('Write-Host ("  {0}   ({1})" -f $b.Name, $b.File)') == 2
    assert "throw \"Suche: PR $Pr hat in seinen Plan-Dateien (docs/plans/*.md) keinen Block local-check." in CODE


def test_every_error_names_its_step() -> None:
    for message in re.findall(r'throw ["\']([^"\']+)', CODE):
        assert re.match(r"[A-Z][A-Za-z]+: ", message), message


def test_it_lists_its_files_with_the_path_and_marks_old_ones() -> None:
    final = CODE[CODE.index("Ausgabedateien in"):]
    assert "Get-ChildItem -LiteralPath $OutDir -File -Recurse" in final
    assert "$item.FullName" in final and "$item.LastWriteTime -lt $Started" in final


def test_lines_never_unrolls_its_array() -> None:
    lines = CODE[CODE.index("function Lines") : CODE.index("function Tail")]
    assert "return ,$found" in lines and "2>$null" in lines


# --- a merged pull request -------------------------------------------------------------------------------------

MERGED = CODE[CODE.index("$Step = 'Checkout'") : CODE.index("$Step = 'Bestaetigung'")]


def test_the_state_of_the_pull_request_is_read_before_anything_is_checked_out() -> None:
    assert MERGED.index("'gh', 'pr', 'view', \"$Pr\", '--json', 'state'") < MERGED.index("'gh', 'pr', 'checkout'")
    assert "-ceq 'MERGED'" in MERGED
    # An unreadable answer stops; it never falls back to a checkout.
    assert "throw \"Checkout: Der Stand von PR $Pr ist nicht zu lesen" in MERGED
    assert "throw \"Checkout: Die Antwort von gh pr view" in MERGED


def test_a_merged_pull_request_is_not_checked_out_and_its_block_comes_from_main() -> None:
    merged = MERGED[MERGED.index("if ($Merged) {") : MERGED.index("} else {")]
    assert "'gh', 'pr', 'checkout'" not in merged and "CheckedOut" not in merged
    assert "@('git', 'fetch', 'origin', 'main')" in merged and "$Ref = 'origin/main'" in merged
    # The checkout, and the way back, belong to the open pull request alone.
    opened = MERGED[MERGED.index("} else {") :]
    assert "'gh', 'pr', 'checkout'" in opened and "$script:CheckedOut = $true" in opened
    assert "if (-not $script:Original -or -not $script:CheckedOut) { return $true }" in CODE
    assert "Find-LocalChecks $changed $Ref" in MERGED


def test_the_head_of_the_output_says_where_the_block_comes_from() -> None:
    assert "$Origin = 'PR gemergt, Block von main'" in MERGED
    assert '$Origin = "$Origin, Stand $commit"' in MERGED
    after = CODE[CODE.index("$Step = 'Bestaetigung'") :]
    assert "if ($Merged) { Write-Host $Origin }" in after
    log_head = after[after.index("Say \"Lokale Pruefung") :]
    assert log_head.index("if ($Merged) { Say $Origin }") < log_head.index("Say \"PR $Pr, Block")


def test_no_block_on_main_gives_a_clear_message_and_runs_nothing() -> None:
    assert "PR $Pr ist gemergt, aber auf main (Stand $commit) gibt es in seinen Plan-Dateien" in MERGED
    assert MERGED.index("ist gemergt, aber auf main") < MERGED.index("keinen Block local-check. Format")
    # Still before the question J/N, which stays for a merged pull request too.
    assert CODE.index("ist gemergt, aber auf main") < CODE.index("Read-Host")
    assert "if ($Merged)" not in CODE[CODE.index("$answer = Read-Host") : CODE.index("$Step = 'Ausgabe'")]


def test_the_plan_files_are_read_from_the_ref_and_a_missing_file_is_skipped() -> None:
    reader = CODE[CODE.index("function Get-RefText") : CODE.index("function Find-LocalChecks")]
    assert "@('git', 'show', \"$Ref`:$File\")" in reader
    assert "-ne 0) { return $null }" in reader
    find = CODE[CODE.index("function Find-LocalChecks") : CODE.index("function Take-Lock")]
    assert find.index("-cnotmatch $PlanPathPattern") < find.index("Get-RefText $Ref $file")
    assert "if ($null -eq $text) { continue }" in find
    # Without a ref the checkout is read as before.
    assert "[System.IO.File]::ReadAllText($path, $Utf8)" in find


def test_the_doc_describes_the_merged_case() -> None:
    assert "gemergt" in DOC and "origin/main" in DOC and "PR gemergt, Block von main, Stand" in DOC
