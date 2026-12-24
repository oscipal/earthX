"""Sealing the keys of the users (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §2.3, §3; adr/0034 §5.2; adr/0043 §7.2).

A key is sealed with AES-256-GCM under a data key that HKDF-SHA256 derives from the instance key alone (S29, a file
under the secrets of the server), bound to account, provider, kind and version of the instance key; the same binding is
the additional data of GCM. The key belongs to the account, not to a browser (decision of 2026-12-19): every browser of
the account sees it, and without the file a row opens for nobody. Salt and nonce are new at every sealing. The values
of a key live only in :class:`Secret`, which never shows them.
"""

from __future__ import annotations

import hmac
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CONTEXT = b"earthx/user-key/2"
#: The context of the grant of a run (M5-48): another use of the instance key, another derived key.
GRANT_CONTEXT = b"earthx/run-grant/1"
NONCE_BYTES = 12
SALT_BYTES = 32
MAX_VERSIONS = 3
_LINE = re.compile(r"([1-9][0-9]{0,3}) ([0-9a-f]{64})")


class Secret:
    """One value of a key: shown as ``***`` wherever it is printed, logged or formatted; never pickled."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('***')"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce__(self):
        raise TypeError("a Secret is not pickled")


@dataclass(frozen=True)
class InstanceKeys:
    """The versions of the instance key; the highest seals, every one opens (§3.2)."""

    keys: Mapping[int, bytes] = field(repr=False)

    @property
    def current(self) -> int:
        return max(self.keys)

    def __repr__(self) -> str:
        return f"InstanceKeys(versions={sorted(self.keys)})"


def parse_instance_keys(text: str) -> InstanceKeys | None:
    """The keys of the file S29, ``None`` for an empty file (keys off). A :class:`ValueError` names the fault, never a
    value: one to three lines ``<version> <64 of 0-9a-f>``, each version and each key once."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    if len(lines) > MAX_VERSIONS:
        raise ValueError(f"at most {MAX_VERSIONS} lines")
    keys: dict[int, bytes] = {}
    for line in lines:
        match = _LINE.fullmatch(line)
        if match is None:
            raise ValueError("want lines '<version 1-9999> <64 characters of 0-9a-f>'")
        version, key = int(match[1]), bytes.fromhex(match[2])
        if version in keys or key in keys.values():
            raise ValueError("a version or a key comes twice")
        keys[version] = key
    return InstanceKeys(MappingProxyType(keys))


@dataclass(frozen=True)
class Sealed:
    sealed: bytes = field(repr=False)
    nonce: bytes = field(repr=False)
    salt: bytes = field(repr=False)
    version: int


def _binding(account_id: str, provider: str, kind: str, version: int) -> bytes:
    return b"\x00".join((CONTEXT, account_id.encode(), provider.encode(), kind.encode(), str(version).encode()))


def _data_key(instance: bytes, salt: bytes, binding: bytes) -> AESGCM:
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=binding).derive(instance)
    return AESGCM(derived)


def seal(keys: InstanceKeys, *, account_id: str, provider: str, kind: str, plaintext: bytes) -> Sealed:
    version = keys.current
    salt, nonce = os.urandom(SALT_BYTES), os.urandom(NONCE_BYTES)
    binding = _binding(account_id, provider, kind, version)
    sealed = _data_key(keys.keys[version], salt, binding).encrypt(nonce, plaintext, binding)
    return Sealed(sealed, nonce, salt, version)


def unseal(keys: InstanceKeys, *, account_id: str, provider: str, kind: str, row: Sealed) -> bytes | None:
    """The plaintext, or ``None`` when this file or this binding cannot open the row."""
    instance = keys.keys.get(row.version)
    if instance is None:
        return None
    binding = _binding(account_id, provider, kind, row.version)
    try:
        return _data_key(instance, row.salt, binding).decrypt(row.nonce, row.sealed, binding)
    except InvalidTag:
        return None


def _grant_key(instance: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=GRANT_CONTEXT).derive(instance)


def _grant_message(account_id: str, provider: str, until: int) -> bytes:
    return b"\x00".join((GRANT_CONTEXT, account_id.encode(), provider.encode(), str(until).encode()))


def grant(keys: InstanceKeys, *, account_id: str, provider: str, until: int) -> bytes:
    """What `api` signs when it accepts an order that reads with the key of ``account_id`` for ``provider``, valid until
    ``until`` (seconds since the epoch, UTC): an HMAC-SHA256 under a key derived from the current instance key
    (M5-48 plan §2.1). Only a holder of the instance key can make one; a row of the queue without it opens no key."""
    return hmac.new(_grant_key(keys.keys[keys.current]), _grant_message(account_id, provider, until), "sha256").digest()


def grant_holds(keys: InstanceKeys, *, account_id: str, provider: str, until: int, signed: bytes) -> bool:
    """Whether ``signed`` is the grant of :func:`grant` for these values under one of the versions of the file."""
    message = _grant_message(account_id, provider, until)
    return any(
        hmac.compare_digest(hmac.new(_grant_key(instance), message, "sha256").digest(), signed)
        for instance in keys.keys.values()
    )
