"""The check of a key (M5-46 plan §4): one signed ``GET`` of one byte, and how each answer counts (§4.2, G4 = 1)."""

from __future__ import annotations

import asyncio
import logging
import traceback

import httpx
import pytest

from earthx.gateway import Policy
from earthx.gateway.client import Gateway
from earthx.readers import key_check
from earthx.readers.credential import Credential
from earthx.readers.key_check import KeyCheckResult, KeyState, check_key
from tests.canaries import found_in
from tests.earthx.readers.keyed_support import FOREIGN, KEY_HOST, PROVIDER, REGION, keyed_policy
from tests.s3_fixture import S3Fixture

pytestmark = pytest.mark.anyio

KEY_ID = "AKIAFANGWERTPRUEF001"
SECRET = "fangwert/pruefung+secret000000000000000"
CANARIES = (KEY_ID, SECRET)
CHECK = "/probe-bucket/check.bin"
URL = f"https://{KEY_HOST}{CHECK}"


def _fixture() -> S3Fixture:
    fixture = S3Fixture(secrets={KEY_ID: SECRET}, message=f"no for {KEY_ID} {SECRET}")
    fixture.put(KEY_HOST, CHECK, b"\x00" * 1024, KEY_ID)
    return fixture


def _credential(key: str = KEY_ID, secret: str = SECRET) -> Credential:
    return Credential(PROVIDER, "s3", {"access_key_id": key, "secret_access_key": secret})


async def _check(
    fixture: S3Fixture,
    credential: Credential | None = None,
    policy: Policy | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> KeyCheckResult:
    async def no_sleep(_: float) -> None:
        return None

    async with Gateway(
        policy or keyed_policy(),
        transport=transport or fixture.transport(),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=no_sleep,
    ) as gateway:
        return await check_key(credential or _credential(), URL, region=REGION, gateway=gateway)


async def test_a_valid_key_costs_one_request_of_one_byte() -> None:
    fixture = _fixture()
    assert await _check(fixture) == KeyCheckResult(KeyState.VALID, "ok")
    (seen,) = fixture.seen
    assert (seen.method, seen.headers["range"], seen.key_id, seen.sent_bytes) == ("GET", "bytes=0-0", KEY_ID, 1)


@pytest.mark.parametrize(
    ("credential", "expected"),
    [
        (
            Credential(PROVIDER, "s3", {"access_key_id": "AKIAUNBEKANNT0000001", "secret_access_key": SECRET}),
            KeyCheckResult(KeyState.INVALID, "invalid_key_id"),
        ),
        (
            Credential(PROVIDER, "s3", {"access_key_id": KEY_ID, "secret_access_key": "geloescht-0000"}),
            KeyCheckResult(KeyState.INVALID, "signature"),
        ),
    ],
)
async def test_the_two_codes_of_a_key_the_provider_does_not_accept(
    credential: Credential, expected: KeyCheckResult
) -> None:
    assert await _check(_fixture(), credential) == expected


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ((403, {}, b"<Error><Code>AccessDenied</Code></Error>"), "denied"),
        ((403, {}, b""), "status_4xx"),
        ((403, {}, b"<Error><Code>AllAccessDisabled</Code></Error>"), "status_4xx"),
        ((401, {}, b""), "status_4xx"),
        ((400, {}, b"<Error><Code>AuthorizationHeaderMalformed</Code></Error>"), "status_4xx"),
        ((404, {}, b"<Error><Code>NoSuchKey</Code></Error>"), "object_missing"),
        ((404, {}, b"<Error><Code>NoSuchBucket</Code></Error>"), "object_missing"),
        ((429, {"retry-after": "1"}, b""), "rate_limited"),
        ((500, {}, b""), "source_5xx"),
        ((503, {}, b"<Error><Code>SlowDown</Code></Error>"), "source_5xx"),
        ((301, {}, b"<Error><Code>PermanentRedirect</Code></Error>"), "status_other"),
        ((302, {"location": f"https://{FOREIGN}/x"}, b""), "redirected"),
        ((302, {"location": "https://evil.example.invalid/x"}, b""), "gateway"),
        ((304, {}, b""), "status_other"),
    ],
)
async def test_everything_else_keeps_the_key(answer: tuple[int, dict[str, str], bytes], reason: str) -> None:
    fixture = _fixture()
    status, headers, body = answer
    fixture.answers[CHECK] = (status, headers, body.replace(b"</Code>", f"</Code><Message>{SECRET}</Message>".encode()))
    fixture.hosts[FOREIGN] = (206, {"content-range": "bytes 0-0/1"}, b"x")
    assert await _check(fixture) == KeyCheckResult(KeyState.UNAVAILABLE, reason)
    assert len(fixture.requests_to(KEY_HOST)) == 1, "one attempt, no retry"
    assert all("authorization" not in seen.headers for seen in fixture.requests_to(FOREIGN))


async def test_a_whole_file_instead_of_one_byte_is_still_a_valid_key() -> None:
    fixture = _fixture()
    fixture.objects[(KEY_HOST, CHECK)] = (b"\x00" * 10_000_000, frozenset({KEY_ID}))
    fixture.answers.clear()

    def whole(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x00" * 10_000_000)

    assert await _check(fixture, transport=httpx.MockTransport(whole)) == KeyCheckResult(KeyState.VALID, "ok")


async def test_an_error_body_of_ten_megabytes() -> None:
    def huge(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, content=b"<Error><Code>InvalidAccessKeyId</Code></Error>" + b" " * 10_000_000)

    result = await _check(_fixture(), transport=httpx.MockTransport(huge))
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "gateway")


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (httpx.ConnectError("refused"), "unreachable"),
        (httpx.ReadTimeout("slow"), "timeout"),
    ],
)
async def test_no_answer(error: Exception, reason: str) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error

    assert await _check(_fixture(), transport=httpx.MockTransport(fail)) == KeyCheckResult(KeyState.UNAVAILABLE, reason)


async def test_a_source_slower_than_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(key_check, "CHECK_TIMEOUT_S", 0.05)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(206, headers={"content-range": "bytes 0-0/1"}, content=b"x")

    result = await _check(_fixture(), transport=httpx.MockTransport(slow))
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "timeout")


async def test_a_check_object_off_the_key_hosts_is_never_signed() -> None:
    fixture = _fixture()
    result = await _check(fixture, policy=keyed_policy(key_hosts={}))
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "denied")
    assert "authorization" not in fixture.seen[0].headers


async def test_nothing_of_the_key_in_the_log_or_the_result(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    for credential in (_credential(), _credential(secret="geloescht-0000"), _credential("AKIAUNBEKANNT0000001")):
        result = await _check(_fixture(), credential)
        assert not found_in(repr(result), CANARIES)
    text = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(text, CANARIES)
    assert any(getattr(record, "gateway_kind", None) == "key_check" for record in caplog.records)


async def test_an_unexpected_failure_is_not_swallowed() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise ValueError("a bug in our code")

    with pytest.raises(ValueError) as caught:
        await _check(_fixture(), transport=httpx.MockTransport(broken))
    assert not found_in("".join(traceback.format_exception(caught.value)), CANARIES)
