"""The form of a key at `PUT /keys/{provider}` (M5-45 plan §4.2): only the fields of the provider, each of its form, and
no refusal that shows a value, a length or a character of it."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from earthx.identity.keys import KeyRefused, KeySpec, _read

SPEC = KeySpec("example", "Example Space Agency", "s3", ("access_key_id", "secret_access_key", "expires_on"))
KEY_ID = "AKIAFANGWERT00000001"
SECRET = "fangwert/secret+0000000000000000000000"


def read(document: object, spec: KeySpec = SPEC):
    return _read(spec, json.dumps(document).encode())


def refused(document: object, spec: KeySpec = SPEC) -> KeyRefused:
    with pytest.raises(KeyRefused) as caught:
        read(document, spec)
    assert "fangwert" not in caught.value.detail.lower()
    return caught.value


def test_a_key_with_its_day() -> None:
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    values, expires_on = read({"access_key_id": KEY_ID, "secret_access_key": SECRET, "expires_on": tomorrow})
    assert {name: value.reveal() for name, value in values.items()} == {
        "access_key_id": KEY_ID, "secret_access_key": SECRET
    }
    assert expires_on == date.fromisoformat(tomorrow)


@pytest.mark.parametrize("expires_on", [None, ""])
def test_the_day_is_optional_and_today_still_holds(expires_on) -> None:
    assert read({"access_key_id": KEY_ID, "secret_access_key": SECRET, "expires_on": expires_on})[1] is None
    today = datetime.now(UTC).date()
    assert read({"access_key_id": KEY_ID, "secret_access_key": SECRET, "expires_on": today.isoformat()})[1] == today


@pytest.mark.parametrize("body", [b"", b"{", b"\xff\xfe", b"fangwert", b"[]", b'"fangwert"', b"null", b"1"])
def test_anything_but_a_json_object_is_refused(body: bytes) -> None:
    with pytest.raises(KeyRefused) as caught:
        _read(SPEC, body)
    assert caught.value.status == 400 and "fangwert" not in caught.value.detail


def test_an_unknown_field_is_refused_without_its_name() -> None:
    caught = refused({"access_key_id": KEY_ID, "secret_access_key": SECRET, "fangwert_field": "x"})
    assert (caught.status, caught.detail) == (422, "unknown field")


def test_a_field_the_provider_does_not_ask_for_is_unknown() -> None:
    spec = KeySpec("example", "Example", "s3", ("access_key_id", "secret_access_key"))
    caught = refused({"access_key_id": KEY_ID, "secret_access_key": SECRET, "expires_on": "2099-01-01"}, spec)
    assert caught.detail == "unknown field"


@pytest.mark.parametrize("missing", ["access_key_id", "secret_access_key"])
def test_a_required_field_left_out(missing: str) -> None:
    document = {"access_key_id": KEY_ID, "secret_access_key": SECRET}
    del document[missing]
    assert refused(document).detail == f"{missing}: missing"


@pytest.mark.parametrize(
    ("field", "value", "detail"),
    [
        ("access_key_id", "AKIAFANGWERT", "access_key_id: not the form of a key ID"),
        ("access_key_id", "AKIA-FANGWERT-000001", "access_key_id: not the form of a key ID"),
        ("access_key_id", "AKIAFANGWERT" + "0" * 200, "access_key_id: not the form of a key ID"),
        ("access_key_id", 12345678901234567, "access_key_id: want text"),
        ("secret_access_key", "fangwert secret with spaces", "secret_access_key: not the form of a secret key"),
        ("secret_access_key", "fangwert", "secret_access_key: not the form of a secret key"),
        ("secret_access_key", "fangwert\u00e9" * 4, "secret_access_key: not the form of a secret key"),
        ("secret_access_key", ["fangwert"], "secret_access_key: want text"),
        ("expires_on", "31.12.2099", "expires_on: want a day as YYYY-MM-DD"),
        ("expires_on", "2099-02-30", "expires_on: want a day as YYYY-MM-DD"),
        ("expires_on", "2020-01-01", "expires_on: the key has expired"),
        ("expires_on", 20990101, "expires_on: want text"),
    ],
)
def test_a_field_of_another_form_is_named_never_shown(field: str, value: object, detail: str) -> None:
    document = {"access_key_id": KEY_ID, "secret_access_key": SECRET} | {field: value}
    caught = refused(document)
    assert (caught.status, caught.detail) == (422, detail)
