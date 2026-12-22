"""The page for operators of the sources, /about/crawler (M6-11, docs/plans/m6/m6-11-ausgehende-ip.md §3.1).

deploy/proxy/about/crawler.html is a template of Caddy, read as text: Docker never runs in the CI's test jobs
(adr/0002 §1); deploy/proxy/check.sh renders it with Caddy, also from a hosts.yaml full of what HTML must escape.
Here: every value goes out escaped, the row check.sh expects has the columns of the table, every number the page
states is the code's, the steps it says read robots.txt are the ones that do, every function that builds a Policy is on
it, and its User-Agent is the one compose.prod.yaml sets.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from earthx.catalog.hosts import HARVEST_MIN_INTERVAL_S, HostLimit
from earthx.discovery import display_run, harvest, linkcheck, propose, registers
from earthx.gateway import client
from earthx.gateway.policy import DEFAULT_USER_AGENT, Policy, product_token
from earthx.readers import mapimage, vector_source
from tests.compose.test_compose_prod import PROD, USER_AGENT, _environment
from tests.compose.test_proxy import CADDYFILE, CHECK, ENV, STATIC_PAGES

REPO = Path(__file__).resolve().parents[3]
PAGE_FILE = "deploy/proxy/about/crawler.html"
PAGE = (REPO / PAGE_FILE).read_text(encoding="utf-8")
CHECK_SH = (REPO / "deploy" / "proxy" / "check.sh").read_text(encoding="utf-8")
BACKEND = REPO / "backend"

# A template action: `{{ … }}`, with or without Go's trim markers.
ACTION = re.compile(r"\{\{-?\s*(.*?)\s*-?\}\}", re.S)
# Actions that print nothing: comments, assignments and control words.
SILENT = re.compile(r"^(/\*.*\*/|\$\w+ := .+|range .+|if .+|else|end)$", re.S)
# What a number in the text may be without coming from the code: the RFC of robots.txt and status codes.
FIXED_NUMBERS = {"9309", "421", "429"}
# Builders of a Policy the page need not name, each with its reason.
NOT_ON_THE_PAGE = {"earthx.gateway.policy:policy_from_env": "the gateway's builder from the environment; no process uses it"}


def _actions(text: str) -> list[str]:
    return ACTION.findall(text)


def _outputs(text: str) -> list[str]:
    return [action for action in _actions(text) if not SILENT.match(action)]


def _unescaped(text: str) -> list[str]:
    return [action for action in _outputs(text) if not action.endswith("| html")]


def _number(value: float | int) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def _same(values: list[float | int]) -> str:
    assert len(set(values)) == 1, values
    return _number(values[0])


# --- escaping ---------------------------------------------------------------------------------------------------


def test_every_value_the_page_prints_is_escaped() -> None:
    """Caddy's templates are Go's text/template: nothing is escaped unless the template says so."""
    assert _outputs(PAGE), "the page prints no value at all"
    assert _unescaped(PAGE) == []


@pytest.mark.parametrize(
    "line",
    [
        "<td>{{ $host }}</td>",
        "<td>{{ $limit.connections | printf \"%v\" }}</td>",
        '<a href="mailto:{{ env "EARTHX_CONTACT" }}">',
        "{{- $limit.reason -}}",
    ],
)
def test_a_value_without_html_is_caught(line: str) -> None:
    assert _unescaped(PAGE + line)


# --- the table and the row check.sh expects ---------------------------------------------------------------------

# What `html` of Go's text/template makes of the characters it escapes.
GO_HTML = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&#34;", "'": "&#39;"})
FIXTURE = re.compile(r"^cat >/var/www/catalog/hosts\.yaml <<'YAML'\n(.*?)^YAML$", re.M | re.S)


def _one(pattern: str | re.Pattern[str], text: str) -> str:
    found = re.findall(pattern, text)
    assert len(found) == 1, (pattern, len(found))
    return found[0]


def _cells(row: str) -> list[str]:
    return re.findall(r"<td>(.*?)</td>", row)


def _table_problems(page: str, check: str) -> list[str]:
    """Where the table of the page, the hosts.yaml check.sh swaps in and the row check.sh expects of it do not agree."""
    header = re.findall(r"<th>(.*?)</th>", _one(r"<thead><tr>(.*?)</tr></thead>", page))
    columns = []
    for cell in _cells(_one(r"(?s)\{\{- range \$host, \$limit := \$hosts \}\}\n(<tr>.*?</tr>)\n\{\{- end \}\}", page)):
        names = {host or field for host, field in re.findall(r"\$(host)\b|\$limit\.(\w+)", cell)}
        assert len(names) == 1, f"a cell shows one value: {cell}"
        columns += names
    expected = _cells(_one(r"grep -qF '(<tr><td>.*?</tr>)'", check))
    [(host, limit)] = yaml.safe_load(_one(FIXTURE, check))["hosts"].items()
    values = {"host": host, **limit}

    problems = []
    if len(header) != len(columns):
        problems.append(f"the page has {len(header)} headings for {len(columns)} cells")
    if len(expected) != len(columns):
        problems.append(f"check.sh expects {len(expected)} cells, the page has {len(columns)}")
    if set(values) != set(columns):
        problems.append(f"check.sh sets {sorted(values)}, the page shows {sorted(columns)}")
    problems += [f"{name} holds nothing HTML must escape" for name, value in values.items()
                 if str(value).translate(GO_HTML) == str(value)]
    problems += [f"check.sh expects {cell} for {name}" for name, cell in zip(columns, expected, strict=False)
                 if name in values and cell != str(values[name]).translate(GO_HTML)]
    return problems


def test_the_row_check_sh_expects_has_the_columns_of_the_table() -> None:
    """The CI never runs check.sh, so a column added to the page alone turns red here."""
    assert _table_problems(PAGE, CHECK_SH) == []


HEADING = "<th>Timeout</th>"
CELL = "<td>{{ if $limit.timeout_s }}"
NEW_CELL = "<td>{{ $limit.credential | html }}</td>"
FIXTURE_LINE = '    timeout_s: "<i>"\n'
EXPECTED_CELL = "<td>&lt;u&gt;&#39;&amp;&#34;</td>"


@pytest.mark.parametrize(
    ("page_edits", "check_edits", "problem"),
    [
        pytest.param([(HEADING, "<th>New</th>" + HEADING), (CELL, NEW_CELL + CELL)], [],
                     "check.sh expects 5 cells, the page has 6", id="a new column on the page alone"),
        pytest.param([(HEADING, "<th>New</th>" + HEADING)], [], "the page has 6 headings for 5 cells", id="a heading alone"),
        pytest.param([(CELL, NEW_CELL + CELL)], [], "the page has 5 headings for 6 cells", id="a cell alone"),
        pytest.param([(HEADING, "<th>New</th>" + HEADING), (CELL, NEW_CELL + CELL)],
                     [(EXPECTED_CELL, EXPECTED_CELL + "<td>-</td>")], "check.sh sets", id="a cell without its field"),
        pytest.param([], [(EXPECTED_CELL, "")], "check.sh expects 4 cells, the page has 5", id="the row before M6-38"),
        pytest.param([], [(FIXTURE_LINE, FIXTURE_LINE + '    credential: "<s>"\n')], "check.sh sets",
                     id="a field the page does not show"),
        pytest.param([], [(FIXTURE_LINE, "    timeout_s: 5\n"), ("<td>&lt;i&gt;</td>", "<td>5</td>")],
                     "timeout_s holds nothing HTML must escape", id="a value that proves nothing"),
        pytest.param([], [(EXPECTED_CELL, "<td>&lt;u&gt;</td>")], "check.sh expects &lt;u&gt; for harvest_interval_s",
                     id="the wrong value"),
    ],
)
def test_a_table_and_a_row_that_do_not_agree_are_caught(
    page_edits: list[tuple[str, str]], check_edits: list[tuple[str, str]], problem: str
) -> None:
    def edited(text: str, edits: list[tuple[str, str]]) -> str:
        for old, new in edits:
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        return text

    problems = _table_problems(edited(PAGE, page_edits), edited(CHECK_SH, check_edits))
    assert any(found.startswith(problem) for found in problems), problems


# --- values from outside ----------------------------------------------------------------------------------------


def _page_variables() -> set[str]:
    return set(re.findall(r'env "([A-Z0-9_]+)"', PAGE))


def test_the_page_reads_what_the_proxy_service_and_the_check_set() -> None:
    variables = _page_variables()
    assert variables == {
        "EARTHX_PUBLIC_NAME", "EARTHX_CRAWLER_AGENT", "EARTHX_CRAWLER_AGENT_FORMER", "EARTHX_DOMAIN", "EARTHX_CONTACT",
        "EARTHX_SERVER_NAME",
    }
    assert variables <= set(PROD["proxy"]["environment"])
    assert variables <= set(CHECK["services"]["check"]["environment"])
    assert set(ENV.findall(CADDYFILE)) | variables == set(PROD["proxy"]["environment"])


def test_the_page_reads_one_file_the_proxy_mounts() -> None:
    assert re.findall(r'readFile "([^"]+)"', PAGE) == ["catalog/hosts.yaml"]
    assert "include" not in PAGE and "httpInclude" not in PAGE
    assert "./backend/catalog:/var/www/catalog:ro" in PROD["proxy"]["volumes"]
    assert "../../backend/catalog:/check/catalog:ro" in CHECK["services"]["check"]["volumes"]
    assert "./about:/var/www/about:ro" in CHECK["services"]["check"]["volumes"]
    assert STATIC_PAGES["/about/crawler"] == PAGE_FILE


def test_the_table_shows_limits_only_never_the_reason() -> None:
    """A reason in hosts.yaml names plans, decisions and people; the page shows the numbers."""
    shown = set(re.findall(r"\$limit\.(\w+)", PAGE))
    assert shown == {"connections", "interval_s", "harvest_interval_s", "timeout_s"}
    assert shown <= {field.name for field in dataclasses.fields(HostLimit)} - {"reason"}
    assert "reason" not in PAGE


def test_the_page_names_no_person_address_or_domain() -> None:
    assert "@" not in PAGE, "the contact comes from EARTHX_CONTACT"
    assert "Otto" not in PAGE
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", PAGE)
    hrefs = re.findall(r'href="([^"]*)"', PAGE)
    assert hrefs
    for href in hrefs:
        assert href.startswith(("https://github.com/oscipal/earthX", "mailto:{{")), href


def test_the_user_agent_on_the_page_is_the_one_of_compose() -> None:
    assert re.search(r'\$crawler := env "EARTHX_CRAWLER_AGENT"', PAGE)
    assert re.search(r'\$domain := env "EARTHX_DOMAIN"', PAGE)
    shown = "<code>{{ $crawler | html }}/&lt;release&gt; (+https://{{ $domain | html }}/about/crawler)</code>"
    assert shown in PAGE
    assert USER_AGENT.fullmatch(_environment("api")["EARTHX_USER_AGENT"])


def test_the_name_is_the_heading_and_the_token_is_what_robots_txt_names() -> None:
    """The display name may hold a dot, which no token of robots.txt may (RFC 9309 §2.2.1): the page puts the name only
    where a visitor reads it, and the token in the User-Agent, in the way operators write to us and in the match."""
    assert re.search(r'\$name := env "EARTHX_PUBLIC_NAME"', PAGE)
    assert "<h1>About the {{ $name | html }} crawler</h1>" in PAGE
    assert "<pre><code>User-agent: {{ $crawler | html }}</code></pre>" in PAGE
    assert "We match groups against our token <code>{{ $crawler | html }}</code>" in PAGE
    assert "Add a group for <code>{{ $crawler | html }}</code>" in PAGE
    for line in PAGE.splitlines():
        if re.search(r"/&lt;release&gt;|User-agent:|robots\.txt|\btoken\b", line):
            assert "$name" not in line, line
    uses = re.findall(r"\{\{\s*\$name\b", PAGE)
    assert len(uses) == 3, "the title, the heading and the first sentence"


def test_the_former_tokens_are_named_each_escaped_and_skipped_when_empty() -> None:
    """M6-32 F5: the tokens of EARTHX_CRAWLER_AGENT_FORMER each in a code element, an empty element or an unset variable
    adds nothing; the token of the local default stands as text the numbers check compares with the code."""
    assert re.search(r'\$former := env "EARTHX_CRAWLER_AGENT_FORMER"', PAGE)
    assert '{{ range $agent := splitList "," $former }}{{ if trim $agent }},\n<code>{{ trim $agent | html }}</code>' in PAGE
    assert "$former" not in PAGE.split("How to limit or block us")[1], "operators write the current token only"


def test_a_name_used_as_the_token_is_caught() -> None:
    swapped = PAGE.replace("User-agent: {{ $crawler | html }}", "User-agent: {{ $name | html }}")
    assert swapped != PAGE
    assert "<pre><code>User-agent: {{ $crawler | html }}</code></pre>" not in swapped


def test_the_hosts_file_has_the_shape_the_template_reads() -> None:
    hosts = yaml.safe_load((BACKEND / "catalog" / "hosts.yaml").read_text(encoding="utf-8"))
    assert sorted(hosts) == ["address_separate", "blocked", "hosts"]
    assert hosts["hosts"] and all("connections" in limit for limit in hosts["hosts"].values())
    # The page shows the table of hosts only; the list of hosts kept apart from their address is no business of it,
    # nor the list of blocked hosts (M6-31), whose operators asked us to stay away, not to be named.
    assert "address_separate" not in PAGE
    assert "blocked" not in PAGE


# --- numbers from the code --------------------------------------------------------------------------------------


def _expected_numbers() -> dict[str, str]:
    none: frozenset[str] = frozenset()
    one_by_one = [
        registers.root_policy(none, {}),
        propose.file_policy(none, {}),
        linkcheck.link_policy(none, {}, SimpleNamespace(max_page_bytes=1024)),  # type: ignore[arg-type]
        display_run.display_policy(none, {}, probe=True, max_bytes=1024),
    ]
    check_of_tiles = display_run.display_policy(none, {}, probe=False, max_bytes=1024)
    tiles = [check_of_tiles, mapimage.map_image_policy(none)]
    # F13 (Takt je Adresse): our own check of the tiles keeps the spacing of every step, a visitor's tiles keep none.
    assert mapimage.map_image_policy(none).min_interval_s == 0
    # Every step groups hosts without a line by address (QS-4), the register of catalogues too.
    assert all(policy.group_by_address for policy in [*one_by_one, *tiles])
    assert Policy(allowed_hosts=none).retry_rate_limited, "a visitor's reads try a 429 again"
    return {
        "unlisted.connections": _same([policy.max_connections_per_host for policy in one_by_one]),
        "unlisted.interval_s": _same([policy.min_interval_s for policy in [*one_by_one, check_of_tiles]]),
        "unlisted.tile_connections": _same([policy.max_connections_per_host for policy in tiles]),
        "robots.max_crawl_delay_s": _number(client.MAX_CRAWL_DELAY_S),
        "robots.cache_hours": _number(client.ROBOTS_MAX_AGE_S / 3600),
        "harvest.min_interval_s": _number(HARVEST_MIN_INTERVAL_S),
        "harvest.backoff_first_min": _number(harvest.BACKOFF_FIRST_S / 60),
        "harvest.backoff_max_min": _number(harvest.BACKOFF_MAX_S / 60),
        "harvest.backoff_budget_min": _number(harvest.BACKOFF_BUDGET_S / 60),
        "vector.interval_s": _number(vector_source.SPACING_S),
        "vector.max_crawl_delay_s": _number(vector_source.MAX_CRAWL_DELAY_S),
        "interactive.max_attempts": _number(client.MAX_ATTEMPTS),
        "interactive.max_retry_after_s": _number(client.MAX_RETRY_AFTER_S),
        "robots.default_token": product_token(DEFAULT_USER_AGENT),
    }


def _stated(text: str) -> dict[str, str]:
    pairs = re.findall(r'<span data-from="([a-z_.]+)">([^<]*)</span>', text)
    keys = [key for key, _ in pairs]
    assert len(keys) == len(set(keys)), "a number stated twice"
    return dict(pairs)


def test_every_number_on_the_page_is_the_codes() -> None:
    assert _stated(PAGE) == _expected_numbers()


def test_a_number_changed_on_the_page_fails() -> None:
    changed = PAGE.replace('<span data-from="robots.cache_hours">24</span>', '<span data-from="robots.cache_hours">12</span>')
    assert changed != PAGE
    assert _stated(changed) != _expected_numbers()


def _loose_numbers(text: str) -> set[str]:
    """Numbers in the text outside the checked elements, the template and the tags."""
    text = re.sub(r'<span data-from="[^"]*">[^<]*</span>', "", text)
    text = re.sub(r"\{\{.*?\}\}", "", text, flags=re.S)
    text = re.sub(r"<[^>]*>", "", text)
    text = re.sub(r"\b[45]xx\b", "", text)
    return set(re.findall(r"\b\d+\b", text))


def test_no_number_on_the_page_escapes_the_check() -> None:
    assert _loose_numbers(PAGE) <= FIXED_NUMBERS


def test_a_number_written_by_hand_is_caught() -> None:
    assert _loose_numbers(PAGE + "<p>We wait 5 seconds.</p>") - FIXED_NUMBERS == {"5"}


# --- robots.txt -------------------------------------------------------------------------------------------------


def _policy_builders() -> dict[str, bool]:
    """`module:function` of every function in backend/earthx that builds a Policy, and whether it obeys robots.txt
    (the default of Policy, False, where it does not say)."""
    found: dict[str, bool] = {}
    for path in sorted((BACKEND / "earthx").rglob("*.py")):
        module = ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(function):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "Policy"):
                    continue
                name = f"{module}:{function.name}"
                obeys = False
                for keyword in call.keywords:
                    if keyword.arg == "obey_robots":
                        assert isinstance(keyword.value, ast.Constant), name
                        obeys = bool(keyword.value.value)
                found[name] = found.get(name, False) or obeys
    assert not Policy.__dataclass_fields__["obey_robots"].default, "the default this reads into a missing keyword"
    return found


def _named(attribute: str) -> set[str]:
    return {name for value in re.findall(rf'{attribute}="([^"]+)"', PAGE) for name in value.split()}


def test_every_way_we_fetch_is_on_the_page_with_its_robots_txt() -> None:
    """A step that builds a Policy and is not on the page, or is on it under the wrong heading, fails here."""
    found = {name: obeys for name, obeys in _policy_builders().items() if name not in NOT_ON_THE_PAGE}
    assert set(NOT_ON_THE_PAGE) <= set(_policy_builders())
    assert _named("data-robots") == {name for name, obeys in found.items() if obeys}
    assert _named("data-no-robots") == {name for name, obeys in found.items() if not obeys}
