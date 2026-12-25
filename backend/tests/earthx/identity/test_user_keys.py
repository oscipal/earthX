"""Sealing the users' keys and the instance key S29 (M5-45 plan §2.3, §3; adr/0034 §5.2, T12)."""

from __future__ import annotations

import pickle

import pytest

from earthx.identity.user_keys import (
    InstanceKeys,
    Sealed,
    Secret,
    grant,
    grant_holds,
    parse_instance_keys,
    seal,
    unseal,
)

ONE = "1 " + "a1" * 32
TWO = "2 " + "b2" * 32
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


class TestSeal:
    def test_a_sealed_key_opens_with_the_file_and_the_same_binding_alone(self) -> None:
        loaded = keys(ONE)
        sealed = seal(loaded, plaintext=b'{"a": "fangwert"}', **BINDING)
        assert b"fangwert" not in sealed.sealed and sealed.version == 1
        assert len(sealed.nonce) == 12 and len(sealed.salt) == 32
        assert unseal(loaded, row=sealed, **BINDING) == b'{"a": "fangwert"}'
        assert "fangwert" not in repr(sealed)

    def test_salt_and_nonce_are_new_every_time(self) -> None:
        loaded = keys(ONE)
        first, second = (seal(loaded, plaintext=b"same", **BINDING) for _ in range(2))
        assert first.nonce != second.nonce and first.salt != second.salt and first.sealed != second.sealed

    @pytest.mark.parametrize(
        "change",
        [{"account_id": "BBBBBBBBBBBBBBBBBBBBBB"}, {"provider": "other"}, {"kind": "s4"}],
    )
    def test_a_row_moved_to_another_account_provider_or_kind_opens_for_nobody(self, change) -> None:
        loaded = keys(ONE)
        sealed = seal(loaded, plaintext=b"x", **BINDING)
        assert unseal(loaded, row=sealed, **(BINDING | change)) is None

    def test_another_instance_key_opens_nothing(self) -> None:
        sealed = seal(keys(ONE), plaintext=b"x", **BINDING)
        assert unseal(keys(ONE), row=sealed, **BINDING) == b"x"
        assert unseal(keys("1 " + "c3" * 32), row=sealed, **BINDING) is None
        assert unseal(keys(TWO), row=sealed, **BINDING) is None

    def test_a_changed_byte_or_version_opens_nothing(self) -> None:
        loaded = keys(ONE, TWO)
        sealed = seal(loaded, plaintext=b"x", **BINDING)
        flipped = bytes([sealed.sealed[0] ^ 1]) + sealed.sealed[1:]
        assert unseal(loaded, row=Sealed(flipped, sealed.nonce, sealed.salt, 2), **BINDING) is None
        assert unseal(loaded, row=Sealed(sealed.sealed, sealed.nonce, sealed.salt, 1), **BINDING) is None


class TestGrants:
    """What `api` signs when it accepts an order that reads with a key (M5-48 plan §2.1)."""

    GRANT = {"account_id": "AAAAAAAAAAAAAAAAAAAAAA", "provider": "example", "until": 1_900_000_000}

    def test_a_grant_holds_for_what_it_was_made_for(self) -> None:
        signed = grant(keys(ONE), **self.GRANT)
        assert len(signed) == 32 and grant_holds(keys(ONE), **self.GRANT, signed=signed)

    @pytest.mark.parametrize(
        "change", [{"account_id": "BBBBBBBBBBBBBBBBBBBBBB"}, {"provider": "other"}, {"until": 1_900_000_001}]
    )
    def test_a_grant_moved_to_another_account_provider_or_term_holds_for_nothing(self, change) -> None:
        signed = grant(keys(ONE), **self.GRANT)
        assert not grant_holds(keys(ONE), **(self.GRANT | change), signed=signed)

    def test_another_instance_key_holds_no_grant(self) -> None:
        assert not grant_holds(keys(TWO), **self.GRANT, signed=grant(keys(ONE), **self.GRANT))

    def test_a_grant_of_an_older_version_holds_after_a_new_one_came(self) -> None:
        signed = grant(keys(ONE), **self.GRANT)
        assert grant_holds(keys(ONE, TWO), **self.GRANT, signed=signed)
        assert grant(keys(ONE, TWO), **self.GRANT) != signed

    def test_the_grant_is_not_the_sealing_key(self) -> None:
        """A grant is an HMAC under a key derived for it alone: it says nothing of the key that seals."""
        signed = grant(keys(ONE), **self.GRANT)
        assert bytes.fromhex("a1" * 32) not in signed and not grant_holds(keys(ONE), **self.GRANT, signed=b"\0" * 32)
