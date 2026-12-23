"""The check of a key (M5-46 plan §4; M5-47 plan §3.11): up to five signed ``GET`` of one byte, each over a connection
of its own, and how each answer counts (M5-46 §4.2, G4 = 1; M5-47 H22, H23, H26)."""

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
    **options: object,
) -> KeyCheckResult:
    async def no_sleep(_: float) -> None:
        return None

    async with Gateway(
        policy or keyed_policy(),
        transport=transport or fixture.transport(),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=no_sleep,
    ) as gateway:
        return await check_key(credential or _credential(), URL, region=REGION, gateway=gateway, **options)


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
            KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", 5),
        ),
        (
            Credential(PROVIDER, "s3", {"access_key_id": KEY_ID, "secret_access_key": "geloescht-0000"}),
            KeyCheckResult(KeyState.INVALID, "signature", 1),
        ),
    ],
)
async def test_the_two_codes_of_a_key_the_provider_does_not_accept(
    credential: Credential, expected: KeyCheckResult
) -> None:
    """An unknown key is tried five times and stays unknown; a rejected one ends the check at once (H22)."""
    fixture = _fixture()
    assert await _check(fixture, credential) == expected
    assert len(fixture.requests_to(KEY_HOST)) == expected.attempts


@pytest.mark.parametrize(
    ("answer", "reason", "attempts"),
    [
        ((403, {}, b"<Error><Code>AccessDenied</Code></Error>"), "denied", 1),
        ((403, {}, b""), "status_4xx", 1),
        ((403, {}, b"<Error><Code>AllAccessDisabled</Code></Error>"), "status_4xx", 1),
        ((401, {}, b""), "status_4xx", 1),
        ((400, {}, b"<Error><Code>AuthorizationHeaderMalformed</Code></Error>"), "status_4xx", 1),
        ((404, {}, b"<Error><Code>NoSuchKey</Code></Error>"), "object_missing", 1),
        ((404, {}, b"<Error><Code>NoSuchBucket</Code></Error>"), "object_missing", 1),
        ((429, {"retry-after": "1"}, b""), "rate_limited", 1),
        ((500, {}, b""), "source_5xx", 5),
        ((503, {}, b"<Error><Code>SlowDown</Code></Error>"), "source_5xx", 5),
        ((301, {}, b"<Error><Code>PermanentRedirect</Code></Error>"), "status_other", 1),
        ((302, {"location": f"https://{FOREIGN}/x"}, b""), "redirected", 1),
        ((302, {"location": "https://evil.example.invalid/x"}, b""), "gateway", 1),
        ((304, {}, b""), "status_other", 1),
    ],
)
async def test_everything_else_keeps_the_key(
    answer: tuple[int, dict[str, str], bytes], reason: str, attempts: int
) -> None:
    """A ``5xx`` is tried again; an answer that would only repeat itself, or a ``429``, ends the check at once."""
    fixture = _fixture()
    status, headers, body = answer
    fixture.answers[CHECK] = (status, headers, body.replace(b"</Code>", f"</Code><Message>{SECRET}</Message>".encode()))
    fixture.hosts[FOREIGN] = (206, {"content-range": "bytes 0-0/1"}, b"x")
    assert await _check(fixture) == KeyCheckResult(KeyState.UNAVAILABLE, reason, attempts)
    assert len(fixture.requests_to(KEY_HOST)) == attempts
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
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "gateway", 1)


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

    assert await _check(_fixture(), transport=httpx.MockTransport(fail)) == KeyCheckResult(
        KeyState.UNAVAILABLE, reason, 5
    )


async def test_a_source_slower_than_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(key_check, "CHECK_TIMEOUT_S", 0.05)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(206, headers={"content-range": "bytes 0-0/1"}, content=b"x")

    result = await _check(_fixture(), transport=httpx.MockTransport(slow))
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "timeout", 5)


async def test_a_check_object_off_the_key_hosts_is_never_signed() -> None:
    fixture = _fixture()
    result = await _check(fixture, policy=keyed_policy(key_hosts={}))
    assert result == KeyCheckResult(KeyState.UNAVAILABLE, "denied", 1)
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


KNOWN = (206, {"content-range": "bytes 0-0/1024"}, b"\x00")
UNKNOWN = (403, {}, b"<Error><Code>InvalidAccessKeyId</Code></Error>")
REJECTED = (403, {}, b"<Error><Code>SignatureDoesNotMatch</Code></Error>")
DOWN = (503, {}, b"")


def _in_turn(*answers: tuple[int, dict[str, str], bytes]) -> tuple[httpx.MockTransport, list[int]]:
    """A source that gives ``answers`` one after the other, the last one from then on; the attempts it saw."""
    seen: list[int] = []

    def handle(request: httpx.Request) -> httpx.Response:
        status, headers, body = answers[min(len(seen), len(answers) - 1)]
        seen.append(status)
        return httpx.Response(status, headers=headers, content=body)

    return httpx.MockTransport(handle), seen


@pytest.mark.parametrize(
    ("answers", "expected", "options"),
    [
        # The first yes after a while of not known: confirmed (H22, „gemischt“).
        ((UNKNOWN, UNKNOWN, KNOWN), KeyCheckResult(KeyState.VALID, "ok", 3), {}),
        # A rejection at the third attempt ends the check (H22).
        ((UNKNOWN, UNKNOWN, REJECTED), KeyCheckResult(KeyState.INVALID, "signature", 3), {}),
        # Not known and no answer, without a yes: unknown, never unavailable (H26 = 1).
        ((UNKNOWN, DOWN), KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", 5), {}),
        ((DOWN, DOWN, DOWN, DOWN, UNKNOWN), KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", 5), {}),
        # No answer about the key at all: unavailable.
        ((DOWN,), KeyCheckResult(KeyState.UNAVAILABLE, "source_5xx", 5), {}),
        # A stored key (H23): rejected only when every attempt rejects it.
        ((REJECTED,), KeyCheckResult(KeyState.INVALID, "signature", 5), {"strict": True}),
        ((REJECTED, REJECTED, REJECTED, REJECTED, KNOWN), KeyCheckResult(KeyState.VALID, "ok", 5), {"strict": True}),
        ((REJECTED, UNKNOWN), KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", 5), {"strict": True}),
        ((REJECTED, DOWN), KeyCheckResult(KeyState.UNAVAILABLE, "source_5xx", 5), {"strict": True}),
        ((REJECTED, REJECTED, REJECTED, REJECTED, DOWN), KeyCheckResult(KeyState.UNAVAILABLE, "source_5xx", 5),
         {"strict": True}),
    ],
)
async def test_how_the_attempts_of_one_check_add_up(
    answers: tuple[tuple[int, dict[str, str], bytes], ...], expected: KeyCheckResult, options: dict[str, object]
) -> None:
    transport, seen = _in_turn(*answers)
    assert await _check(_fixture(), transport=transport, **options) == expected
    assert len(seen) == expected.attempts


def test_the_audit_learns_only_the_code_that_decided() -> None:
    assert KeyCheckResult(KeyState.INVALID, "signature").code == "SignatureDoesNotMatch"
    assert KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id").code == "InvalidAccessKeyId"
    assert KeyCheckResult(KeyState.VALID, "ok").code is None
    assert KeyCheckResult(KeyState.UNAVAILABLE, "timeout").code is None


async def test_each_attempt_goes_over_a_connection_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[str] = []
    original = Gateway._new_client

    def counting(self: Gateway, host: str) -> httpx.AsyncClient:
        made.append(host)
        return original(self, host)

    monkeypatch.setattr(Gateway, "_new_client", counting)
    transport, seen = _in_turn(UNKNOWN)
    await _check(_fixture(), transport=transport)
    assert made == [KEY_HOST] * 5 and len(seen) == 5


async def test_the_attempts_stop_when_the_check_has_taken_its_time(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 1.0, 20.0])
    monkeypatch.setattr(key_check, "_clock", lambda: next(clock))
    transport, seen = _in_turn(UNKNOWN)
    assert await _check(_fixture(), transport=transport) == KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", 2)
