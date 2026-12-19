"""Sealing the users' keys and the instance key S29 (M5-45 plan §2.3, §3; adr/0034 §5.2, T12)."""

from __future__ import annotations

import pickle

import pytest

from earthx.identity.user_keys import (
    InstanceKeys,
    Sealed,
    Secret,
    device_key,
    new_device_key,
    parse_instance_keys,
    seal,
    unseal,
)

ONE = "1 " + "a1" * 32
TWO = "2 " + "b2" * 32
DEVICE = bytes(range(32))
BINDING = {"account_id": "AAAAAAAAAAAAAAAAAAAAAA", "provider": "example", "kind": "s3"}


def keys(*lines: str) -> InstanceKeys:
    loaded = parse_instance_keys("\n".join(lines))
    assert loaded is not None
    return loaded


class TestInstanceKeys:
    def test_the_highest_version_seals(self) -> None:
        loaded = keys(ONE, TWO)
        assert loaded.current == 2 and sorted(loaded.keys) == [1, 2]
        assert "a1" not in repr(loaded) and "b2" not in repr(loaded)

    @pytest.mark.parametrize("text", ["", "\n", "  \n\n"])
    def test_an_empty_file_is_off(self, text: str) -> None:
        assert parse_instance_keys(text) is None

    @pytest.mark.parametrize(
        "text",
        [
            "a1" * 32,
            "0 " + "a1" * 32,
            "10000 " + "a1" * 32,
            "1 " + "a1" * 31,
            "1 " + "A1" * 32,
            "1  " + "a1" * 32,
            "1 " + "a1" * 32 + " x",
            f"{ONE}\n1 " + "c3" * 32,
            f"{ONE}\n2 " + "a1" * 32,
            f"{ONE}\n{TWO}\n3 " + "c3" * 32 + "\n4 " + "d4" * 32,
        ],
    )
    def test_another_form_is_refused_without_its_value(self, text: str) -> None:
        with pytest.raises(ValueError) as refused:
            parse_instance_keys(text)
        assert "a1a1" not in str(refused.value) and "b2b2" not in str(refused.value)


class TestSecret:
    def test_a_secret_shows_nowhere(self) -> None:
        secret = Secret("fangwert-secret")
        assert "fangwert" not in f"{secret} {secret!r} {secret:>20} {[secret]} {dict(a=secret)}"
        assert secret.reveal() == "fangwert-secret"

    def test_a_secret_is_not_pickled(self) -> None:
        with pytest.raises(TypeError):
            pickle.dumps(Secret("fangwert-secret"))


class TestDeviceKey:
    def test_a_new_cookie_is_32_bytes(self) -> None:
        value = new_device_key()
        assert len(value) == 43 and device_key(value) is not None and len(device_key(value)) == 32
        assert new_device_key() != value

    @pytest.mark.parametrize("value", [None, "", "x" * 42, "x" * 44, "x" * 42 + "!", "a b" + "c" * 40])
    def test_anything_else_is_no_cookie(self, value) -> None:
        assert device_key(value) is None


class TestSeal:
    def test_a_sealed_key_opens_with_the_same_browser_and_binding(self) -> None:
        loaded = keys(ONE)
        sealed = seal(loaded, DEVICE, plaintext=b'{"a": "fangwert"}', **BINDING)
        assert b"fangwert" not in sealed.sealed and sealed.version == 1
        assert len(sealed.nonce) == 12 and len(sealed.salt) == 32
        assert unseal(loaded, DEVICE, row=sealed, **BINDING) == b'{"a": "fangwert"}'
        assert "fangwert" not in repr(sealed)

    def test_salt_and_nonce_are_new_every_time(self) -> None:
        loaded = keys(ONE)
        first, second = (seal(loaded, DEVICE, plaintext=b"same", **BINDING) for _ in range(2))
        assert first.nonce != second.nonce and first.salt != second.salt and first.sealed != second.sealed

    @pytest.mark.parametrize(
        "change",
        [{"account_id": "BBBBBBBBBBBBBBBBBBBBBB"}, {"provider": "other"}, {"kind": "s4"}],
    )
    def test_a_row_moved_to_another_account_provider_or_kind_opens_for_nobody(self, change) -> None:
        loaded = keys(ONE)
        sealed = seal(loaded, DEVICE, plaintext=b"x", **BINDING)
        assert unseal(loaded, DEVICE, row=sealed, **(BINDING | change)) is None

    def test_another_browser_or_another_instance_key_opens_nothing(self) -> None:
        sealed = seal(keys(ONE), DEVICE, plaintext=b"x", **BINDING)
        assert unseal(keys(ONE), bytes(32), row=sealed, **BINDING) is None
        assert unseal(keys("1 " + "c3" * 32), DEVICE, row=sealed, **BINDING) is None
        assert unseal(keys(TWO), DEVICE, row=sealed, **BINDING) is None

    def test_a_changed_byte_or_version_opens_nothing(self) -> None:
        loaded = keys(ONE, TWO)
        sealed = seal(loaded, DEVICE, plaintext=b"x", **BINDING)
        flipped = bytes([sealed.sealed[0] ^ 1]) + sealed.sealed[1:]
        assert unseal(loaded, DEVICE, row=Sealed(flipped, sealed.nonce, sealed.salt, 2), **BINDING) is None
        assert unseal(loaded, DEVICE, row=Sealed(sealed.sealed, sealed.nonce, sealed.salt, 1), **BINDING) is None
