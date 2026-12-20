"""The type that carries a user's key to a read (M5-46 plan §3.1) and the net under the net in the log (§6)."""

from __future__ import annotations

import ast
import copy
import dataclasses
import hashlib
import json
import logging
import multiprocessing
import pickle
from pathlib import Path

import pytest

from earthx.readers.credential import REDACTED, Credential, in_use, s3_signing
from tests.canaries import found_in

KEY_ID = "AKIAFANGWERTCRED0001"
SECRET = "fangwert/credential+secret0000000000000"
CANARIES = (KEY_ID, SECRET)
BACKEND = Path(__file__).parents[3]


def _credential() -> Credential:
    return Credential("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": SECRET})


def test_it_prints_its_provider_only() -> None:
    credential = _credential()
    for text in (
        repr(credential),
        str(credential),
        f"{credential}",
        f"{credential!r:>40}",
        f"{[credential]}",
        f"{ {'key': credential} }",
        "%s %r" % (credential, credential),
    ):
        assert "Credential(probe)" in text and not found_in(text, CANARIES)
    assert (credential.provider, credential.kind) == ("probe", "s3")
    assert not hasattr(credential, "__dict__")


@pytest.mark.parametrize(
    "use",
    [
        pickle.dumps,
        lambda value: pickle.dumps(value, protocol=0),
        copy.copy,
        copy.deepcopy,
        json.dumps,
        lambda value: json.dumps({"credential": value}),
        dataclasses.asdict,
        lambda value: multiprocessing.reduction.ForkingPickler.dumps(value),
        lambda value: hashlib.sha256(value),  # type: ignore[arg-type]
    ],
)
def test_it_goes_nowhere(use) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(TypeError) as caught:
        use(_credential())
    assert not found_in(str(caught.value), CANARIES)


def test_two_of_the_same_key_are_not_equal() -> None:
    one, two = _credential(), _credential()
    assert one == one and one != two and hash(one) != hash(two)
    assert len({one, two}) == 2


@pytest.mark.parametrize(
    ("provider", "kind", "values"),
    [
        ("Probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": SECRET}),
        ("probe", "oauth", {"access_key_id": KEY_ID, "secret_access_key": SECRET}),
        ("probe", "s3", {"access_key_id": KEY_ID}),
        ("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": SECRET, "expires_on": "2027-01-01"}),
        ("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": ""}),
        ("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": SECRET.encode()}),
        ("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": "x" * 1025}),
        ("probe", "s3", [KEY_ID, SECRET]),
    ],
)
def test_what_is_no_key_is_refused(provider: str, kind: str, values: object) -> None:
    with pytest.raises(ValueError) as caught:
        Credential(provider, kind, values)  # type: ignore[arg-type]
    assert not found_in(str(caught.value), CANARIES)


def test_the_signing_takes_the_values_and_prints_none() -> None:
    signing = s3_signing(_credential(), "default")
    assert repr(signing) == "S3Signing(probe)" and signing.region == "default"
    with pytest.raises(TypeError):
        s3_signing(object(), "default")  # type: ignore[arg-type]


def test_only_readers_read_the_values() -> None:
    """``access``, ``processing``, ``api``, ``jobs`` pass a Credential on, never into it; ``gateway`` gets bare strings
    in an ``S3Signing`` that only ``readers`` builds (plan §3.1)."""
    readers = BACKEND / "earthx" / "readers"
    for path in (BACKEND / "earthx").rglob("*.py"):
        if path.is_relative_to(readers) or path.is_relative_to(BACKEND / "earthx" / "gateway"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in {"_secret_access_key", "_access_key_id"}:
                pytest.fail(f"{path.relative_to(BACKEND)} reads a value of a key")
            if isinstance(node, ast.ImportFrom) and node.module == "earthx.readers.credential":
                assert {alias.name for alias in node.names} <= {"Credential"}, path.relative_to(BACKEND)
            if isinstance(node, ast.Name) and node.id in {"s3_signing", "S3Signing"}:
                pytest.fail(f"{path.relative_to(BACKEND)} builds a signing of its own")


class TestTheNetInTheLog:
    def _record(self, caplog: pytest.LogCaptureFixture) -> str:
        return "\n".join(
            f"{record.getMessage()} {vars(record)} {logging.Formatter().format(record)}" for record in caplog.records
        )

    def test_values_in_message_arguments_fields_and_traceback_are_hidden(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)
        logger = logging.getLogger("earthx.test.credential")
        with in_use(_credential()):
            logger.info("key %s and %r", KEY_ID, {"secret": SECRET})
            logger.warning(f"inline {SECRET}", extra={"field": f"id={KEY_ID}"})
            try:
                raise RuntimeError(f"failed with {SECRET}")
            except RuntimeError:
                logger.exception("failure")
        text = self._record(caplog)
        assert not found_in(text, CANARIES)
        assert text.count(REDACTED) >= 5

    def test_nothing_is_hidden_outside_the_block(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)
        credential = _credential()
        with in_use(credential), in_use(credential):
            pass
        logging.getLogger("earthx.test.credential").info("plain %s", "AKIAFANGWERTCRED0001-not-in-use")
        assert "AKIAFANGWERTCRED0001-not-in-use" in caplog.records[-1].getMessage()

    def test_the_inner_block_does_not_end_the_outer(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)
        credential = _credential()
        with in_use(credential):
            with in_use(credential):
                pass
            logging.getLogger("earthx.test.credential").info("still %s", SECRET)
        assert not found_in(self._record(caplog), CANARIES)

    def test_only_a_credential(self) -> None:
        with pytest.raises(TypeError):
            with in_use("AKIA"):  # type: ignore[arg-type]
                pass
