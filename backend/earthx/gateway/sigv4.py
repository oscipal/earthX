"""Signature Version 4 of AWS for reads from S3 (adr/0034 §5.4, M5-46 plan §3.2, G2 = 1).

``hmac`` and ``hashlib`` of the standard library, so that no process that reads with a key loads botocore. Only what a
read needs: the canonical request of a method, a path and its headers, the string to sign and the ``Authorization``
value. No query string (the gateway signs no request that has one), no presigned URL, no chunked upload. The path is
encoded once per byte and never normalized, as S3 wants it. Checked against AWS's own test suite (vendored from botocore
under Apache-2.0, ``tests/fixtures/sigv4``) and against botocore as a second oracle.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import NoReturn

ALGORITHM = "AWS4-HMAC-SHA256"
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"
#: The request headers the gateway sets for a signed request and never takes from a caller (plan §3.2).
SIGNED_HEADER_NAMES = frozenset({"authorization", "x-amz-date", "x-amz-content-sha256", "x-amz-security-token"})

_UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_SPACES = re.compile(r"\s+")
#: A provider of ``providers.yaml`` (the same form as ``catalog.providers.PROVIDER_ID``; gateway imports nothing above).
PROVIDER_ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
_REGION = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
# A key ID and a secret are printable ASCII without spaces; anything else is a typo or something that is no key.
_KEY_PART = re.compile(r"[!-~]{1,128}")


def uri_encode_path(path: str) -> str:
    """The canonical URI of S3: every byte of the UTF-8 path outside the unreserved set as ``%XX``, ``/`` kept."""
    return "".join(chr(b) if b in _UNRESERVED or b == 0x2F else f"%{b:02X}" for b in path.encode("utf-8"))


def canonical_request(
    method: str,
    canonical_uri: str,
    headers: Iterable[tuple[str, str]],
    payload_hash: str,
    canonical_query: str = "",
) -> tuple[str, str]:
    """The canonical request and its list of signed headers.

    Header names in lower case and sorted; the values of a name joined by ``,`` in the order given, each trimmed and
    with every run of whitespace reduced to one space.
    """
    grouped: dict[str, list[str]] = {}
    for name, value in headers:
        grouped.setdefault(name.strip().lower(), []).append(_SPACES.sub(" ", value.strip()))
    names = sorted(grouped)
    canonical_headers = "".join(f"{name}:{','.join(grouped[name])}\n" for name in names)
    signed_headers = ";".join(names)
    request = "\n".join([method, canonical_uri, canonical_query, canonical_headers, signed_headers, payload_hash])
    return request, signed_headers


def credential_scope(day: str, region: str, service: str) -> str:
    return f"{day}/{region}/{service}/aws4_request"


def string_to_sign(amz_date: str, scope: str, request: str) -> str:
    return "\n".join([ALGORITHM, amz_date, scope, hashlib.sha256(request.encode("utf-8")).hexdigest()])


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


def signature(secret_access_key: str, day: str, region: str, service: str, to_sign: str) -> str:
    key = _hmac(("AWS4" + secret_access_key).encode("utf-8"), day)
    for part in (region, service, "aws4_request"):
        key = _hmac(key, part)
    return hmac.new(key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()


def authorization(
    access_key_id: str,
    secret_access_key: str,
    *,
    amz_date: str,
    region: str,
    service: str,
    request: str,
    signed_headers: str,
) -> str:
    """The value of ``Authorization`` for a canonical request made at ``amz_date`` (``YYYYMMDDTHHMMSSZ``)."""
    day = amz_date[:8]
    scope = credential_scope(day, region, service)
    signed = signature(secret_access_key, day, region, service, string_to_sign(amz_date, scope, request))
    return f"{ALGORITHM} Credential={access_key_id}/{scope}, SignedHeaders={signed_headers}, Signature={signed}"


class S3Signing:
    """What the gateway needs to sign a read for one provider: bare strings, no type from above (plan §3.1).

    Built by ``readers`` per request from a ``Credential``. Its ``repr`` names only the provider; it cannot be pickled,
    copied or compared by value, so its key cannot travel into a cache key, a child process or a log.
    """

    __slots__ = ("_access_key_id", "_provider", "_region", "_secret_access_key")

    def __init__(self, provider: str, access_key_id: str, secret_access_key: str, region: str) -> None:
        if not isinstance(provider, str) or not PROVIDER_ID.fullmatch(provider):
            raise ValueError("provider is the id of a provider of providers.yaml")
        if not isinstance(region, str) or not _REGION.fullmatch(region):
            raise ValueError("region is a short code of lower-case letters, digits and -")
        for value in (access_key_id, secret_access_key):
            if not isinstance(value, str) or not _KEY_PART.fullmatch(value):
                # Never the value: it is a key, or a typo of one.
                raise ValueError("a key ID and a secret are 1 to 128 printable characters without spaces")
        self._provider = provider
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._region = region

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def region(self) -> str:
        return self._region

    def __repr__(self) -> str:
        return f"S3Signing({self._provider})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return format(repr(self), spec)

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return id(self)

    def _refuse(self, *_: object) -> NoReturn:
        raise TypeError("S3Signing cannot be pickled or copied")

    __reduce__ = __reduce_ex__ = __getstate__ = __copy__ = __deepcopy__ = _refuse

    def headers(self, method: str, host: str, path: str, *, now: datetime | None = None) -> tuple[str, dict[str, str]]:
        """The canonical path to send and the headers that sign ``method`` on ``host`` and ``path`` (decoded).

        The payload stays unsigned (``UNSIGNED-PAYLOAD``, as GDAL and botocore read); ``Range`` is not signed.
        """
        amz_date = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
        canonical_uri = uri_encode_path(path)
        signed = [("host", host), ("x-amz-content-sha256", UNSIGNED_PAYLOAD), ("x-amz-date", amz_date)]
        request, signed_headers = canonical_request(method, canonical_uri, signed, UNSIGNED_PAYLOAD)
        value = authorization(
            self._access_key_id,
            self._secret_access_key,
            amz_date=amz_date,
            region=self._region,
            service="s3",
            request=request,
            signed_headers=signed_headers,
        )
        return canonical_uri, {
            "Authorization": value,
            "x-amz-content-sha256": UNSIGNED_PAYLOAD,
            "x-amz-date": amz_date,
        }
