"""The child of a keyed run takes its key from the pipe and nothing else (M5-48 plan §2.3, §4).

It decides from the hosts of its recipe whether it needs one, waits for ``("key", values)`` as the first message, and
fails as ``credential_missing`` if none comes, if something else comes, or for a run on a key host it was given no key
for; a cancel ends it as between blocks. The key goes to the core and into no file of the work directory, and a child
that holds one writes no core.
"""

from __future__ import annotations

import resource
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from earthx.jobs import child
from earthx.processing import RunCancelled
from earthx.processing.errors import CredentialMissing
from earthx.processing.keyed import RunKey
from tests.catalog.entries import REGISTRY

STORE = REGISTRY.key_provider(REGISTRY.get("sentinel-1-grd-cdse")).check_host
VALUES = {"access_key_id": "AKIAFANGWERTCHILD001", "secret_access_key": "fangwert/child+secret00000000000000000"}


class Pipe:
    """The child's end of the pipe: what the supervisor sent, in order, and what the child sends back."""

    def __init__(self, *incoming: Any) -> None:
        self.incoming, self.sent = list(incoming), []

    def poll(self, timeout: float = 0.0) -> bool:
        return bool(self.incoming)

    def recv(self) -> Any:
        return self.incoming.pop(0)

    def send(self, message: Any) -> None:
        self.sent.append(message)

    def close(self) -> None:
        pass


def test_the_key_is_the_first_message() -> None:
    assert child.wait_for_key(Pipe(("key", VALUES)), timeout_s=1) == VALUES


@pytest.mark.parametrize("first", [("pace", "x"), ("key",), ("key", "values"), ("go",), "something"])
def test_anything_else_first_is_no_key(first: Any) -> None:
    with pytest.raises(CredentialMissing):
        child.wait_for_key(Pipe(first, ("key", VALUES)), timeout_s=1)


def test_no_key_in_time_is_none() -> None:
    with pytest.raises(CredentialMissing):
        child.wait_for_key(Pipe(), timeout_s=0.3)


def test_a_cancel_instead_of_the_key_ends_the_run() -> None:
    with pytest.raises(RunCancelled):
        child.wait_for_key(Pipe("cancel"), timeout_s=1)


def _stub_recipe(monkeypatch: pytest.MonkeyPatch, hrefs: list[str]) -> list[dict[str, Any]]:
    handed: list[dict[str, Any]] = []
    result = SimpleNamespace(
        properties={}, scaling=(), blocks=1, valid_pixels=1, engine={},
        meta=SimpleNamespace(width=1, height=1, bands=(object(),), resampled=False), path=None,
    )  # fmt: skip

    def run(recipe: Any, **options: Any) -> Any:
        handed.append(options)
        result.path = options["workdir"] / "result.tif"
        result.path.write_bytes(b"result")
        return result

    monkeypatch.setattr(
        child, "recipe_of_any_version", lambda raw, registry: SimpleNamespace(output=None, hrefs=lambda: hrefs)
    )
    monkeypatch.setattr(child, "run", run)
    monkeypatch.setattr(child, "worker_environment", nullcontext)
    return handed


def test_a_keyed_run_hands_its_key_to_the_core_and_writes_it_nowhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits: list[tuple[int, int]] = []
    monkeypatch.setattr(child.resource, "setrlimit", lambda kind, value: limits.append((kind, value)))
    handed = _stub_recipe(monkeypatch, [f"https://{STORE}/eodata/a.tif"])
    (tmp_path / "recipe.json").write_text("{}")
    pipe = Pipe(("key", VALUES))
    child._run(tmp_path, pipe)
    [options] = handed
    key = options["key"]
    assert isinstance(key, RunKey) and key.provider == "cdse"
    assert pipe.sent[-1][0] == "done"
    assert limits == [(resource.RLIMIT_CORE, (0, 0))]
    written = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert not any(value.encode() in written for value in VALUES.values())
    assert not any(value in repr(pipe.sent) for value in VALUES.values())


def test_a_keyed_run_without_its_key_fails_as_credential_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(child, "KEY_WAIT_S", 0.2)
    monkeypatch.setattr(child.resource, "setrlimit", lambda kind, value: None)
    handed = _stub_recipe(monkeypatch, [f"https://{STORE}/eodata/a.tif"])
    (tmp_path / "recipe.json").write_text("{}")
    pipe = Pipe()
    child.guard(pipe, lambda: child._run(tmp_path, pipe), detail=child.error_class, name=child.run_failure_kind)
    assert handed == [] and pipe.sent == [("failed", "credential_missing", {"error": "CredentialMissing"})]


def test_a_run_without_a_key_host_waits_for_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    handed = _stub_recipe(monkeypatch, ["https://plain.example.invalid/a.tif"])
    (tmp_path / "recipe.json").write_text("{}")
    pipe = Pipe()
    child._run(tmp_path, pipe)
    assert handed[0]["key"] is None and pipe.sent[-1][0] == "done"
