"""A user's key in the gateway (M5-46 plan §3.2): which hop is signed, what an error keeps, what the log says (T8)."""

from __future__ import annotations

import logging
import traceback

import httpx
import pytest

from earthx.gateway import Policy, UpstreamError, UrlRejected
from earthx.gateway.client import Gateway
from earthx.gateway.sigv4 import S3Signing
from tests.canaries import found_in
from tests.s3_fixture import S3Fixture

pytestmark = pytest.mark.anyio

KEY_HOST = "data.example.invalid"
OTHER_KEY_HOST = "other.example.invalid"
PLAIN_HOST = "plain.example.invalid"
FOREIGN = "foreign.example.invalid"
KEY_ID = "AKIAFANGWERTGATEWAY1"
SECRET = "fangwert/gateway+secret00000000000000000"
CANARIES = (KEY_ID, SECRET)
OBJECT = "/bucket/scene/a b+c.tif"
DATA = bytes(range(256)) * 4


def _policy(**changes: object) -> Policy:
    values: dict[str, object] = {
        "allowed_hosts": frozenset({KEY_HOST, OTHER_KEY_HOST, PLAIN_HOST, FOREIGN}),
        "key_hosts": {KEY_HOST: "probe", OTHER_KEY_HOST: "other"},
        "user_agent": "EarthX-test/0.1",
    }
    return Policy(**(values | changes))  # type: ignore[arg-type]


def _fixture() -> S3Fixture:
    fixture = S3Fixture(secrets={KEY_ID: SECRET}, message=f"denied for {KEY_ID} with {SECRET}")
    for host in (KEY_HOST, OTHER_KEY_HOST):
        fixture.put(host, OBJECT, DATA, KEY_ID)
    fixture.put(PLAIN_HOST, OBJECT, DATA, KEY_ID, None)
    return fixture


def _gateway(fixture: S3Fixture, policy: Policy | None = None) -> Gateway:
    async def no_sleep(_: float) -> None:
        return None

    return Gateway(
        policy or _policy(),
        transport=fixture.transport(),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=no_sleep,
    )


def _signing() -> S3Signing:
    return S3Signing("probe", KEY_ID, SECRET, "default")


def _leaks(error: BaseException) -> list[str]:
    return found_in("".join(traceback.format_exception(error)) + repr(error) + str(vars(error)), CANARIES)


async def test_a_key_host_of_the_provider_is_signed_and_the_fixture_accepts_it() -> None:
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        response = await gateway.get(f"https://{KEY_HOST}{OBJECT}", headers={"Range": "bytes=0-9"}, signing=_signing())
    assert response.status_code == 206 and response.content == DATA[:10]
    (seen,) = fixture.seen
    assert seen.key_id == KEY_ID and seen.path == "/bucket/scene/a%20b%2Bc.tif"
    assert seen.headers["x-amz-content-sha256"] == "UNSIGNED-PAYLOAD"
    assert "range" not in seen.headers["authorization"].split("SignedHeaders=")[1].split(",")[0].split(";")


@pytest.mark.parametrize(
    ("url", "why"),
    [
        (f"https://{PLAIN_HOST}{OBJECT}", "a host without credential"),
        (f"https://{OTHER_KEY_HOST}{OBJECT}", "a key host of another provider"),
        (f"https://{KEY_HOST}{OBJECT}?versionId=1", "a query"),
        (f"https://{KEY_HOST}{OBJECT}?X-Amz-Signature=abc", "a presigned look"),
    ],
)
async def test_no_signature_elsewhere_and_no_error_for_it(url: str, why: str) -> None:
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        try:
            await gateway.get(url, signing=_signing())
        except UpstreamError:
            pass
    assert fixture.seen, why
    assert all("authorization" not in seen.headers and "x-amz-date" not in seen.headers for seen in fixture.seen), why


async def test_a_subdomain_of_a_key_host_is_no_key_host() -> None:
    fixture = _fixture()
    sub = f"eu.{KEY_HOST}"
    fixture.hosts[sub] = (200, {}, b"x")
    async with _gateway(fixture) as gateway:
        await gateway.get(f"https://{sub}{OBJECT}", signing=_signing())
    assert "authorization" not in fixture.seen[0].headers


async def test_a_caller_cannot_set_a_signature_of_its_own() -> None:
    fixture = _fixture()
    forged = {"Authorization": "AWS4-HMAC-SHA256 forged", "X-Amz-Date": "20000101T000000Z", "x-amz-security-token": "t"}
    async with _gateway(fixture) as gateway:
        await gateway.get(f"https://{PLAIN_HOST}{OBJECT}", headers=forged)
        await gateway.get(f"https://{KEY_HOST}{OBJECT}", headers=forged, signing=_signing())
    plain, keyed = fixture.seen
    assert not {"authorization", "x-amz-date", "x-amz-security-token"} & set(plain.headers)
    assert keyed.key_id == KEY_ID and "x-amz-security-token" not in keyed.headers
    assert keyed.headers["x-amz-date"] != "20000101T000000Z"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("target", [f"https://{FOREIGN}/bucket/x.tif", f"https://{KEY_HOST}/bucket/elsewhere.tif"])
async def test_a_redirect_drops_the_key_also_to_the_same_host(status: int, target: str) -> None:
    fixture = _fixture()
    fixture.answers[OBJECT.replace("%20", " ")] = (status, {"location": target}, b"")
    fixture.hosts[FOREIGN] = (200, {}, b"foreign")
    fixture.put(KEY_HOST, "/bucket/elsewhere.tif", b"elsewhere", KEY_ID)
    async with _gateway(fixture) as gateway:
        try:
            await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
        except UpstreamError:
            pass
    first, *after = fixture.seen
    assert first.key_id == KEY_ID
    assert after and all(not {"authorization", "x-amz-date", "x-amz-content-sha256"} & set(s.headers) for s in after)
    assert not found_in(repr([s.headers for s in after]), CANARIES)


async def test_an_s3_redirect_with_an_endpoint_goes_nowhere() -> None:
    """The answer that sends ``/vsis3/`` to a foreign host (plan §2): no ``Location``, so the gateway stops there."""
    fixture = _fixture()
    xml = f"<Error><Code>PermanentRedirect</Code><Endpoint>{FOREIGN}</Endpoint><Message>{SECRET}</Message></Error>"
    fixture.answers[OBJECT.replace("%20", " ")] = (301, {"content-type": "application/xml"}, xml.encode())
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
    assert caught.value.status_code == 301
    assert [seen.host for seen in fixture.seen] == [KEY_HOST]
    assert not _leaks(caught.value)


async def test_a_redirect_to_a_host_off_the_allowlist_is_refused_before_it_is_asked() -> None:
    fixture = _fixture()
    fixture.answers[OBJECT.replace("%20", " ")] = (302, {"location": "https://evil.example.invalid/x"}, b"")
    async with _gateway(fixture) as gateway:
        with pytest.raises(UrlRejected):
            await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
    assert [seen.host for seen in fixture.seen] == [KEY_HOST]


@pytest.mark.parametrize(
    ("secret", "code"),
    [(SECRET, "AccessDenied"), ("wrong-secret-0000", "SignatureDoesNotMatch")],
)
async def test_an_error_to_a_key_carries_the_code_and_nothing_of_the_answer(secret: str, code: str) -> None:
    fixture = _fixture()
    fixture.objects[(KEY_HOST, OBJECT.replace("%20", " "))] = (DATA, frozenset())
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=S3Signing("probe", KEY_ID, secret, "default"))
    assert (caught.value.status_code, caught.value.code, caught.value.excerpt) == (403, code, "")
    assert str(caught.value) == f"upstream answered 403 ({code})"
    assert not _leaks(caught.value)


async def test_an_unknown_key_id() -> None:
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(
                f"https://{KEY_HOST}{OBJECT}", signing=S3Signing("probe", "AKIAUNBEKANNT0000001", SECRET, "default")
            )
    assert caught.value.code == "InvalidAccessKeyId" and not _leaks(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not xml " + SECRET.encode(),
        b"<Error><Code>Bad Code!</Code><Message>" + SECRET.encode() + b"</Message></Error>",
        b"<!DOCTYPE e [<!ENTITY x '" + SECRET.encode() + b"'>]><Error><Code>&x;</Code></Error>",
        b" " * 5000 + b"<Error><Code>InvalidAccessKeyId</Code></Error>",
    ],
)
async def test_a_code_only_when_it_is_one(body: bytes) -> None:
    fixture = _fixture()
    fixture.answers[OBJECT.replace("%20", " ")] = (403, {}, body)
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
    assert caught.value.code is None and caught.value.excerpt == ""
    assert not _leaks(caught.value)


async def test_a_key_host_never_quotes_its_answer_even_unsigned() -> None:
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(f"https://{KEY_HOST}/bucket/missing.tif")
    assert (caught.value.status_code, caught.value.code, caught.value.excerpt) == (404, "NoSuchKey", "")
    assert not _leaks(caught.value)


async def test_another_host_keeps_its_excerpt() -> None:
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        with pytest.raises(UpstreamError) as caught:
            await gateway.get(f"https://{PLAIN_HOST}/bucket/missing.tif")
    assert caught.value.code is None and "NoSuchKey" in caught.value.excerpt


@pytest.mark.parametrize("status", [502, 503])
async def test_a_retry_is_signed_anew(status: int) -> None:
    fixture = _fixture()
    calls: list[int] = []

    def flaky(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(status, content=b"<Error><Code>InternalError</Code></Error>")
        answer = fixture.answer(request.method, request.headers["host"], request.url.raw_path.decode(), request.headers)
        return httpx.Response(answer[0], headers=answer[1], content=answer[2])

    async def no_sleep(_: float) -> None:
        return None

    async with Gateway(
        _policy(), transport=httpx.MockTransport(flaky), resolve=lambda h, p: ("93.184.216.34",), sleep=no_sleep
    ) as gateway:
        response = await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
    assert response.status_code == 200 and len(calls) == 2
    assert fixture.seen[-1].key_id == KEY_ID


async def test_head_and_download_sign_as_get_does(tmp_path) -> None:  # type: ignore[no-untyped-def]
    fixture = _fixture()
    async with _gateway(fixture) as gateway:
        await gateway.head(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
        await gateway.download(f"https://{KEY_HOST}{OBJECT}", tmp_path / "a.tif", max_bytes=10_000, signing=_signing())
    assert [seen.key_id for seen in fixture.seen] == [KEY_ID, KEY_ID]
    assert (tmp_path / "a.tif").read_bytes() == DATA


async def test_the_log_says_whether_a_key_went_along_and_nothing_of_it(caplog: pytest.LogCaptureFixture) -> None:
    fixture = _fixture()
    caplog.set_level(logging.DEBUG)
    async with _gateway(fixture) as gateway:
        await gateway.get(f"https://{KEY_HOST}{OBJECT}", signing=_signing())
        await gateway.get(f"https://{PLAIN_HOST}{OBJECT}", signing=_signing())
        with pytest.raises(UpstreamError):
            await gateway.get(f"https://{KEY_HOST}/bucket/missing.tif", signing=_signing())
    lines = [record for record in caplog.records if record.getMessage() == "gateway request"]
    assert [record.gateway_signed for record in lines] == [True, False, True]  # type: ignore[attr-defined]
    text = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(text, CANARIES)


class TestKeyHostsOfThePolicy:
    def test_spelled_as_the_allowlist(self) -> None:
        policy = _policy(key_hosts={"Data.Example.Invalid.": "probe"})
        assert dict(policy.key_hosts) == {KEY_HOST: "probe"}

    @pytest.mark.parametrize(
        ("key_hosts", "message"),
        [
            ({"elsewhere.invalid": "probe"}, "not on the allowlist"),
            ({KEY_HOST: ""}, "names no provider id"),
            ({KEY_HOST: "Probe"}, "names no provider id"),
            ({KEY_HOST: None}, "names no provider id"),
            ([KEY_HOST], "maps host names"),
        ],
    )
    def test_refused(self, key_hosts: object, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            _policy(key_hosts=key_hosts)

    def test_a_blocked_host_is_no_key_host(self) -> None:
        with pytest.raises(ValueError, match="not on the allowlist"):
            _policy(blocked_hosts=frozenset({KEY_HOST}))

    def test_none_by_default(self) -> None:
        assert dict(Policy(allowed_hosts=frozenset({KEY_HOST}), user_agent="EarthX-test/0.1").key_hosts) == {}
