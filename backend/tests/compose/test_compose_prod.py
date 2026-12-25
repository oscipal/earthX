"""compose.prod.yaml turns the topology of docker-compose.yml into the one of the server (M6-03, adr/0042 §6.1).

Read as YAML; Docker never runs in the CI's test jobs (adr/0002 §1). The overlay uses Compose's merge tags `!reset`
and `!override`, which the loader below keeps as markers, and YAML merge keys, which PyYAML resolves.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from earthx.readers.key_limits import keyed_instances

REPO = Path(__file__).resolve().parents[3]
BASE_TEXT = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
PROD_TEXT = (REPO / "compose.prod.yaml").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Reset:
    """`!reset`: the base value is dropped; for a whole service, the service is."""

    value: Any


@dataclass(frozen=True)
class Override:
    """`!override`: the value replaces the base value instead of being merged into it."""

    value: Any


class _Loader(yaml.SafeLoader):
    pass


def _tagged(kind: type) -> Any:
    def construct(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
        if isinstance(node, yaml.MappingNode):
            return kind(loader.construct_mapping(node, deep=True))
        if isinstance(node, yaml.SequenceNode):
            return kind(loader.construct_sequence(node, deep=True))
        return kind(loader.construct_scalar(node) or None)

    return construct


_Loader.add_constructor("!reset", _tagged(Reset))
_Loader.add_constructor("!override", _tagged(Override))

BASE = yaml.safe_load(BASE_TEXT)["services"]
PROD_FILE = yaml.load(PROD_TEXT, Loader=_Loader)
PROD = PROD_FILE["services"]

# Services of docker-compose.yml that need no entry here, each with its reason. None today: every service is built from
# the checkout, so each needs at least its image by digest.
WITHOUT_ENTRY: dict[str, str] = {}

# Services of this overlay that docker-compose.yml does not have: the proxy of M6-04, the one with ports
# (backend/tests/compose/test_proxy.py), and Keycloak of M6-17a (tests below).
OWN_SERVICES: frozenset[str] = frozenset({"proxy", "auth"})

# Garage is the local store only (adr/0012 K7, adr/0042 §9.1).
REMOVED = {"objectstore", "objectstore-secrets", "objectstore-init"}

# A service without an entry fails the first test below only, not every test that looks at entries.
KEPT = sorted(name for name in BASE if name in PROD and name not in REMOVED)

# The image variable for each build of docker-compose.yml: (context, target) -> variable.
IMAGE_VARIABLES = {
    ("./compose/postgres", None): "EARTHX_IMAGE_POSTGRES",
    ("./backend", "app"): "EARTHX_IMAGE_APP",
    ("./backend", "search"): "EARTHX_IMAGE_SEARCH",
    ("./backend", "worker"): "EARTHX_IMAGE_WORKER",
}

S3_SERVICES = {"api": "s3-api", "tiler": "s3-tiler", "worker": "s3-jobs"}
S3_ENDPOINT = "https://fsn1.your-objectstorage.com"

# AX42-1: 64 GB, 16 threads (adr/0042 §4.2). The long-running services, the proxy and the largest one-off step leave
# this much for the system and the page cache outside the containers. 8 GB until Keycloak's 2 GB came (adr/0043 §4.7
# point 5: the sum of the limits rises from about 50 to 52 GB), which leave 7.5.
HOST_MEMORY = 64 * 2**30
HOST_RESERVE = 7 * 2**30
HOST_THREADS = 16

INTERPOLATION = re.compile(r"\$\{([^}]*)\}")
REQUIRED = re.compile(r"^[A-Z][A-Z0-9_]*:\?.+$")
SECRET_NAME = re.compile(r"(KEY|SECRET|PASSWORD|TOKEN)", re.IGNORECASE)


def _plain(value: Any) -> Any:
    return value.value if isinstance(value, (Reset, Override)) else value


def _environment(name: str) -> dict[str, Any]:
    """The environment after the merge; a variable set to `!reset` in the overlay is gone."""
    base = dict(BASE[name].get("environment") or {})
    prod = _plain(PROD[name].get("environment")) or {}
    merged = dict(prod) if isinstance(PROD[name].get("environment"), (Reset, Override)) else {**base, **prod}
    return {key: value for key, value in merged.items() if not isinstance(value, Reset)}


def _secret_targets(name: str) -> dict[str, str]:
    return {entry["source"]: entry["target"] for entry in PROD[name].get("secrets") or []}


def _effective(name: str, key: str, default: Any = None) -> Any:
    """The value of ``key`` after the merge, for keys that replace rather than merge (and for `!reset`)."""
    if key in PROD[name]:
        return _plain(PROD[name][key])
    return BASE[name].get(key, default)


def _bytes(size: str) -> int:
    number, unit = re.fullmatch(r"(\d+)([kmg]?)b?", str(size).lower()).groups()
    return int(number) * {"": 1, "k": 2**10, "m": 2**20, "g": 2**30}[unit]


def _limits(name: str) -> dict[str, Any]:
    return PROD[name]["deploy"]["resources"]["limits"]


def _postgres_settings() -> dict[str, str]:
    command = [str(part) for part in PROD["postgres"]["command"]]
    assert command[0] == "postgres"
    pairs = command[1:]
    assert pairs[::2] == ["-c"] * (len(pairs) // 2)
    return dict(setting.split("=", 1) for setting in pairs[1::2])


def test_the_project_name_is_fixed_on_the_server_only() -> None:
    """H1 = 1: every checkout on the server speaks to the same project and its volumes; locally the folder names it."""
    assert PROD_FILE["name"] == "earthx"
    assert "name" not in yaml.safe_load(BASE_TEXT)


def test_every_service_of_the_base_has_an_entry_or_a_reason() -> None:
    missing = sorted(set(BASE) - set(PROD) - set(WITHOUT_ENTRY))
    assert not missing, f"services of docker-compose.yml without an entry in compose.prod.yaml: {missing}"
    assert all(reason.strip() for reason in WITHOUT_ENTRY.values())
    assert not set(WITHOUT_ENTRY) & set(PROD), "a service with an entry needs no reason"


def test_it_adds_no_service_the_base_does_not_have() -> None:
    """A misspelt name would be a new half service, not an override."""
    assert set(PROD) - set(BASE) == set(OWN_SERVICES)


def test_garage_is_gone_and_nothing_waits_for_it() -> None:
    assert {name for name, entry in PROD.items() if isinstance(entry, Reset)} == REMOVED
    for name in KEPT:
        depends = _effective(name, "depends_on", {}) or {}
        assert not set(depends) & REMOVED, f"{name} still waits for {set(depends) & REMOVED}"
        volumes = [str(v) for v in _effective(name, "volumes", []) or []]
        assert not [v for v in volumes if v.startswith("objectstore-")], name


@pytest.mark.parametrize("name", KEPT)
def test_each_service_runs_its_image_by_digest_instead_of_a_build(name: str) -> None:
    build = BASE[name]["build"]
    variable = IMAGE_VARIABLES[(build["context"], build.get("target"))]
    assert isinstance(PROD[name].get("build"), Reset), f"{name} would still build on the server"
    assert re.fullmatch(rf"\$\{{{variable}:\?[^}}]+\}}", PROD[name]["image"]), name


@pytest.mark.parametrize("name", KEPT)
def test_no_service_publishes_a_port(name: str) -> None:
    assert not _effective(name, "ports", []), name
    assert _effective(name, "network_mode") in (None, "none"), name


@pytest.mark.parametrize("name", KEPT)
def test_each_service_has_limits_and_logs_into_the_journal(name: str) -> None:
    limits = _limits(name)
    assert 0 < _bytes(limits["memory"]) <= HOST_MEMORY
    assert 0 < float(limits["cpus"]) <= HOST_THREADS
    # M6-09 (P7 = 1): the journal keeps 14 days and at most 4 GiB (deploy/monitoring/journald.conf).
    assert PROD[name]["logging"] == {"driver": "journald", "options": {"tag": "{{.Name}}"}}


def test_the_limits_fit_the_server() -> None:
    long_running = [name for name in KEPT if "healthcheck" in BASE[name]]
    one_off = [name for name in KEPT if name not in long_running]
    total = sum(_bytes(_limits(name)["memory"]) for name in [*long_running, *OWN_SERVICES])
    total += max(_bytes(_limits(name)["memory"]) for name in one_off)
    assert total <= HOST_MEMORY - HOST_RESERVE, f"{total / 2**30:.0f} GB of limits on a 64 GB server"


def test_the_worker_has_one_memory_limit_on_the_server() -> None:
    """Compose refuses `mem_limit` next to a different `deploy.resources.limits.memory` (A4 F2 in the base)."""
    assert "mem_limit" in BASE["worker"] and "memswap_limit" in BASE["worker"]
    for key in ("mem_limit", "memswap_limit"):
        assert isinstance(PROD["worker"].get(key), Reset), key
    assert _bytes(_limits("worker")["memory"]) == 8 * 2**30
    for name in KEPT:
        if name != "worker":
            assert "mem_limit" not in BASE[name] or isinstance(PROD[name].get("mem_limit"), Reset), name


@pytest.mark.parametrize("name", KEPT)
def test_only_the_long_running_services_restart(name: str) -> None:
    """A one-shot step with a restart policy would run again and again; the long-running ones have a healthcheck."""
    restart = _effective(name, "restart")
    if "healthcheck" in BASE[name]:
        assert restart == "unless-stopped", name
    else:
        assert restart in (None, "no"), name


@pytest.mark.parametrize("name", KEPT)
def test_the_instance_settings_of_the_server(name: str) -> None:
    base, env = BASE[name].get("environment") or {}, _environment(name)
    if "EARTHX_PROFILE" in base:
        assert env["EARTHX_PROFILE"] == "cloud", name
    if "EARTHX_HARVESTER_SCHEDULE" in base:
        assert env["EARTHX_HARVESTER_SCHEDULE"] == "on", name


def test_the_schedule_runs_only_in_the_harvester() -> None:
    assert [name for name in KEPT if "EARTHX_HARVESTER_SCHEDULE" in _environment(name)] == ["harvester"]


#: M6-16 E2 (L9 = 1): the services that fetch for no one and so log the paths of their requests: the harvester and the
#: steps of a harvest run that ask sources. Every other service logs an HMAC of the path (earthx.gateway.day_key).
PATHS_LOGGED = {
    "harvester",
    "harvest",
    "harvest-tick",
    "harvest-linkcheck",
    "harvest-display",
    "harvest-propose",
    "harvest-registers",
}


def test_only_the_harvest_logs_the_paths_of_the_gateway_on_the_server() -> None:
    on = {name for name in KEPT if _environment(name).get("EARTHX_GATEWAY_LOG_PATHS") == "on"}
    assert PATHS_LOGGED <= on
    harvest_steps = {name for name in KEPT if name.startswith("harvest")}
    assert on <= harvest_steps, "api, tiler, worker and the tools log an HMAC of the path (M6-16 L9 = 1)"
    assert not {"api", "tiler", "worker"} & on
    for name in KEPT:
        assert _environment(name).get("EARTHX_GATEWAY_LOG_PATHS") in (None, "on"), name


def test_only_the_harvest_logs_the_paths_of_the_gateway_on_a_laptop() -> None:
    on = {name for name, service in BASE.items() if (service.get("environment") or {}).get("EARTHX_GATEWAY_LOG_PATHS")}
    assert on == PATHS_LOGGED
    assert all(BASE[name]["environment"]["EARTHX_GATEWAY_LOG_PATHS"] == "on" for name in on)


def test_postgres_is_set_for_64_gb_and_checks_its_pages() -> None:
    settings = _postgres_settings()
    shared_buffers, cache = _bytes(settings["shared_buffers"]), _bytes(settings["effective_cache_size"])
    maintenance, work = _bytes(settings["maintenance_work_mem"]), _bytes(settings["work_mem"])
    limit = _bytes(_limits("postgres")["memory"])
    assert 8 * 2**30 <= shared_buffers <= 16 * 2**30, "M6 plan §3: 8-16 GB of shared buffers"
    assert shared_buffers < cache <= limit
    assert maintenance >= 2**30, "the HNSW graph of 10^6 rows (1.1 GB) must fit (M5-41)"
    assert _bytes(PROD["postgres"]["shm_size"]) > maintenance, "a parallel HNSW build takes it from /dev/shm"
    assert 16 * 2**20 <= work <= 256 * 2**20
    assert shared_buffers + maintenance + HOST_THREADS * work < limit
    assert _environment("postgres")["POSTGRES_INITDB_ARGS"] == "--data-checksums"


def test_the_checksums_stay_out_of_the_base_file() -> None:
    """G3 = 1 (adr/0042 §13a): local runs and CI keep a cluster without checksums."""
    assert "POSTGRES_INITDB_ARGS" not in BASE_TEXT


@pytest.mark.parametrize("name", sorted(S3_SERVICES))
def test_the_store_is_the_providers_with_a_key_file_per_process(name: str) -> None:
    env = _environment(name)
    assert env["S3_ENDPOINT"] == env["S3_PUBLIC_ENDPOINT"] == S3_ENDPOINT
    assert env["S3_REGION"] == "fsn1"
    assert re.fullmatch(r"\$\{S3_BUCKET:\?[^}]+\}", env["S3_BUCKET"])
    assert "S3_ACCESS_KEY" not in env and "S3_SECRET_KEY" not in env
    assert [str(volume) for volume in _plain(PROD[name]["volumes"]) or []] == KEY_SOCKET_MOUNTS.get(name, [])
    assert isinstance(PROD[name]["volumes"], Override if name in KEY_SOCKET_MOUNTS else Reset)
    own = S3_SERVICES[name]
    targets = {source: target for source, target in _secret_targets(name).items() if source.startswith("s3-")}
    assert targets == {
        f"{own}-access-key": env["S3_ACCESS_KEY_FILE"],
        f"{own}-secret-key": env["S3_SECRET_KEY_FILE"],
    }


# M5-48 (KLAERUNGEN B8, Nachtrag Otto 23.12.2026): the one volume of the socket of api that opens the key of a run.
KEY_SOCKET_DIR = "/run/earthx/keys"
KEY_SOCKET_MOUNTS = {"api": [f"key-socket:{KEY_SOCKET_DIR}"], "worker": [f"key-socket:{KEY_SOCKET_DIR}"]}


def _mounts(name: str) -> list[str]:
    return [str(volume) for volume in _effective(name, "volumes", []) or []]


def test_the_socket_of_the_keys_is_mounted_by_api_and_worker_alone_on_the_server() -> None:
    holders = sorted(name for name in KEPT if any("key-socket" in mount for mount in _mounts(name)))
    assert holders == ["api", "worker"]
    for name in KEPT:
        directory = _environment(name).get("EARTHX_KEY_SOCKET_DIR")
        assert directory == (KEY_SOCKET_DIR if name in KEY_SOCKET_MOUNTS else None), name
    assert "key-socket" not in (PROD_FILE.get("volumes") or {}), "the base names the volume, the overlay keeps it"


def test_the_socket_of_the_keys_is_mounted_by_api_and_worker_alone_locally() -> None:
    holders = sorted(name for name in BASE if any("key-socket" in str(m) for m in BASE[name].get("volumes") or []))
    assert holders == ["api", "worker"]
    for name in holders:
        assert f"key-socket:{KEY_SOCKET_DIR}" in BASE[name]["volumes"]
        assert BASE[name]["environment"]["EARTHX_KEY_SOCKET_DIR"] == KEY_SOCKET_DIR
    assert "key-socket" in yaml.safe_load(BASE_TEXT)["volumes"]


def test_the_image_makes_the_mount_point_of_the_socket_open_to_owner_and_group_alone() -> None:
    """A new volume takes the owner and mode of its mount point in the image: 0770 from the first start on (§2.1)."""
    dockerfile = (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")
    app = dockerfile[dockerfile.index(" AS app") : dockerfile.index(" AS model-files")]
    assert f"RUN mkdir -p -m 0770 {KEY_SOCKET_DIR}\n" in app


def test_no_other_service_gets_a_store_key() -> None:
    holders = sorted(name for name in KEPT if any(source.startswith("s3-") for source in _secret_targets(name)))
    assert holders == sorted(S3_SERVICES)


# M6-06 (H3 = 1): every service of the base that connects to Postgres; none of them gets the password as a variable.
DB_SERVICES = sorted(name for name in KEPT if "PGPASSWORD" in (BASE[name].get("environment") or {}))


def test_the_services_with_a_database_are_known() -> None:
    """A new service of the base with PGPASSWORD lands in DB_SERVICES and in the tests below by itself."""
    assert {"api", "tiler", "worker", "harvester", "pgstac-migrate", "catalog-load"} <= set(DB_SERVICES)
    assert "postgres" not in DB_SERVICES


@pytest.mark.parametrize("name", DB_SERVICES)
def test_the_password_of_postgres_comes_from_a_file(name: str) -> None:
    env = _environment(name)
    assert "PGPASSWORD" not in env, f"{name}: the password would be in docker inspect (adr/0042 §6.3)"
    assert isinstance((PROD[name].get("environment") or {}).get("PGPASSWORD"), Reset), name
    assert env["PGPASSFILE"] == "/run/secrets/pgpass"
    assert _secret_targets(name).get("pgpass") == env["PGPASSFILE"], name


def test_only_the_services_with_a_database_get_its_password() -> None:
    holders = sorted(name for name in KEPT if "pgpass" in _secret_targets(name))
    assert holders == DB_SERVICES
    assert [name for name in KEPT if "postgres-password" in _secret_targets(name)] == ["postgres"]


def test_postgres_creates_its_cluster_with_the_password_from_a_file() -> None:
    env = _environment("postgres")
    assert "POSTGRES_PASSWORD" not in env, "the image refuses POSTGRES_PASSWORD next to POSTGRES_PASSWORD_FILE"
    assert env["POSTGRES_PASSWORD_FILE"] == _secret_targets("postgres")["postgres-password"]


def test_every_reader_of_the_password_file_runs_as_root() -> None:
    """One pgpass file with mode 0600 serves all readers only while they share a user (plan M6-06 §2.1).

    The services run the stages `app` and `search` of backend/Dockerfile, which set no USER, and nothing here changes
    the user or drops the capability that lets root read a file of `earthx`. Should one of them ever run as another
    user, it needs a copy of the file owned by that user, and deploy/check-secrets.sh a line for it.
    """
    dockerfile = (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")
    stages = re.split(r"^FROM ", dockerfile, flags=re.M)[1:]
    for stage in stages:
        name = stage.split("\n", 1)[0].split(" AS ")[-1].strip()
        if name in ("app", "search"):
            assert not re.search(r"^USER ", stage, re.M), f"stage {name} sets a USER"
    assert re.search(r"^FROM app AS search$", dockerfile, re.M)
    for name in [*DB_SERVICES, "postgres"]:
        for key in ("user", "cap_drop", "userns_mode"):
            assert _effective(name, key) is None, f"{name}: {key}"


def test_the_key_files_lie_outside_the_checkout() -> None:
    secrets = PROD_FILE["secrets"]
    keys = {f"{own}-{part}" for own in S3_SERVICES.values() for part in ("access-key", "secret-key")}
    assert set(secrets) == keys | {"proxy-basic-auth", "postgres-password", "pgpass", "geocode-cache-key", *AUTH_SECRETS,
                            *IDENTITY_SECRETS, "identity-db-password", *WAL_SECRETS}
    for name, entry in secrets.items():
        assert set(entry) == {"file"}, f"{name}: only a file, never an inline value"
        assert re.fullmatch(r"\$\{EARTHX_SECRETS_DIR:\?[^}]+\}/[a-z0-9-]+/[a-z0-9_]+", entry["file"]), name


def test_it_names_no_value_of_a_secret() -> None:
    for name in KEPT:
        for variable, value in (_plain(PROD[name].get("environment")) or {}).items():
            if SECRET_NAME.search(variable) and not variable.endswith("_FILE") and not isinstance(value, Reset):
                pytest.fail(f"{name}: {variable} is set in compose.prod.yaml; it belongs in a file (adr/0042 §6.3)")


# The variables with a default: the release's commit in the User-Agent, `dev` where no release set it (M6-11 Q2), and
# the settings of the accounts (M6-17b §3.5), whose defaults are the state before them: `locked`, no lists, no mail; and
# the run of the harvest (M6-30 §2.9), which only harvest-cycle.sh sets: without it, a step's run is its process; and
# the version of the terms of use (M6-18 §2.7), empty until M6-12 part B brings their text; and the crawler tokens
# fetched under before (M6-32), empty until the first switch on the server; and the WAL archive (M6-23, W10 = 1), off
# until the go-live, with its bucket and region needed only when on.
DEFAULTED = {
    "EARTHX_RELEASE_COMMIT:-dev",
    "EARTHX_ACCESS:-locked",
    "EARTHX_SIGNUP:-",
    "EARTHX_TERMS_VERSION:-",
    "EARTHX_ACCOUNTS:-",
    "EARTHX_OPERATORS:-",
    "EARTHX_SMTP_HOST:-",
    "EARTHX_MAIL_FROM:-",
    "EARTHX_IDENTITY_SMTP_USER:-",
    "EARTHX_HARVEST_RUN:-",
    "EARTHX_CRAWLER_AGENT_FORMER:-",
    "EARTHX_WAL_ARCHIVE:-off",
    "EARTHX_WAL_BUCKET:-",
    "EARTHX_BACKUP_REGION:-",
}


def test_every_variable_it_reads_is_required() -> None:
    """No default: an unset value stops the command instead of falling back to a local build, Garage or a guess."""
    found = INTERPOLATION.findall(PROD_TEXT)
    assert found
    assert [term for term in found if not REQUIRED.match(term) and term not in DEFAULTED] == []
    assert DEFAULTED <= set(found)


# --- the check of this overlay in the CI (M6-07, job compose-topology) ------------------------------------------

CI = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def _ci_config_script() -> str:
    """The script of the CI step that runs `docker compose … compose.prod.yaml config`."""
    scripts = [
        step["run"]
        for step in CI["jobs"]["compose-topology"]["steps"]
        if "compose.prod.yaml config" in step.get("run", "")
    ]
    assert len(scripts) == 1, "one step resolves the overlay"
    return scripts[0]


def _placeholders(script: str) -> set[str]:
    """The variables the script sets for the compose command: `NAME=value` before it, upper case."""
    before = script[: script.index("docker compose -f docker-compose.yml -f compose.prod.yaml config")]
    return set(re.findall(r"(?:^|\s)([A-Z][A-Z0-9_]*)=", before))


def _required() -> set[str]:
    return {term.split(":?")[0] for term in INTERPOLATION.findall(PROD_TEXT) if REQUIRED.match(term)}


def test_the_ci_gives_every_required_variable_a_placeholder() -> None:
    """An unset `${X:?…}` stops `compose config` in the job compose-topology; a new one fails here before the push."""
    missing = _required() - _placeholders(_ci_config_script())
    assert not missing, f"add placeholders in .github/workflows/ci.yml, job compose-topology: {sorted(missing)}"


def test_the_ci_sets_no_variable_the_overlay_does_not_read() -> None:
    read = {term.split(":")[0] for term in INTERPOLATION.findall(PROD_TEXT)}
    assert _placeholders(_ci_config_script()) <= read


def test_a_placeholder_taken_out_is_caught() -> None:
    script = _ci_config_script().replace("EARTHX_SERVER_NAME=srv.ci.invalid ", "")
    assert script != _ci_config_script()
    assert _required() - _placeholders(script) == {"EARTHX_SERVER_NAME"}


def test_the_token_placeholder_taken_out_is_caught() -> None:
    script = _ci_config_script().replace("EARTHX_CRAWLER_AGENT=ci ", "")
    assert script != _ci_config_script()
    assert _required() - _placeholders(script) == {"EARTHX_CRAWLER_AGENT"}


# --- outbound requests (M6-11, docs/plans/m6/m6-11-ausgehende-ip.md) --------------------------------------------

BACKEND = REPO / "backend"


def _modules_sharing_in_process() -> set[str]:
    """The modules whose process reads EARTHX_SOURCE_INSTANCES to take its share of each cap per host (M5-36 §5.1)."""
    found = set()
    for path in sorted((BACKEND / "earthx").rglob("*.py")):
        if path.name == "__init__.py" or path.parent.name == "gateway":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "source_instances_from_env"
        ]
        if calls:
            found.add(".".join(path.relative_to(BACKEND).with_suffix("").parts))
    return found


def _command(name: str) -> list[str]:
    command = _effective(name, "command") if name in BASE else PROD[name].get("command")
    return [str(part) for part in command or []]


def _sharing_services() -> dict[str, int]:
    """The services that run one of those modules, each with its number of containers."""
    modules = _modules_sharing_in_process()
    services = {}
    for name in sorted((set(BASE) | set(PROD)) - REMOVED):
        if any(part.split(":")[0] in modules for part in _command(name)):
            deploy = (PROD.get(name) or {}).get("deploy") or BASE.get(name, {}).get("deploy") or {}
            services[name] = int(deploy.get("replicas", 1))
    return services


def test_the_processes_that_share_a_cap_in_process_are_known() -> None:
    assert _modules_sharing_in_process() == {"earthx.api.main", "earthx.api.tiler"}
    assert set(_sharing_services()) == {"api", "tiler"}


def _expected_instances(name: str) -> str | None:
    """EARTHX_SOURCE_INSTANCES a service must have: the number of containers that share a cap in-process, or none."""
    sharing = _sharing_services()
    return str(sum(sharing.values())) if name in sharing else None


@pytest.mark.parametrize("name", sorted((set(BASE) | set(PROD)) - REMOVED))
def test_every_sharing_service_counts_all_of_them(name: str) -> None:
    """M6-11 Q9: EARTHX_SOURCE_INSTANCES is the number of containers that share each cap inside their process, the
    same in each of them; with 1 in both api and tiler the two together took twice a host's cap."""
    environment = _environment(name) if name in BASE else PROD[name].get("environment") or {}
    assert environment.get("EARTHX_SOURCE_INSTANCES") == _expected_instances(name), name


def test_the_processes_of_keyed_tiles_are_the_one_api_its_default_counts() -> None:
    """M5-47 plan §3.7: /keyed/ runs in api only (H6), and each of its processes takes its share of the connections per
    key. Its default (1) is the one container of api with one process; a second one needs EARTHX_KEYED_INSTANCES, which
    then goes in a file like every name with KEY (``test_it_names_no_value_of_a_secret``). No service sets it today."""
    assert "--workers" not in _command("api")
    assert _sharing_services()["api"] == keyed_instances({}) == 1
    for name in sorted((set(BASE) | set(PROD)) - REMOVED):
        environment = _environment(name) if name in BASE else PROD[name].get("environment") or {}
        assert "EARTHX_KEYED_INSTANCES" not in environment, name


def test_one_instance_each_was_the_old_mistake() -> None:
    assert _expected_instances("api") == _expected_instances("tiler") != "1"
    assert _expected_instances("worker") is None


def test_no_host_whose_cap_is_below_the_sharers_is_in_their_reach() -> None:
    """With N processes sharing in-process, a cap below N would be read with one place in each, N together. Today only
    harvest sources have such a cap (GeoSphere, 1): none of them is in the allowlist of api and tiler."""
    from earthx.api.dependencies import policy_from_registry
    from earthx.catalog.datasets import registry

    sharers = int(_expected_instances("api") or 1)
    entries = registry()
    low = {host for host, limit in entries.host_limits.items() if limit.connections < sharers}
    assert low, "nothing to check: drop this test or raise its bar"
    assert low.isdisjoint(policy_from_registry(entries, instances=sharers).allowed_hosts)


def _callers_of(function: str) -> set[str]:
    found = set()
    for path in sorted((BACKEND / "earthx").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(isinstance(n, ast.Call) and getattr(n.func, "id", None) == function for n in ast.walk(tree)):
            found.add(".".join(path.relative_to(BACKEND).with_suffix("").parts))
    return found


def test_only_api_reaches_the_geocoder() -> None:
    """Nominatim allows one request per second for the whole application. Only api builds the geocoder, and every
    request first reserves its second in Postgres, shared by all api processes (adapters.nominatim,
    catalog.geocode_cache; tests/integration/test_geocode_cache.py)."""
    assert _callers_of("build_geocoder") == {"earthx.api.main"}
    readers = {name for name in KEPT if "EARTHX_GEOCODER_URL" in _environment(name)}
    assert all("EARTHX_GEOCODER_URL" not in (PROD[name].get("environment") or {}) for name in OWN_SERVICES)
    assert readers == {"api"}



USER_AGENT = re.compile(
    r"\$\{EARTHX_CRAWLER_AGENT:\?[^}]+\}/\$\{EARTHX_RELEASE_COMMIT:-dev\} \(\+https://\$\{EARTHX_DOMAIN:\?[^}]+\}/about/crawler\)"
)


def _interpolate(value: str, values: dict[str, str]) -> str:
    """Compose's interpolation for `${X:?…}` and `${X:-default}`, as far as this file uses it."""

    def one(match: re.Match[str]) -> str:
        name, sep, rest = re.fullmatch(r"([A-Z0-9_]+)(:[?-])?(.*)", match[1], re.S).groups()
        if values.get(name):
            return values[name]
        assert sep == ":-", f"{name} is required"
        return rest

    return INTERPOLATION.sub(one, value)


@pytest.mark.parametrize("name", KEPT)
def test_every_service_that_reads_the_user_agent_gets_the_platforms(name: str) -> None:
    """The gateway sends EARTHX_USER_AGENT on every request; without a value in the overlay a service of the server
    would go out with the local default of the gateway."""
    if "EARTHX_USER_AGENT" not in (BASE[name].get("environment") or {}):
        return
    assert USER_AGENT.fullmatch(str(_environment(name).get("EARTHX_USER_AGENT"))), name


@pytest.mark.parametrize("name", KEPT)
def test_every_service_with_the_user_agent_gets_the_former_tokens_optional(name: str) -> None:
    """M6-32: the gateway reads EARTHX_CRAWLER_AGENT_FORMER wherever it sends the User-Agent; the list is optional, so it
    is no required value of the overlay and needs no placeholder in ci.yml."""
    base = BASE[name].get("environment") or {}
    assert ("EARTHX_USER_AGENT" in base) == ("EARTHX_CRAWLER_AGENT_FORMER" in base), name
    if "EARTHX_USER_AGENT" not in base:
        return
    assert base["EARTHX_CRAWLER_AGENT_FORMER"] == "${EARTHX_CRAWLER_AGENT_FORMER:-}", name
    assert _environment(name)["EARTHX_CRAWLER_AGENT_FORMER"] == "${EARTHX_CRAWLER_AGENT_FORMER:-}", name
    assert "EARTHX_CRAWLER_AGENT_FORMER" not in _required()


def test_the_proxy_gets_the_former_tokens_for_the_page() -> None:
    assert PROD["proxy"]["environment"]["EARTHX_CRAWLER_AGENT_FORMER"] == "${EARTHX_CRAWLER_AGENT_FORMER:-}"


def test_the_user_agent_passes_the_gateways_check_and_names_its_token() -> None:
    from earthx.gateway.policy import check_user_agent, product_token

    template = _environment("api")["EARTHX_USER_AGENT"]
    domain = "a-rather-long-name-of-a-platform.example.org"
    for commit in ("f" * 40, None):
        values = {"EARTHX_PUBLIC_NAME": "Probe.Name", "EARTHX_CRAWLER_AGENT": "Probe", "EARTHX_DOMAIN": domain}
        if commit:
            values["EARTHX_RELEASE_COMMIT"] = commit
        agent = _interpolate(template, values)
        assert agent == f"Probe/{commit or 'dev'} (+https://{domain}/about/crawler)"
        assert check_user_agent(agent) == agent
        assert product_token(agent) == "Probe"


# RFC 9309 §2.2.1: `identifier = 1*(%x2D / %x41-5A / %x5F / %x61-7A)`, the characters a robots.txt group may name.
ROBOTS_IDENTIFIER = re.compile(r"[A-Za-z_-]+")


def test_the_display_name_never_reaches_the_user_agent() -> None:
    """A display name with a dot is no token of robots.txt; only EARTHX_CRAWLER_AGENT starts the User-Agent."""
    from earthx.gateway.policy import product_token

    template = _environment("api")["EARTHX_USER_AGENT"]
    assert "EARTHX_PUBLIC_NAME" not in template
    values = {"EARTHX_PUBLIC_NAME": "Some.Display-Name", "EARTHX_CRAWLER_AGENT": "SomeCrawler", "EARTHX_DOMAIN": "x.invalid"}
    agent = _interpolate(template, values)
    assert "Display" not in agent and "." not in agent.split("/", 1)[0]
    assert ROBOTS_IDENTIFIER.fullmatch(product_token(agent))
    assert agent.startswith("SomeCrawler/dev ")


def test_the_token_is_required_apart_from_the_display_name() -> None:
    assert {"EARTHX_PUBLIC_NAME", "EARTHX_CRAWLER_AGENT"} <= _required()
    with pytest.raises(AssertionError, match="EARTHX_CRAWLER_AGENT is required"):
        _interpolate(_environment("api")["EARTHX_USER_AGENT"], {"EARTHX_PUBLIC_NAME": "Name", "EARTHX_DOMAIN": "x.invalid"})


@pytest.mark.parametrize("name", ["api", "tiler", "worker"])
def test_the_services_that_write_texts_for_users_get_the_display_name(name: str) -> None:
    """The title of a dataset's page, BANDS.txt and the methods text name the platform (M6, public name)."""
    assert _environment(name)["EARTHX_PUBLIC_NAME"] == "${EARTHX_PUBLIC_NAME:?the display name of the platform (M6-11)}"


def test_the_proxy_gets_the_name_and_the_token() -> None:
    assert {"EARTHX_PUBLIC_NAME", "EARTHX_CRAWLER_AGENT"} <= set(PROD["proxy"]["environment"])


def test_the_placeholder_of_the_token_in_the_ci_is_one_robots_txt_names() -> None:
    placeholder = re.search(r"(?:^|\s)EARTHX_CRAWLER_AGENT=(\S+)", _ci_config_script(), re.M)
    assert placeholder and ROBOTS_IDENTIFIER.fullmatch(placeholder[1])


def _bypasses_the_egress_block(mode: str | None) -> bool:
    """True for a network mode outside Docker's bridges: the host's network or another container's."""
    return mode not in (None, "none")


@pytest.mark.parametrize("name", sorted((set(BASE) | set(PROD)) - REMOVED))
def test_every_service_leaves_through_a_bridge_the_egress_block_covers(name: str) -> None:
    """deploy/firewall/docker-user.sh blocks private networks for packets from docker0 and br-+ (M6-05 §3.4). A service
    on the host's network, in another container's or on a bridge with a name of its own would bypass it."""
    mode = _effective(name, "network_mode") if name in BASE else PROD[name].get("network_mode")
    assert not _bypasses_the_egress_block(mode), f"{name}: network_mode {mode}"


@pytest.mark.parametrize("mode", ["host", "service:api", "container:abc"])
def test_a_mode_outside_the_bridges_is_caught(mode: str) -> None:
    assert _bypasses_the_egress_block(mode)


# The bridges with a name of their own: Keycloak's way out, which deploy/firewall/docker-user.sh lets out only to the
# SMTP relay (M6-17a, KLAERUNGEN B8 I13), and the way out of postgres, only to the S3 endpoint of the backup (M6-23,
# I16). They start with `br-`, so the general rules for `br-+` hold for them too.
NAMED_BRIDGES = {"auth-out": "br-earthx-kc", "backup-out": "br-earthx-bk"}


def _named_bridges(networks: dict[str, Any]) -> dict[str, str]:
    found = {}
    for name, network in networks.items():
        options = (_plain(network) or {}).get("driver_opts") or {}
        if "com.docker.network.bridge.name" in options:
            found[name] = options["com.docker.network.bridge.name"]
    return found


def test_every_network_is_a_plain_bridge() -> None:
    networks = {**(yaml.safe_load(BASE_TEXT).get("networks") or {}), **(PROD_FILE.get("networks") or {})}
    assert "edge" in networks
    for name, network in networks.items():
        network = _plain(network) or {}
        assert network.get("driver", "bridge") == "bridge", name
        assert not network.get("external"), name
    assert _named_bridges(networks) == NAMED_BRIDGES
    assert all(bridge.startswith("br-") for bridge in NAMED_BRIDGES.values())


def test_the_firewall_knows_the_named_bridge() -> None:
    script = (REPO / "deploy" / "firewall" / "docker-user.sh").read_text(encoding="utf-8")
    assert f"AUTH_BRIDGE={NAMED_BRIDGES['auth-out']}\n" in script
    assert f"BACKUP_BRIDGE={NAMED_BRIDGES['backup-out']}\n" in script


@pytest.mark.parametrize("bridge", ["earthx-kc", "br-other"])
def test_another_named_bridge_is_caught(bridge: str) -> None:
    networks = {**PROD_FILE["networks"], "auth-out": {"driver_opts": {"com.docker.network.bridge.name": bridge}}}
    assert _named_bridges(networks) != NAMED_BRIDGES


def test_the_markers_keep_unknown_tags_out() -> None:
    with pytest.raises(yaml.constructor.ConstructorError):
        yaml.load("a: !nonsense 1", Loader=_Loader)


def test_the_server_caps_display_files_at_300_gb() -> None:
    """F10 of the A4b plan (Otto, 03.12.2026): the base's 10 GB is the laptop's."""
    assert _environment("worker")["EARTHX_DISPLAY_STORE_CAP_GB"] == "300"


# --- Keycloak (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md §3.1; adr/0043 §4.7) ----------------------------------

AUTH = PROD["auth"]
AUTH_SECRETS = {
    "auth-db-password": "/run/secrets/auth-db-password",
    "auth-admin-password": "/run/secrets/auth-admin-password",
    "auth-smtp-password": "/run/secrets/auth-vault/earthx_smtp__password",
}
KEYCLOAK_IMAGE = re.compile(r"quay\.io/keycloak/keycloak:(\d+\.\d+\.\d+)@sha256:[0-9a-f]{64}")


def _services_on(network: str) -> set[str]:
    return {name for name, entry in PROD.items() if not isinstance(entry, Reset) and network in (entry.get("networks") or {})}


def test_keycloak_runs_the_image_of_its_project_by_tag_and_digest() -> None:
    """K10 = 1: quay.io, where Keycloak publishes it; Dependabot proposes each new version with both (K9)."""
    assert "build" not in AUTH
    assert KEYCLOAK_IMAGE.fullmatch(AUTH["image"]), AUTH["image"]


@pytest.mark.parametrize("image", [
    "quay.io/keycloak/keycloak:26.8.2",
    "docker.io/keycloak/keycloak:26.8.2@sha256:" + "0" * 64,
    "quay.io/keycloak/keycloak:latest@sha256:" + "0" * 64,
])
def test_an_image_without_digest_tag_or_from_elsewhere_is_caught(image: str) -> None:
    assert not KEYCLOAK_IMAGE.fullmatch(image)


def test_keycloak_has_its_limits_logs_restart_and_health_check() -> None:
    assert _limits("auth") == {"memory": "2g", "cpus": "2"}
    assert AUTH["logging"] == {"driver": "journald", "options": {"tag": "{{.Name}}"}}
    assert AUTH["restart"] == "unless-stopped"
    test = " ".join(AUTH["healthcheck"]["test"])
    assert "/dev/tcp/127.0.0.1/9000" in test and "/health/ready" in test
    # The status line, not a word of the body: a body with one check UP and the whole DOWN answers 503.
    assert "' 200 '" in test and "UP" not in test
    assert AUTH["environment"]["KC_CACHE"] == "local", "one node: no cluster port, no cluster addresses in the log"
    assert AUTH["depends_on"] == {"postgres": {"condition": "service_healthy"}}


def test_keycloak_starts_through_the_script_that_hands_it_the_passwords() -> None:
    assert AUTH["entrypoint"] == ["bash", "/earthx/start.sh"]
    assert "./deploy/auth/start.sh:/earthx/start.sh:ro" in AUTH["volumes"]
    assert AUTH["tmpfs"] == ["/run/earthx-kc:mode=0700"]
    # Root reads the files of `earthx` (mode 0600), as every reader of a secret here.
    assert AUTH["user"] == "0"
    assert not {"cap_drop", "userns_mode"} & set(AUTH)


def test_keycloak_gets_its_secrets_as_files_and_no_value_in_the_environment() -> None:
    assert _secret_targets("auth") == AUTH_SECRETS
    env = AUTH["environment"]
    assert not [key for key in env if SECRET_NAME.search(key) and not key.endswith("_FILE")]
    assert env["KC_VAULT"] == "file"
    assert AUTH_SECRETS["auth-smtp-password"].startswith(env["KC_VAULT_DIR"] + "/")
    for source in AUTH_SECRETS:
        assert re.fullmatch(r"\$\{EARTHX_SECRETS_DIR:\?[^}]+\}/auth(-vault)?/[a-z_]+", PROD_FILE["secrets"][source]["file"])


def test_keycloak_lives_under_auth_of_the_public_name_behind_the_proxy() -> None:
    env = AUTH["environment"]
    assert re.fullmatch(r"https://\$\{EARTHX_DOMAIN:\?[^}]+\}/auth", env["KC_HOSTNAME"])
    assert env["KC_HTTP_RELATIVE_PATH"] == "/auth"
    assert env["KC_PROXY_HEADERS"] == "xforwarded"
    assert env["KC_HOSTNAME_ADMIN"] == "http://localhost:18081/auth"
    assert env["KC_DB"] == "postgres" and env["KC_DB_URL_DATABASE"] == env["KC_DB_USERNAME"] == "keycloak"
    assert set(env) >= {"EARTHX_DOMAIN", "EARTHX_PUBLIC_NAME"}, "the placeholders of the realm file"


def test_only_postgres_reads_the_password_of_the_role_besides_keycloak() -> None:
    holders = {name for name, entry in PROD.items() if not isinstance(entry, Reset)
               and "auth-db-password" in {s["source"] for s in entry.get("secrets") or []}}
    assert holders == {"auth", "postgres"}
    assert _secret_targets("postgres")["auth-db-password"] == AUTH_SECRETS["auth-db-password"]
    for secret in ("auth-admin-password", "auth-smtp-password"):
        assert [name for name, entry in PROD.items() if not isinstance(entry, Reset)
                and secret in {s["source"] for s in entry.get("secrets") or []}] == ["auth"]


def test_keycloak_reaches_postgres_and_the_proxy_without_a_way_out_and_leaves_alone() -> None:
    networks = PROD_FILE["networks"]
    assert networks["auth"] == {"internal": True}
    assert _services_on("auth") == {"auth", "postgres", "proxy", "api"}
    assert _services_on("auth-out") == {"auth"}
    assert set(AUTH["networks"]) == {"auth", "auth-out"}
    assert "network_mode" not in AUTH
    # Postgres keeps the default network, where api, tiler, the worker and the harvest reach it; its way out is
    # backup-out alone (M6-23, below).
    assert set(PROD["postgres"]["networks"]) == {"default", "auth", "backup-out"}


def test_the_probe_runs_the_same_keycloak() -> None:
    probe = yaml.safe_load((REPO / "deploy" / "auth" / "compose.probe.yaml").read_text(encoding="utf-8"))
    auth = probe["services"]["auth"]
    assert auth["image"] == AUTH["image"]
    assert auth["healthcheck"]["test"] == AUTH["healthcheck"]["test"]
    differ = {"KC_HOSTNAME", "KC_HOSTNAME_ADMIN", "EARTHX_DOMAIN", "EARTHX_PUBLIC_NAME"}
    same = {k: v for k, v in AUTH["environment"].items() if k not in differ}
    assert {k: v for k, v in auth["environment"].items() if k not in differ} == same


# --- identity in api (M6-17b, docs/plans/m6/m6-17b-konten-backend.md §3.5; adr/0043 §7.1) -------------------------

IDENTITY_SECRETS = {
    "auth-client-secret": "/run/secrets/identity/client_secret",
    "auth-service-secret": "/run/secrets/identity/service_secret",
    "identity-pgpass": "/run/secrets/identity/pgpass",
    "identity-smtp-password": "/run/secrets/identity/smtp_password",
    # M5-45: the instance key of the users' keys (S29), only in api.
    "identity-user-keys": "/run/secrets/identity/user_keys",
}


def _holders(secret: str) -> set[str]:
    return {name for name, entry in PROD.items() if not isinstance(entry, Reset)
            and secret in {s["source"] for s in entry.get("secrets") or []}}


def test_api_gets_the_secrets_of_identity_as_files_where_its_settings_point() -> None:
    targets = _secret_targets("api")
    assert {source: targets[source] for source in IDENTITY_SECRETS} == IDENTITY_SECRETS
    env = _environment("api")
    assert env["EARTHX_IDP_CLIENT_SECRET_FILE"] == IDENTITY_SECRETS["auth-client-secret"]
    assert env["EARTHX_IDP_SERVICE_SECRET_FILE"] == IDENTITY_SECRETS["auth-service-secret"]
    assert env["EARTHX_IDENTITY_PGPASSFILE"] == IDENTITY_SECRETS["identity-pgpass"]
    assert env["EARTHX_IDENTITY_SMTP_PASSWORD_FILE"] == IDENTITY_SECRETS["identity-smtp-password"]
    assert env["EARTHX_USER_KEYS_FILE"] == IDENTITY_SECRETS["identity-user-keys"]
    for source in [*IDENTITY_SECRETS, "identity-db-password"]:
        assert re.fullmatch(r"\$\{EARTHX_SECRETS_DIR:\?[^}]+\}/(auth|identity)/[a-z_]+", PROD_FILE["secrets"][source]["file"])


def test_only_api_reads_the_secrets_of_identity_and_only_postgres_the_password_of_its_role() -> None:
    for source in IDENTITY_SECRETS:
        assert _holders(source) == {"api"}, source
    assert _holders("identity-db-password") == {"postgres"}
    assert _secret_targets("postgres")["identity-db-password"] == "/run/secrets/identity-db-password"


def test_api_calls_keycloak_at_its_internal_address_and_starts_locked() -> None:
    env = _environment("api")
    assert env["EARTHX_IDP_INTERNAL_URL"] == "http://auth:8080/auth"
    assert env["EARTHX_ACCESS"] == "${EARTHX_ACCESS:-locked}"
    assert set(PROD["api"]["networks"]) == {"default", "auth"}


#: M6-31 (F1 = 1): the services the immediate stop of the server ends: the harvester and every step of a harvest run.
#: api, tiler and worker fetch for users and go on.
STOP_MOUNT = "/var/lib/earthx/stopp:/run/earthx-stopp:ro"
STOPPED = PATHS_LOGGED | {"harvest-report", "harvest-grants", "harvest-cycle", "harvest-spellings"}


def test_the_stop_of_the_server_reaches_the_harvest_and_only_the_harvest() -> None:
    with_stop = {name for name in KEPT if "EARTHX_SOURCE_STOP" in _environment(name)}
    assert with_stop == STOPPED
    for name in sorted(with_stop):
        assert _environment(name)["EARTHX_SOURCE_STOP"] == "/run/earthx-stopp/harvest", name
        assert STOP_MOUNT in (_plain(PROD[name].get("volumes")) or []), f"{name}: the folder of the stop, read-only"
    for name in sorted(set(KEPT) - STOPPED):
        assert STOP_MOUNT not in (_plain(PROD[name].get("volumes")) or []), name
    assert not {"api", "tiler", "worker"} & with_stop
    assert not any("EARTHX_SOURCE_STOP" in (service.get("environment") or {}) for service in BASE.values()), (
        "a laptop has no stop"
    )


def _networks_of(name: str) -> set[str]:
    networks = _effective(name, "networks")
    return set(networks or {"default"})


def _ipv6(network: dict[str, Any] | None) -> bool:
    network = network or {}
    subnets = [entry.get("subnet", "") for entry in (network.get("ipam") or {}).get("config") or []]
    return bool(network.get("enable_ipv6")) or any(":" in subnet for subnet in subnets)


def test_no_network_of_a_service_that_fetches_has_ipv6() -> None:
    """M6-31 F4 = 1: the blocked networks are IPv4 only, which holds while no container that fetches has IPv6. The
    proxy alone is on IPv6 (edge), for visitors; it fetches no source. A new IPv6 network, or IPv6 for the default
    network or in the daemon's defaults, turns this red: then EARTHX-NETBLOCK needs ip6tables too."""
    networks = {**(yaml.safe_load(BASE_TEXT).get("networks") or {}), **(PROD_FILE.get("networks") or {})}
    with_ipv6 = {name for name, network in networks.items() if _ipv6(network)}
    assert "default" not in with_ipv6
    for name in KEPT:
        if _networks_of(name) & with_ipv6:
            assert name == "proxy", f"{name} is on an IPv6 network: {sorted(_networks_of(name) & with_ipv6)}"
    daemon = (REPO / "deploy" / "setup.sh").read_text(encoding="utf-8")
    assert "default-network-opts" not in daemon and "fixed-cidr-v6" not in daemon and '"ipv6"' not in daemon


def test_the_ipv6_check_sees_a_new_ipv6_network() -> None:
    assert _ipv6({"enable_ipv6": True})
    assert _ipv6({"ipam": {"config": [{"subnet": "fd00:1::/64"}]}})
    assert not _ipv6({"ipam": {"config": [{"subnet": "172.30.0.0/16"}]}}) and not _ipv6(None)


# --- the WAL archive (M6-23, docs/plans/m6/m6-23-sicherung-wal.md §3, §4.5; KLAERUNGEN B8 I16) ---------------------

POSTGRES = PROD["postgres"]
WAL_SECRETS = {
    "wal-s3-access-key": "/run/secrets/wal/s3_access_key",
    "wal-s3-secret-key": "/run/secrets/wal/s3_secret_key",
    "wal-cipher-pass": "/run/secrets/wal/cipher_pass",
}
WAL_START = REPO / "deploy" / "pgbackrest" / "start.sh"


def _gateways(service_networks: dict[str, Any]) -> set[str]:
    """The networks Docker takes the default route from: those with the highest gw_priority (Docker 28)."""
    priorities = {name: (entry or {}).get("gw_priority", 0) for name, entry in service_networks.items()}
    top = max(priorities.values())
    return {name for name, priority in priorities.items() if priority == top}


def test_backup_out_is_the_only_way_out_of_postgres() -> None:
    """Auflage b) of Otto (18.12.2026): `default` gave postgres a way out before; now the default route goes over
    backup-out, whose bridge the firewall lets out only to the S3 endpoint of the backup."""
    networks = POSTGRES["networks"]
    assert _gateways(networks) == {"backup-out"}
    assert [name for name, entry in networks.items() if "gw_priority" in (entry or {})] == ["backup-out"]
    assert networks["backup-out"]["gw_priority"] > 0
    assert _services_on("backup-out") == {"postgres"}
    backup_out = PROD_FILE["networks"]["backup-out"]
    assert set(backup_out) == {"driver_opts"}, "a plain bridge, not internal, no IPv6"
    assert not _ipv6(backup_out)
    assert PROD_FILE["networks"]["auth"] == {"internal": True}


@pytest.mark.parametrize("networks", [
    {"default": {}, "auth": {}, "backup-out": {}},
    {"default": {"gw_priority": 1}, "auth": {}, "backup-out": {"gw_priority": 1}},
    {"default": {"gw_priority": 2}, "auth": {}, "backup-out": {"gw_priority": 1}},
])
def test_a_postgres_with_another_default_route_is_caught(networks: dict[str, Any]) -> None:
    assert _gateways(networks) != {"backup-out"}


def test_postgres_starts_through_the_start_script_and_archives_after_the_switch() -> None:
    assert POSTGRES["entrypoint"] == ["bash", "/earthx/pgbackrest-start.sh"]
    assert POSTGRES["init"] is True, "an orphan of archive-async must not be reaped by the postmaster"
    volumes = _plain(POSTGRES["volumes"])
    assert "./deploy/pgbackrest/start.sh:/earthx/pgbackrest-start.sh:ro" in volumes
    assert "./deploy/pgbackrest/pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro" in volumes
    assert {"pgbackrest-repo:/var/lib/pgbackrest", "pgbackrest-spool:/var/spool/pgbackrest"} <= set(volumes)
    assert {"pgbackrest-repo", "pgbackrest-spool"} <= set(PROD_FILE["volumes"])
    assert POSTGRES["tmpfs"] == ["/etc/pgbackrest/conf.d:mode=0700"]
    settings = _postgres_settings()
    assert settings["archive_mode"] == "${EARTHX_WAL_ARCHIVE:-off}"
    assert settings["archive_command"] == "pgbackrest --stanza=earthx archive-push %p"
    assert settings["archive_timeout"] == "60"
    assert settings["wal_compression"] == "zstd"
    env = _environment("postgres")
    assert env["EARTHX_WAL_ARCHIVE"] == "${EARTHX_WAL_ARCHIVE:-off}"
    assert {"EARTHX_WAL_BUCKET", "EARTHX_BACKUP_REGION"} <= set(env)
    start = WAL_START.read_text(encoding="utf-8")
    assert 'exec "$ENTRYPOINT" "$@"' in start
    assert "ENTRYPOINT=${EARTHX_WAL_ENTRYPOINT:-docker-entrypoint.sh}" in start


def test_only_postgres_reads_the_keys_of_the_wal_archive_as_files() -> None:
    targets = _secret_targets("postgres")
    assert {source: targets[source] for source in WAL_SECRETS} == WAL_SECRETS
    for source in WAL_SECRETS:
        assert _holders(source) == {"postgres"}, source
        assert re.fullmatch(r"\$\{EARTHX_SECRETS_DIR:\?[^}]+\}/wal/[a-z0-9_]+", PROD_FILE["secrets"][source]["file"])
    start = WAL_START.read_text(encoding="utf-8")
    assert "SECRETS=${EARTHX_WAL_SECRETS:-/run/secrets/wal}" in start
    assert 'local path=$SECRETS/$1' in start
    for target in WAL_SECRETS.values():
        assert f"$(secret {target.rsplit('/', 1)[1]} " in start
    assert not [name for name in _environment("postgres") if name.startswith("EARTHX_WAL") and SECRET_NAME.search(name)]
