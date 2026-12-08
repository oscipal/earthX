"""The one HTTP client of `identity` (I14; M6-17b plan §3.4): the internal address of the IdP and nothing else."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from earthx.identity.idp_client import IdpClient, IdpError, check_base
from tests.earthx.identity.oidc_idp import INTERNAL_URL

pytestmark = pytest.mark.anyio


def answering(status: int = 200, **response) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, **response)

    return httpx.MockTransport(handle), seen


@pytest.mark.parametrize(
    "base",
    [
        "https://auth:8443/auth",
        "http://auth/auth",
        "http://user:pw@auth:8080/auth",
        "http://auth:8080/auth?x=1",
        "http://auth:8080/auth#x",
        "http://auth:8080/a/../b",
        "ftp://auth:21/",
        "auth:8080",
        "",
    ],
)
def test_any_base_but_plain_http_with_host_and_port_stops_the_start(base: str) -> None:
    with pytest.raises(ValueError, match="EARTHX_IDP_INTERNAL_URL") as raised:
        check_base(base)
    assert "pw" not in str(raised.value)


def test_the_internal_base_is_kept_without_its_trailing_slash() -> None:
    assert check_base(INTERNAL_URL + "/") == INTERNAL_URL


@pytest.mark.parametrize(
    "path",
    [
        "https://elsewhere.example.invalid/x",
        "//elsewhere.example.invalid/x",
        "/realms/../../x",
        "/realms/earthx?redirect=x",
        "/realms/earthx#x",
        "realms/earthx",
        "/realms//earthx",
        "",
    ],
)
async def test_only_a_path_below_the_base_is_called(path: str) -> None:
    transport, seen = answering(json={})
    client = IdpClient(INTERNAL_URL, transport=transport)
    with pytest.raises(IdpError, match="not a path"):
        await client.request("certs", "GET", path)
    assert seen == []
    await client.aclose()


async def test_a_call_goes_to_the_base_and_follows_no_redirect() -> None:
    transport, seen = answering(302, headers={"Location": "https://elsewhere.example.invalid/"})
    client = IdpClient(INTERNAL_URL, transport=transport)
    with pytest.raises(IdpError, match="unexpected status"):
        await client.request("certs", "GET", "/realms/earthx/protocol/openid-connect/certs")
    assert [str(request.url) for request in seen] == [INTERNAL_URL + "/realms/earthx/protocol/openid-connect/certs"]
    await client.aclose()


async def test_an_answer_over_one_megabyte_is_refused() -> None:
    transport, _ = answering(content=b"x" * 1_000_001)
    client = IdpClient(INTERNAL_URL, transport=transport)
    with pytest.raises(IdpError, match="too large"):
        await client.request("certs", "GET", "/realms/earthx/protocol/openid-connect/certs")
    await client.aclose()


async def test_a_transport_error_names_its_kind_only() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out at http://auth:8080/auth/secret-path", request=request)

    client = IdpClient(INTERNAL_URL, transport=httpx.MockTransport(broken))
    with pytest.raises(IdpError) as raised:
        await client.request("token", "POST", "/realms/earthx/protocol/openid-connect/token", form={"code": "c"})
    assert str(raised.value) == "token: ConnectTimeout"
    await client.aclose()


async def test_the_client_takes_no_proxy_and_waits_briefly() -> None:
    client = IdpClient(INTERNAL_URL)
    inner = client._client
    assert inner.follow_redirects is False and inner.timeout.connect == 2.0 and inner.timeout.read == 5.0
    assert inner._trust_env is False
    await client.aclose()


async def test_the_log_line_names_kind_status_and_time_only(caplog: pytest.LogCaptureFixture) -> None:
    transport, _ = answering(json={"email": "fangwert@example.invalid"})
    client = IdpClient(INTERNAL_URL, transport=transport)
    with caplog.at_level(logging.INFO, logger="earthx.identity.idp_client"):
        await client.json(
            "admin-user", "GET", "/admin/realms/earthx/users/fangwert-sub", params={"q": "fangwert"},
            bearer="fangwert-token",
        )
    records = [record for record in caplog.records if record.name == "earthx.identity.idp_client"]
    assert len(records) == 1
    fields = {key: value for key, value in vars(records[0]).items() if key in ("idp_call", "status", "duration_ms")}
    assert fields["idp_call"] == "admin-user" and fields["status"] == 200
    assert "fangwert" not in json.dumps({**vars(records[0]), "args": None}, default=str).lower()
    await client.aclose()
