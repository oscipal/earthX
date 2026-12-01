"""The release workflow (M6-07, `.github/workflows/release.yml`; docs/plans/m6/m6-07-deployment.md §2.5).

`workflow_run` takes effect only from main, so before the merge only this test sees the workflow. Each rule is a
function that returns what is wrong with a parsed workflow; the real file must give nothing, and a copy with exactly
that rule broken must give something (the counter-check of each rule).
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "release.yml"
CI = REPO / ".github" / "workflows" / "ci.yml"
PROD = REPO / "compose.prod.yaml"

IMAGES = {
    # name: (context, target)
    "postgres": ("compose/postgres", None),
    "app": ("backend", "app"),
    "search": ("backend", "search"),
    "frontend": ("frontend", None),
}
IMAGES_PERMISSIONS = {"contents": "read", "packages": "write", "id-token": "write", "attestations": "write"}
GUARDS = (
    "github.event.workflow_run.conclusion == 'success'",
    "github.event.workflow_run.event == 'push'",
    "github.event.workflow_run.head_branch == 'main'",
    "github.event.workflow_run.head_repository.full_name == github.repository",
)
PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")


def load(path: Path = WORKFLOW) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def triggers(wf: dict) -> dict:
    # PyYAML reads the key `on` as True.
    return wf.get("on", wf.get(True)) or {}


def steps(wf: dict, job: str = "images") -> list[dict]:
    return wf["jobs"][job]["steps"]


def by_id(wf: dict, step_id: str) -> dict:
    return next(s for s in steps(wf) if s.get("id") == step_id)


# --- the rules ------------------------------------------------------------------------------------------------------


def trigger_problems(wf: dict) -> list[str]:
    on = triggers(wf)
    problems = [f"trigger {name}" for name in on if name != "workflow_run"]
    run = on.get("workflow_run") or {}
    if run.get("workflows") != ["CI"] or run.get("types") != ["completed"] or run.get("branches") != ["main"]:
        problems.append("workflow_run must be CI, completed, main")
    return problems


def guard_problems(wf: dict) -> list[str]:
    condition = " ".join(str(wf["jobs"]["images"].get("if", "")).split())
    problems = [f"missing guard: {guard}" for guard in GUARDS if guard not in condition]
    if "||" in condition:
        problems.append("a guard joined with ||")
    return problems


def checkout_problems(wf: dict) -> list[str]:
    checkouts = [s for s in steps(wf) if str(s.get("uses", "")).startswith("actions/checkout@")]
    if len(checkouts) != 1:
        return ["one checkout expected"]
    options = checkouts[0].get("with") or {}
    problems = []
    if options.get("ref") != "${{ github.event.workflow_run.head_sha }}":
        problems.append("checkout must take the commit CI checked")
    if options.get("persist-credentials") is not False:
        problems.append("checkout keeps the token")
    return problems


def permission_problems(wf: dict) -> list[str]:
    problems = []
    if wf.get("permissions") != {}:
        problems.append("workflow permissions must be {}")
    for name, job in wf["jobs"].items():
        permissions = job.get("permissions")
        if not isinstance(permissions, dict):
            problems.append(f"{name}: permissions not given per scope")
            continue
        if name == "images" and permissions != IMAGES_PERMISSIONS:
            problems.append(f"images: permissions {permissions}")
        if name != "images" and permissions != {"contents": "read"}:
            problems.append(f"{name}: permissions {permissions}")
    return problems


def concurrency_problems(wf: dict) -> list[str]:
    group = wf.get("concurrency") or {}
    if not isinstance(group.get("group"), str) or "${{" in group["group"]:
        return ["concurrency needs one fixed group"]
    if group.get("cancel-in-progress") is not False:
        return ["a running release must never be cancelled"]
    return []


def pin_problems(wf: dict) -> list[str]:
    return [
        f"{name}: {step['uses']} not pinned to a commit"
        for name, job in wf["jobs"].items()
        for step in job.get("steps", [])
        if "uses" in step and not PINNED.match(step["uses"])
    ]


def build_problems(wf: dict) -> list[str]:
    problems = []
    builds = [s for s in steps(wf) if str(s.get("uses", "")).startswith("docker/build-push-action@")]
    if sorted(s.get("id") for s in builds) != sorted(IMAGES):
        return [f"builds: {[s.get('id') for s in builds]}"]
    for step in builds:
        name = step["id"]
        options = step.get("with") or {}
        context, target = IMAGES[name]
        if options.get("context") != context or options.get("target") != target:
            problems.append(f"{name}: context or target")
        if options.get("push") is not True or options.get("provenance") is not False:
            problems.append(f"{name}: push and provenance")
        if options.get("platforms") != "linux/amd64":
            problems.append(f"{name}: platform")
        for key in ("build-args", "secrets", "secret-envs", "secret-files", "ssh"):
            if key in options:
                problems.append(f"{name}: {key}")
        if not str(options.get("tags", "")).endswith(
            f"/earthx-{name}:sha-${{{{ github.event.workflow_run.head_sha }}}}"
        ):
            problems.append(f"{name}: tag")
    return problems


def attest_problems(wf: dict) -> list[str]:
    attested = {}
    for step in steps(wf):
        if str(step.get("uses", "")).startswith("actions/attest@"):
            options = step.get("with") or {}
            if options.get("push-to-registry") is not True:
                return ["attestation not pushed to the registry"]
            match = re.fullmatch(r"\$\{\{ steps\.(\w+)\.outputs\.digest \}\}", str(options.get("subject-digest", "")))
            name = match.group(1) if match else None
            if name and str(options.get("subject-name", "")).endswith(f"/earthx-{name}"):
                attested[name] = True
    missing = sorted(set(IMAGES) - set(attested))
    return [f"no attestation for {missing}"] if missing else []


def secret_problems(wf: dict) -> list[str]:
    problems = []
    text = yaml.safe_dump(wf["jobs"]["images"])
    for expression in EXPRESSION.findall(text):
        if "secrets." in expression and expression.strip() != "secrets.GITHUB_TOKEN":
            problems.append(f"secret in images: {expression.strip()}")
    return problems


def injection_problems(wf: dict) -> list[str]:
    """Data of the event or of a step never goes into a shell line as an expression, only through `env:`."""
    return [
        f"{name}: expression in run: {expression.strip()}"
        for name, job in wf["jobs"].items()
        for step in job.get("steps", [])
        for expression in EXPRESSION.findall(str(step.get("run", "")))
    ]


def output_problems(wf: dict) -> list[str]:
    outputs = wf["jobs"]["images"].get("outputs") or {}
    want = {"commit", *IMAGES}
    if set(outputs) != want:
        return [f"outputs {sorted(outputs)}"]
    return [name for name in want if outputs[name] != f"${{{{ steps.refs.outputs.{name} }}}}"]


RULES = [
    trigger_problems,
    guard_problems,
    checkout_problems,
    permission_problems,
    concurrency_problems,
    pin_problems,
    build_problems,
    attest_problems,
    secret_problems,
    injection_problems,
    output_problems,
]


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__)
def test_the_workflow_keeps_the_rule(rule):
    assert rule(load()) == []


# --- counter-checks: each break is found by its rule ----------------------------------------------------------------


def _add_trigger(wf, name, value):
    triggers(wf)[name] = value


def _drop_guard(wf):
    wf["jobs"]["images"]["if"] = str(wf["jobs"]["images"]["if"]).replace(GUARDS[3], "true")


def _checkout(wf, key, value):
    next(s for s in steps(wf) if str(s.get("uses", "")).startswith("actions/checkout@"))["with"][key] = value


def _unpin(wf):
    step = next(s for s in steps(wf) if "uses" in s)
    step["uses"] = step["uses"].split("@")[0] + "@v7"


def _add_build_arg(wf):
    by_id(wf, "app")["with"]["build-args"] = "TOKEN=x"


def _drop_attest(wf):
    job = wf["jobs"]["images"]
    job["steps"] = [s for s in job["steps"] if s.get("name") != "Attest search"]


def _secret(wf):
    by_id(wf, "app")["with"]["labels"] = "x=${{ secrets.DEPLOY_SSH_KEY }}"


def _inject(wf):
    by_id(wf, "refs")["run"] += '\necho "${{ github.event.workflow_run.head_branch }}"\n'


BREAKS = [
    (trigger_problems, lambda wf: _add_trigger(wf, "pull_request_target", None)),
    (trigger_problems, lambda wf: _add_trigger(wf, "workflow_dispatch", None)),
    (trigger_problems, lambda wf: triggers(wf)["workflow_run"].update(branches=["main", "dev"])),
    (guard_problems, _drop_guard),
    (guard_problems, lambda wf: wf["jobs"]["images"].update({"if": " || ".join(GUARDS)})),
    (checkout_problems, lambda wf: _checkout(wf, "ref", "main")),
    (checkout_problems, lambda wf: _checkout(wf, "persist-credentials", True)),
    (permission_problems, lambda wf: wf["jobs"]["images"]["permissions"].update(contents="write")),
    (permission_problems, lambda wf: wf.update(permissions="write-all")),
    (concurrency_problems, lambda wf: wf["concurrency"].update({"cancel-in-progress": True})),
    (concurrency_problems, lambda wf: wf["concurrency"].update(group="release-${{ github.run_id }}")),
    (pin_problems, _unpin),
    (build_problems, _add_build_arg),
    (build_problems, lambda wf: by_id(wf, "frontend")["with"].update(provenance=True)),
    (build_problems, lambda wf: by_id(wf, "search")["with"].update(target="app")),
    (attest_problems, _drop_attest),
    (secret_problems, _secret),
    (injection_problems, _inject),
    (output_problems, lambda wf: wf["jobs"]["images"]["outputs"].pop("frontend")),
]


@pytest.mark.parametrize(("rule", "breaking"), BREAKS, ids=lambda item: getattr(item, "__name__", ""))
def test_a_broken_copy_fails_its_rule(rule, breaking):
    wf = copy.deepcopy(load())
    breaking(wf)
    assert rule(wf) != []


# --- the images and the server --------------------------------------------------------------------------------------


def test_the_images_are_the_ones_the_overlay_asks_for():
    """Each EARTHX_IMAGE_<NAME> of compose.prod.yaml has its build here, and nothing more is built."""
    required = set(re.findall(r"\$\{EARTHX_IMAGE_([A-Z]+):\?", PROD.read_text(encoding="utf-8")))
    assert {name.lower() for name in required} == set(IMAGES)


def test_the_references_are_checked_before_they_leave_the_job():
    run = by_id(load(), "refs")["run"]
    assert "sha256:[0-9a-f]{64}" in run
    assert "^[0-9a-f]{40}$" in run


def test_ci_checks_the_overlay_and_the_frontend_image_before_the_merge():
    """M6-03 H4 = 1, Otto M2 = 1: two steps in compose-topology, every required variable with a placeholder."""
    job = load(CI)["jobs"]["compose-topology"]
    runs = {s.get("name"): str(s.get("run", "")) for s in job["steps"]}
    config = runs["Production overlay resolves (compose config)"]
    assert "-f docker-compose.yml -f compose.prod.yaml config --quiet" in config
    required = set(re.findall(r"\$\{([A-Z0-9_]+):\?", PROD.read_text(encoding="utf-8")))
    assert all(f"{name}=" in config for name in required)
    secret_files = re.findall(r"\$\{EARTHX_SECRETS_DIR:\?[^}]*\}/(\S+)", PROD.read_text(encoding="utf-8"))
    assert secret_files and all(path in config for path in secret_files)
    assert runs["Frontend image builds"].strip() == "docker build --output type=cacheonly frontend"
