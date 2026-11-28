"""The model stage of `compose-topology` comes from the layer cache; Hugging Face is asked only on a miss.

The cache scope has to follow the pinned model (revision and checksums), the cache steps have to
skip on docs-only pull requests, and only the model stage may be cached, so the Postgres cache
of M5-43 keeps its room in the 10 GB of the repository.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CI = REPO / ".github" / "workflows" / "ci.yml"
DOCKERFILE = REPO / "backend" / "Dockerfile"
GUARD = "steps.scope.outputs.docs_only != 'true'"


def steps() -> list[dict]:
    return yaml.safe_load(CI.read_text())["jobs"]["compose-topology"]["steps"]


def step(name: str) -> dict:
    return next(s for s in steps() if s.get("name") == name or s.get("id") == name)


def test_the_model_stage_is_built_with_a_cache_before_compose_builds() -> None:
    order = [s.get("name") or s.get("uses") for s in steps()]
    cached = order.index("Build the model stage (layer cache)")
    assert order.index("docker/setup-buildx-action@v3") < cached < order.index("Build images")
    build = step("Build the model stage (layer cache)")
    assert build["uses"].startswith("docker/build-push-action@")
    assert build["with"]["target"] == "model-files"
    assert build["with"]["outputs"] == "type=tar,dest=/dev/null", "layers must reach the local cache, nothing is kept"


def test_read_and_write_use_the_same_scope_from_the_model_step() -> None:
    with_ = step("Build the model stage (layer cache)")["with"]
    scope = "scope=${{ steps.model.outputs.scope }}"
    assert with_["cache-from"] == f"type=gha,{scope}"
    assert with_["cache-to"] == f"type=gha,{scope},mode=max"


@pytest.mark.parametrize("name", ["docker/setup-buildx-action@v3", "model", "Build the model stage (layer cache)"])
def test_the_cache_steps_skip_on_docs_only_pull_requests(name: str) -> None:
    found = next(s for s in steps() if name in (s.get("name"), s.get("id"), s.get("uses")))
    assert GUARD in str(found.get("if", ""))


def test_the_only_cached_build_is_the_model_stage() -> None:
    text = CI.read_text()
    job = text[text.index("  compose-topology:"):]
    assert job.count("cache-to:") == 1
    assert "docker compose build" in job and "cache_from" not in job


def run_scope_step(dockerfile: str, tmp: Path) -> subprocess.CompletedProcess[str]:
    script = step("model")["run"]
    (tmp / "backend").mkdir(exist_ok=True)
    (tmp / "backend" / "Dockerfile").write_text(dockerfile)
    out = tmp / "out.txt"
    return subprocess.run(
        ["bash", "-ec", script], cwd=tmp, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "GITHUB_OUTPUT": str(out)},
    )


def scope_of(tmp: Path) -> str:
    return (tmp / "out.txt").read_text().strip()


def test_the_scope_names_the_pinned_revision(tmp_path: Path) -> None:
    result = run_scope_step(DOCKERFILE.read_text(), tmp_path)
    assert result.returncode == 0, result.stderr
    revision = re.search(r"^ARG MODEL_REVISION=(\w+)$", DOCKERFILE.read_text(), re.M).group(1)
    assert re.fullmatch(rf"scope=model-{revision[:12]}-[0-9a-f]{{8}}", scope_of(tmp_path))


@pytest.mark.parametrize("arg", ["MODEL_REVISION", "MODEL_ONNX_SHA256", "TOKENIZER_SHA256", "MODEL_REPOSITORY"])
def test_a_changed_pin_changes_the_scope(tmp_path: Path, arg: str) -> None:
    text = DOCKERFILE.read_text()
    run_scope_step(DOCKERFILE.read_text(), tmp_path)
    before = scope_of(tmp_path)
    changed = re.sub(rf"^(ARG {arg}=)(\S+)$", lambda m: m.group(1) + m.group(2)[:-1] + ("0" if m.group(2)[-1] != "0" else "1"),
                     text, count=1, flags=re.M)
    assert changed != text
    other = tmp_path / "other"
    other.mkdir()
    run_scope_step(changed, other)
    assert scope_of(other) != before


@pytest.mark.parametrize("broken", [
    lambda t: t.replace("ARG MODEL_REVISION=", "ARG MODEL_REVISION_X=", 1),   # an ARG line is missing
    lambda t: re.sub(r"^(ARG MODEL_REVISION=)\S+$", r"\g<1>main", t, count=1, flags=re.M),  # a branch, not a commit
    lambda t: re.sub(r"^(ARG MODEL_REVISION=)\S+$", r"\g<1>835ad14", t, count=1, flags=re.M),  # a short hash
])
def test_an_unpinned_or_missing_model_stops_the_job(tmp_path: Path, broken) -> None:
    result = run_scope_step(broken(DOCKERFILE.read_text()), tmp_path)
    assert result.returncode != 0
    assert not (tmp_path / "out.txt").exists() or scope_of(tmp_path) == ""


def test_the_runner_image_is_loaded_and_built_on_the_shared_builder() -> None:
    text = CI.read_text()
    job = yaml.safe_load(text)["jobs"]["compose-topology"]
    assert job["env"]["BUILDX_BUILDER"] == "earthx-ci"
    setup = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("docker/setup-buildx-action@"))
    assert setup["with"]["name"] == "earthx-ci", "the builder of BUILDX_BUILDER must be the one that is created"
    assert "docker build --load --target runner" in step("Build the runner image")["run"], \
        "a container builder does not load the image into the local Docker on its own"
