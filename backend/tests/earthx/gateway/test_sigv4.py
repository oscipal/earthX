"""The signer of the gateway (M5-46 plan §3.2, G2 = 1): AWS's own test vectors, then botocore as a second oracle."""

from __future__ import annotations

import copy
import hashlib
import json
import pickle
from datetime import UTC, datetime
from pathlib import Path

import botocore.auth
import pytest
from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

from earthx.gateway.sigv4 import (
    UNSIGNED_PAYLOAD,
    S3Signing,
    authorization,
    canonical_request,
    credential_scope,
    string_to_sign,
    uri_encode_path,
)

SUITE = Path(__file__).parents[2] / "fixtures" / "sigv4" / "aws4_testsuite"
# The suite's public example values (its README), no key of any account.
SUITE_KEY_ID = "AKIDEXAMPLE"
SUITE_SECRET = "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"
SUITE_DATE = "20150830T123600Z"

KEY_ID = "AKIAFANGWERTSIGV4001"
SECRET = "fangwert/sigv4+secret0000000000000000000"


def _parse(raw: str) -> tuple[str, str, list[tuple[str, str]], bytes]:
    head, _, body = raw.partition("\n\n")
    lines = head.split("\n")
    method, rest = lines[0].split(" ", 1)
    path = rest.rsplit(" ", 1)[0]
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        if line[:1] in {" ", "\t"}:  # a folded line continues the header before it
            name, value = headers[-1]
            headers[-1] = (name, f"{value} {line.strip()}")
        else:
            name, value = line.split(":", 1)
            headers.append((name, value))
    return method, path, headers, body.encode("utf-8")


CASES = sorted(path.name for path in SUITE.iterdir() if path.is_dir())


def test_the_suite_is_there() -> None:
    assert len(CASES) >= 12
    assert (SUITE.parent / "LICENSE.txt").is_file() and (SUITE.parent / "NOTICE").is_file()


@pytest.mark.parametrize("case", CASES)
def test_signer_matches_the_aws_test_suite(case: str) -> None:
    folder = SUITE / case
    method, path, headers, body = _parse((folder / f"{case}.req").read_text(encoding="utf-8"))
    request, signed_headers = canonical_request(
        method, uri_encode_path(path), headers, hashlib.sha256(body).hexdigest()
    )
    assert request == (folder / f"{case}.creq").read_text(encoding="utf-8")
    scope = credential_scope(SUITE_DATE[:8], "us-east-1", "service")
    assert string_to_sign(SUITE_DATE, scope, request) == (folder / f"{case}.sts").read_text(encoding="utf-8")
    value = authorization(
        SUITE_KEY_ID,
        SUITE_SECRET,
        amz_date=SUITE_DATE,
        region="us-east-1",
        service="service",
        request=request,
        signed_headers=signed_headers,
    )
    assert value == (folder / f"{case}.authz").read_text(encoding="utf-8")


class _Unsigned(S3SigV4Auth):
    """botocore's S3 signer with the payload unsigned, as the gateway reads (``UNSIGNED-PAYLOAD``)."""

    def _should_sha256_sign_payload(self, request: AWSRequest) -> bool:
        return False


def _botocore(path: str, host: str, when: datetime, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(botocore.auth, "get_current_datetime", lambda: when)
    # Without Range: botocore signs every header, the gateway leaves Range unsigned (plan §3.2), as GDAL does.
    request = AWSRequest(method="GET", url=f"https://{host}{uri_encode_path(path)}")
    _Unsigned(Credentials(KEY_ID, SECRET), "s3", "default").add_auth(request)
    return request.headers["Authorization"]


@pytest.mark.parametrize(
    "path",
    [
        "/bucket/key.tif",
        "/bucket/a b/c.tif",
        "/bucket/a+b%c.tif",
        "/bucket/ሴ/ü.tif",
        "/bucket//double/slash.tif",
        "/bucket/-._~!$&'()*,;=:@.tif",
    ],
)
@pytest.mark.parametrize("when", [datetime(2026, 12, 19, 23, 59, 59, tzinfo=UTC), datetime(2026, 12, 20, tzinfo=UTC)])
def test_s3_signing_matches_botocore(path: str, when: datetime, monkeypatch: pytest.MonkeyPatch) -> None:
    signing = S3Signing("probe", KEY_ID, SECRET, "default")
    canonical, headers = signing.headers("GET", "data.example.invalid", path, now=when)
    assert canonical == uri_encode_path(path)
    assert headers["Authorization"] == _botocore(path, "data.example.invalid", when, monkeypatch)
    assert headers["x-amz-date"] == when.strftime("%Y%m%dT%H%M%SZ")
    assert headers["x-amz-content-sha256"] == UNSIGNED_PAYLOAD


def test_s3_example_of_the_aws_documentation() -> None:
    """The GET with ``Range`` of the S3 documentation ("Signature calculations for the Authorization header"): virtual
    host, empty payload hash, public example key."""
    key_id, secret = "AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    empty = hashlib.sha256(b"").hexdigest()
    headers = [
        ("host", "examplebucket.s3.amazonaws.com"),
        ("range", "bytes=0-9"),
        ("x-amz-content-sha256", empty),
        ("x-amz-date", "20130524T000000Z"),
    ]
    request, signed_headers = canonical_request("GET", "/test.txt", headers, empty)
    value = authorization(
        key_id,
        secret,
        amz_date="20130524T000000Z",
        region="us-east-1",
        service="s3",
        request=request,
        signed_headers=signed_headers,
    )
    assert value.endswith("Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")
    assert signed_headers == "host;range;x-amz-content-sha256;x-amz-date"


def test_s3_signing_prints_only_its_provider() -> None:
    signing = S3Signing("probe", KEY_ID, SECRET, "default")
    for text in (repr(signing), str(signing), f"{signing}", f"{signing!r:>30}", f"{[signing]}"):
        assert "probe" in text
        assert KEY_ID not in text and SECRET not in text and "sigv4" not in text.lower()
    assert signing.provider == "probe" and signing.region == "default"
    assert not hasattr(signing, "__dict__")


@pytest.mark.parametrize(
    "use",
    [
        pickle.dumps,
        copy.copy,
        copy.deepcopy,
        lambda value: json.dumps(value),
        lambda value: json.dumps({"key": value}, default=vars),
    ],
)
def test_s3_signing_does_not_travel(use) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(TypeError) as caught:
        use(S3Signing("probe", KEY_ID, SECRET, "default"))
    assert KEY_ID not in str(caught.value) and SECRET not in str(caught.value)


def test_s3_signing_compares_by_identity() -> None:
    one, two = S3Signing("probe", KEY_ID, SECRET, "default"), S3Signing("probe", KEY_ID, SECRET, "default")
    assert one == one and one != two and hash(one) != hash(two)


@pytest.mark.parametrize(
    ("provider", "key_id", "secret", "region"),
    [
        ("", KEY_ID, SECRET, "default"),
        ("Probe", KEY_ID, SECRET, "default"),
        ("probe", "", SECRET, "default"),
        ("probe", KEY_ID, "", "default"),
        ("probe", "AKIA FANGWERT", SECRET, "default"),
        ("probe", KEY_ID, SECRET + "\n", "default"),
        ("probe", KEY_ID, "x" * 129, "default"),
        ("probe", KEY_ID, "geheimnis-ä", "default"),
        ("probe", KEY_ID, SECRET, ""),
        ("probe", KEY_ID, SECRET, "eu central"),
        ("probe", KEY_ID, SECRET, "../default"),
        ("probe", None, SECRET, "default"),
        ("probe", KEY_ID, b"secret", "default"),
    ],
)
def test_s3_signing_refuses_what_is_no_key(provider, key_id, secret, region) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError) as caught:
        S3Signing(provider, key_id, secret, region)
    assert SECRET not in str(caught.value) and KEY_ID not in str(caught.value)
