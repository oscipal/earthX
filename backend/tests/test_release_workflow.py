"""The release workflow (M6-07, `.github/workflows/release.yml`; docs/plans/m6/m6-07-deployment.md §2.5).

`workflow_run` takes effect only from main, so before the merge only this test sees the workflow. Each rule is a
function that returns what is wrong with a parsed workflow; the real file must give nothing, and a copy with exactly
that rule broken must give something (the counter-check of each rule).
"""

from __future__ import annotations

import copy
import os
import re
import subprocess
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
    "worker": ("backend", "worker"),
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
    """The condition is exactly the four guards joined with &&: nothing negated, nothing joined with ||."""
    condition = " ".join(str(wf["jobs"]["images"].get("if", "")).split())
    parts = [part.strip() for part in condition.split("&&")]
    if sorted(parts) != sorted(GUARDS):
        return [f"the condition of images is not the four guards: {condition}"]
    return []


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
    problems = [f"{name}: reusable workflow" for name, job in wf["jobs"].items() if "uses" in job]
    return problems + [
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
        for key in ("build-args", "secrets", "secret-envs", "secret-files", "ssh", "cache-to"):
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
            # Storage records exist for repositories of an organisation only and would need `artifact-metadata`.
            if options.get("create-storage-record") is not False:
                return ["attestation asks for a storage record"]
            match = re.fullmatch(r"\$\{\{ steps\.(\w+)\.outputs\.digest \}\}", str(options.get("subject-digest", "")))
            name = match.group(1) if match else None
            if name and str(options.get("subject-name", "")).endswith(f"/earthx-{name}"):
                attested[name] = True
    missing = sorted(set(IMAGES) - set(attested))
    return [f"no attestation for {missing}"] if missing else []


def secret_problems(wf: dict) -> list[str]:
    """In images no secret but GITHUB_TOKEN, in any form (`secrets.X`, `secrets['X']`, `toJSON(secrets)`)."""
    problems = []
    text = yaml.safe_dump(wf["jobs"]["images"])
    for expression in EXPRESSION.findall(text):
        if re.search(r"\bsecrets\b", expression) and expression.strip() != "secrets.GITHUB_TOKEN":
            problems.append(f"secret in images: {expression.strip()}")
    return problems


def injection_problems(wf: dict) -> list[str]:
    """Data of the event or of a step never goes into code as an expression, only through `env:`: not into a shell
    line, not into the script of an action that runs code."""
    return [
        f"{name}: expression in code: {expression.strip()}"
        for name, job in wf["jobs"].items()
        for step in job.get("steps", [])
        for code in (step.get("run", ""), (step.get("with") or {}).get("script", ""))
        for expression in EXPRESSION.findall(str(code))
    ]


def output_problems(wf: dict) -> list[str]:
    outputs = wf["jobs"]["images"].get("outputs") or {}
    want = {"commit", *IMAGES}
    if set(outputs) != want:
        return [f"outputs {sorted(outputs)}"]
    return [name for name in want if outputs[name] != f"${{{{ steps.refs.outputs.{name} }}}}"]


DEPLOY_ENV = {
    "DEPLOY_SSH_KEY": "${{ secrets.DEPLOY_SSH_KEY }}",
    "DEPLOY_HOST": "${{ secrets.DEPLOY_HOST }}",
    "DEPLOY_KNOWN_HOST": "${{ vars.DEPLOY_KNOWN_HOST }}",
    "RELEASE_COMMIT": "${{ needs.images.outputs.commit }}",
    **{f"IMAGE_{name.upper()}": f"${{{{ needs.images.outputs.{name} }}}}" for name in IMAGES},
}


def deploy_problems(wf: dict) -> list[str]:
    """M6-07 PR 2: after images, skipped until EARTHX_DEPLOY is on, in production, read-only, deploy/ship.sh with its
    values only through env and no other secret."""
    job = wf["jobs"].get("deploy")
    if job is None:
        return ["no job deploy"]
    problems = []
    if job.get("needs") != "images":
        problems.append("deploy must need images")
    if job.get("if") != "vars.EARTHX_DEPLOY == 'on'":
        problems.append("deploy must be switched on by the variable EARTHX_DEPLOY")
    if job.get("environment") != "production":
        problems.append("deploy must run in the environment production")
    if len(job.get("steps") or []) != 2:
        return [*problems, "deploy has exactly a checkout and deploy/ship.sh"]
    checkout, ship = job["steps"]
    if (checkout.get("with") or {}) != {"ref": "${{ needs.images.outputs.commit }}", "persist-credentials": False}:
        problems.append("deploy must check out the commit of images, without the token")
    if ship.get("run") != "deploy/ship.sh" or ship.get("env") != DEPLOY_ENV:
        problems.append("deploy must run deploy/ship.sh with exactly its values")
    return problems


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
    deploy_problems,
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


def _secret(wf, expression="secrets.DEPLOY_SSH_KEY"):
    by_id(wf, "app")["with"]["labels"] = f"x=${{{{ {expression} }}}}"


def _inject(wf):
    by_id(wf, "refs")["run"] += '\necho "${{ github.event.workflow_run.head_branch }}"\n'


def _inject_script(wf):
    steps(wf).append({"uses": "actions/github-script@" + "0" * 40, "with": {"script": "x('${{ github.head_ref }}')"}})


BREAKS = [
    (trigger_problems, lambda wf: _add_trigger(wf, "pull_request_target", None)),
    (trigger_problems, lambda wf: _add_trigger(wf, "workflow_dispatch", None)),
    (trigger_problems, lambda wf: triggers(wf)["workflow_run"].update(branches=["main", "dev"])),
    (guard_problems, _drop_guard),
    (guard_problems, lambda wf: wf["jobs"]["images"].update({"if": " || ".join(GUARDS)})),
    (guard_problems, lambda wf: wf["jobs"]["images"].update({"if": "!(" + " && ".join(GUARDS) + ")"})),
    (checkout_problems, lambda wf: _checkout(wf, "ref", "main")),
    (checkout_problems, lambda wf: _checkout(wf, "persist-credentials", True)),
    (permission_problems, lambda wf: wf["jobs"]["images"]["permissions"].update(contents="write")),
    (permission_problems, lambda wf: wf.update(permissions="write-all")),
    (concurrency_problems, lambda wf: wf["concurrency"].update({"cancel-in-progress": True})),
    (concurrency_problems, lambda wf: wf["concurrency"].update(group="release-${{ github.run_id }}")),
    (pin_problems, _unpin),
    (pin_problems, lambda wf: wf["jobs"].update(other={"uses": "owner/repo/.github/workflows/x.yml@main"})),
    (build_problems, _add_build_arg),
    (build_problems, lambda wf: by_id(wf, "frontend")["with"].update(provenance=True)),
    (build_problems, lambda wf: by_id(wf, "search")["with"].update(target="app")),
    (build_problems, lambda wf: by_id(wf, "postgres")["with"].update({"cache-to": "type=gha,scope=postgres"})),
    (attest_problems, _drop_attest),
    (
        attest_problems,
        lambda wf: next(s for s in steps(wf) if s.get("name") == "Attest app")["with"].pop("create-storage-record"),
    ),
    (secret_problems, _secret),
    (secret_problems, lambda wf: _secret(wf, "secrets['DEPLOY_HOST']")),
    (secret_problems, lambda wf: _secret(wf, "toJSON(secrets)")),
    (injection_problems, _inject),
    (injection_problems, _inject_script),
    (output_problems, lambda wf: wf["jobs"]["images"]["outputs"].pop("frontend")),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"].update({"if": "always()"})),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"].pop("environment")),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"].update(needs=[])),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"]["steps"][1]["env"].update(EXTRA="${{ secrets.OTHER }}")),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"]["steps"][1].update(run="deploy/ship.sh; ssh x")),
    (deploy_problems, lambda wf: wf["jobs"]["deploy"]["steps"].append({"run": "env"})),
    (permission_problems, lambda wf: wf["jobs"]["deploy"]["permissions"].update({"id-token": "write"})),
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


def _run_refs_step(tmp_path, **digests: str) -> subprocess.CompletedProcess[str]:
    """The shell of the step `refs`, run with the environment the job gives it."""
    summary, output = tmp_path / "summary", tmp_path / "output"
    env = {
        "PATH": os.environ["PATH"],
        "COMMIT": "a" * 40,
        "PREFIX": "ghcr.io/owner",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
        **{name.upper(): "sha256:" + "b" * 64 for name in IMAGES},
        **digests,
    }
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", by_id(load(), "refs")["run"]],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_step_refs_gives_five_references_with_digest(tmp_path):
    result = _run_refs_step(tmp_path)
    assert result.returncode == 0, result.stderr
    lines = (tmp_path / "output").read_text().splitlines()
    assert lines[0] == "commit=" + "a" * 40
    assert lines[1:] == [f"{name}=ghcr.io/owner/earthx-{name}@sha256:{'b' * 64}" for name in IMAGES]


@pytest.mark.parametrize(
    "broken",
    [
        {"APP": ""},
        {"SEARCH": "sha256:" + "b" * 63},
        {"FRONTEND": "latest"},
        {"COMMIT": "main"},
        {"PREFIX": "docker.io/x"},
    ],
)
def test_the_step_refs_stops_without_a_digest(tmp_path, broken):
    assert _run_refs_step(tmp_path, **broken).returncode != 0


def test_the_release_reads_the_model_cache_ci_writes():
    """The scope of the model is computed in both workflows; a difference would miss the cache without a sound."""
    ci = next(s for s in load(CI)["jobs"]["compose-topology"]["steps"] if s.get("id") == "model")["run"]
    release = by_id(load(), "model")["run"]

    def scope_lines(run: str) -> list[str]:
        return [" ".join(line.split()) for line in run.splitlines() if "scope=" in line or "ARG (" in line]

    assert scope_lines(ci) and scope_lines(release) == scope_lines(ci)


def h4_problems(ci: dict) -> list[str]:
    """M6-03 H4 = 1, Otto M2 = 1: two steps in compose-topology, every required variable and key file of the overlay
    with a placeholder, skipped only for a docs-only pull request like the other steps of the job."""
    prod = PROD.read_text(encoding="utf-8")
    steps_ = {s.get("name"): s for s in ci["jobs"]["compose-topology"]["steps"]}
    config = steps_.get("Production overlay resolves (compose config)")
    build = steps_.get("Frontend image builds")
    if config is None or build is None:
        return ["a step is missing"]
    problems = []
    run = str(config.get("run", ""))
    if "-f docker-compose.yml -f compose.prod.yaml config --quiet" not in run:
        problems.append("config does not use the overlay")
    problems += [
        f"no placeholder for {name}" for name in re.findall(r"\$\{([A-Z0-9_]+):\?", prod) if f"{name}=" not in run
    ]
    files = re.findall(r"\$\{EARTHX_SECRETS_DIR:\?[^}]*\}/(\S+)", prod)
    problems += [f"no key file {path}" for path in files if path not in run]
    if str(build.get("run", "")).strip() != "docker build --output type=cacheonly frontend":
        problems.append("frontend build")
    for step in (config, build):
        if step.get("if") != "steps.scope.outputs.docs_only != 'true'":
            problems.append(f"{step.get('name')}: condition")
    return problems


def test_ci_checks_the_overlay_and_the_frontend_image_before_the_merge():
    assert h4_problems(load(CI)) == []


def _ci_step(ci, name):
    return next(s for s in ci["jobs"]["compose-topology"]["steps"] if s.get("name") == name)


@pytest.mark.parametrize(
    "breaking",
    [
        lambda ci: _ci_step(ci, "Production overlay resolves (compose config)").update(
            run=_ci_step(ci, "Production overlay resolves (compose config)")["run"].replace("S3_BUCKET=ci ", "")
        ),
        lambda ci: _ci_step(ci, "Production overlay resolves (compose config)").update(
            run=_ci_step(ci, "Production overlay resolves (compose config)")["run"].replace(" proxy/basic_auth", "")
        ),
        lambda ci: _ci_step(ci, "Frontend image builds").update(run="true"),
        lambda ci: _ci_step(ci, "Frontend image builds").update({"if": "false"}),
    ],
)
def test_a_broken_ci_step_fails_the_check(breaking):
    ci = copy.deepcopy(load(CI))
    breaking(ci)
    assert h4_problems(ci) != []
