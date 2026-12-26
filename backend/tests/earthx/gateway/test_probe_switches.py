"""The switches of the stack probe in `gateway` (M5-46 plan §7.1, G8; Otto 19.12.2026; the delay: M5-48, J-K4).

``EARTHX_GATEWAY_PROBE_HOSTS`` lets hosts under ``.invalid`` resolve to a private address (the S3 fixture of the probe
sits on its Docker network); ``EARTHX_GATEWAY_PROBE_CA_FILE`` is the certificate they are verified against;
``EARTHX_GATEWAY_PROBE_DELAY_MS`` the wait before each request to them, so that a job of the probe runs long enough to
be stopped (Gesamtprobe #620, J-K4). Without them nothing changes; a host outside ``.invalid`` stops the process; the start warns with the name of each switch, never
its value; the server's compose files never set them (``deploy/check-secrets.sh`` fails on them too).
"""

from __future__ import annotations

import datetime
import logging
import socket
import ssl
import threading
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from earthx.gateway import policy as policy_module
from earthx.gateway.checks import check_url
from earthx.gateway.client import Gateway, probe_tls
from earthx.gateway.errors import AddressRejected
from earthx.gateway.policy import (
    MAX_PROBE_DELAY_MS,
    PROBE_CA_FILE_ENV,
    PROBE_DELAY_ENV,
    PROBE_HOSTS_ENV,
    Policy,
    probe_ca_file_from_env,
    probe_delay_from_env,
    probe_hosts_from_env,
)

REPO = Path(__file__).resolve().parents[4]
PROBE_HOST = "data.probe.invalid"
PLAIN_HOST = "data.example.invalid"


def policy(**changes) -> Policy:
    values = {
        "allowed_hosts": frozenset({PROBE_HOST, PLAIN_HOST}),
        "user_agent": "EarthX-test/0.1",
        "probe_hosts": frozenset({PROBE_HOST}),
        "probe_ca_file": None,
        "probe_delay_s": 0.0,
    }
    return Policy(**(values | changes))


def resolving(address: str):
    return lambda host, port: (address,)


@pytest.fixture(autouse=True)
def untold(monkeypatch):
    monkeypatch.setattr(policy_module, "_PROBE_SWITCHES_TOLD", set())


# --- Reading the switches ----------------------------------------------------------------------------------------------


def test_without_the_switches_nothing_changes(monkeypatch, caplog) -> None:
    monkeypatch.delenv(PROBE_HOSTS_ENV, raising=False)
    monkeypatch.delenv(PROBE_CA_FILE_ENV, raising=False)
    monkeypatch.delenv(PROBE_DELAY_ENV, raising=False)
    with caplog.at_level(logging.WARNING, logger="earthx.gateway.policy"):
        bare = Policy(allowed_hosts=frozenset({PROBE_HOST}), user_agent="EarthX-test/0.1")
    assert bare.probe_hosts == frozenset() and bare.probe_ca_file is None and bare.probe_delay_s == 0
    assert probe_hosts_from_env({PROBE_HOSTS_ENV: "  "}) == frozenset() and probe_ca_file_from_env({}) is None
    assert probe_delay_from_env({PROBE_DELAY_ENV: " "}) == 0
    assert caplog.records == []
    with pytest.raises(AddressRejected):
        check_url(f"https://{PROBE_HOST}/x", bare, resolve=resolving("172.20.0.5"))


def test_the_hosts_are_names_under_invalid() -> None:
    assert probe_hosts_from_env({PROBE_HOSTS_ENV: " Data.Probe.Invalid. , other.invalid"}) == {
        PROBE_HOST, "other.invalid"
    }


@pytest.mark.parametrize("value", ["data.probe.example", "probe.invalid.example.org", "invalid", "a b.invalid", ","])
def test_a_host_outside_invalid_stops_the_start_naming_the_switch_only(value: str) -> None:
    with pytest.raises(ValueError, match=PROBE_HOSTS_ENV) as refused:
        probe_hosts_from_env({PROBE_HOSTS_ENV: value})
    assert value.strip(", ") == "" or value not in str(refused.value)
    with pytest.raises(ValueError, match="probe_hosts"):
        policy(probe_hosts=frozenset({value}))


def test_a_certificate_needs_the_hosts() -> None:
    with pytest.raises(ValueError, match=f"{PROBE_CA_FILE_ENV} needs {PROBE_HOSTS_ENV}"):
        policy(probe_hosts=frozenset(), probe_ca_file="/run/probe/ca.crt")
    with pytest.raises(ValueError, match="not one string"):
        policy(probe_hosts=PROBE_HOST)


def test_the_start_warns_once_per_switch_with_its_name_never_its_value(monkeypatch, caplog, tmp_path) -> None:
    monkeypatch.setenv(PROBE_HOSTS_ENV, PROBE_HOST)
    monkeypatch.setenv(PROBE_CA_FILE_ENV, str(tmp_path / "secret-path-ca.crt"))
    monkeypatch.setenv(PROBE_DELAY_ENV, "12345")
    with caplog.at_level(logging.WARNING, logger="earthx.gateway.policy"):
        for _ in range(3):
            built = Policy(allowed_hosts=frozenset({PROBE_HOST}), user_agent="EarthX-test/0.1")
    assert built.probe_hosts == {PROBE_HOST} and built.probe_delay_s == 12.345
    assert [(record.getMessage(), record.gateway_probe_switch) for record in caplog.records] == [
        ("a switch of the stack probe is on", PROBE_HOSTS_ENV),
        ("a switch of the stack probe is on", PROBE_CA_FILE_ENV),
        ("a switch of the stack probe is on", PROBE_DELAY_ENV),
    ]
    text = "\n".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert PROBE_HOST not in text and "secret-path" not in text
    # Digits may turn up in the times and ids of any record; the delay is looked for where a value could be told.
    assert not [record for record in caplog.records if "12345" in f"{record.getMessage()} {record.gateway_probe_switch}"]


# --- The delay ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "seconds"), [("0", 0.0), ("30000", 30.0), (f" {MAX_PROBE_DELAY_MS} ", 60.0)])
def test_the_delay_is_whole_milliseconds(value: str, seconds: float) -> None:
    assert probe_delay_from_env({PROBE_DELAY_ENV: value}) == seconds


@pytest.mark.parametrize("value", ["-1", "1.5", "30s", "1e4", str(MAX_PROBE_DELAY_MS + 1), "99999999999"])
def test_a_delay_that_is_no_whole_milliseconds_in_range_stops_the_start_naming_the_switch_only(value: str) -> None:
    with pytest.raises(ValueError, match=PROBE_DELAY_ENV) as refused:
        probe_delay_from_env({PROBE_DELAY_ENV: value})
    assert value not in str(refused.value)


@pytest.mark.parametrize("value", [-0.5, 60.5, True, "30"])
def test_a_policy_takes_no_delay_out_of_range(value: object) -> None:
    with pytest.raises(ValueError, match="probe_delay_s"):
        policy(probe_delay_s=value)


def test_a_delay_needs_the_hosts() -> None:
    with pytest.raises(ValueError, match=f"{PROBE_DELAY_ENV} needs {PROBE_HOSTS_ENV}"):
        policy(probe_hosts=frozenset(), probe_delay_s=30.0)


@pytest.mark.anyio
@pytest.mark.parametrize("delay", [0.0, 30.0])
async def test_only_a_request_to_a_probe_host_waits_and_each_waits_once(delay: float) -> None:
    """Every request to a probe host waits the delay before it is sent, attempts of a retry each once; a request to any
    other host never waits for it, whatever the delay."""
    sent: list[str] = []
    slept: list[tuple[float, tuple[str, ...]]] = []
    tries = {"left": 1}

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["host"])
        if request.headers["host"] == PROBE_HOST and request.url.path == "/again" and tries["left"]:
            tries["left"] -= 1
            return httpx.Response(503)
        return httpx.Response(200, content=b"ok")

    async def sleep(seconds: float) -> None:
        slept.append((seconds, tuple(sent)))

    addresses = {PROBE_HOST: "172.20.0.5", PLAIN_HOST: "93.184.216.34"}
    async with Gateway(
        policy(probe_delay_s=delay), transport=httpx.MockTransport(answer), resolve=lambda host, port: (addresses[host],),
        sleep=sleep,
    ) as gateway:
        for url in (f"https://{PLAIN_HOST}/a", f"https://{PROBE_HOST}/b", f"https://{PLAIN_HOST}/c",
                    f"https://{PROBE_HOST}/again"):
            assert (await gateway.get(url)).status_code == 200
    assert sent == [PLAIN_HOST, PROBE_HOST, PLAIN_HOST, PROBE_HOST, PROBE_HOST]
    # Before /b, before the first attempt of /again and before its retry; never before a request to PLAIN_HOST.
    assert [len(before) for seconds, before in slept if seconds == 30.0] == ([1, 3, 4] if delay else [])


# --- Addresses ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("address", ["172.20.0.5", "10.1.2.3", "192.168.7.8", "fd00::5", "93.184.216.34"])
def test_a_probe_host_may_reach_the_probes_network(address: str) -> None:
    assert check_url(f"https://{PROBE_HOST}/b/k", policy(), resolve=resolving(address)).address == address


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "169.254.169.254", "fe80::1", "0.0.0.0", "224.0.0.1",
                                     "::ffff:127.0.0.1", "240.0.0.1", "not-an-address"])
def test_a_probe_host_never_reaches_loopback_link_local_or_reserved(address: str) -> None:
    with pytest.raises(AddressRejected):
        check_url(f"https://{PROBE_HOST}/b/k", policy(), resolve=resolving(address))


def test_every_other_host_must_still_be_public() -> None:
    with pytest.raises(AddressRejected):
        check_url(f"https://{PLAIN_HOST}/b/k", policy(), resolve=resolving("172.20.0.5"))


# --- TLS ---------------------------------------------------------------------------------------------------------------


def _certificate(tmp_path: Path, name: str) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = tmp_path / f"{name}.crt", tmp_path / f"{name}.key"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return cert_file, key_file


def _handshake(context: ssl.SSLContext, cert: Path, key: Path, server_name: str) -> bool:
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert, key)
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def serve() -> None:
        connection, _ = listener.accept()
        try:
            with server_context.wrap_socket(connection, server_side=True):
                pass
        except (ssl.SSLError, OSError):
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        with socket.socket() as raw:
            raw.settimeout(5)
            raw.connect(("127.0.0.1", port))
            with context.wrap_socket(raw, server_hostname=server_name):
                return True
    except ssl.SSLError:
        return False
    finally:
        thread.join(timeout=5)
        listener.close()


def test_a_probe_host_is_verified_against_the_probes_certificate_and_its_name(tmp_path) -> None:
    cert, key = _certificate(tmp_path, PROBE_HOST)
    context = probe_tls(str(cert))
    assert _handshake(context, cert, key, PROBE_HOST)
    assert not _handshake(context, cert, key, "other.probe.invalid")
    assert not _handshake(ssl.create_default_context(), cert, key, PROBE_HOST)


@pytest.mark.anyio
async def test_only_the_probe_hosts_get_the_probes_certificate(tmp_path) -> None:
    cert, _ = _certificate(tmp_path, PROBE_HOST)
    gateway = Gateway(policy(probe_ca_file=str(cert)))
    try:
        probe = gateway._client_for(PROBE_HOST)._transport._pool._ssl_context
        plain = gateway._client_for(PLAIN_HOST)._transport._pool._ssl_context
        assert probe is probe_tls(str(cert)) and plain is not probe
    finally:
        await gateway.aclose()


def test_a_certificate_that_cannot_be_read_stops_the_gateway(tmp_path) -> None:
    broken = tmp_path / "broken-secret-name.crt"
    broken.write_text("not a certificate")
    for path in (broken, tmp_path / "missing.crt"):
        with pytest.raises(ValueError, match=PROBE_CA_FILE_ENV) as refused:
            Gateway(policy(probe_ca_file=str(path)))
        assert "secret-name" not in str(refused.value)


# --- Never on the server -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["docker-compose.yml", "compose.prod.yaml", ".env.example", ".env.prod.example"])
def test_the_compose_files_of_the_server_never_set_a_switch(path: str) -> None:
    text = (REPO / path).read_text(encoding="utf-8")
    assert PROBE_HOSTS_ENV not in text and PROBE_CA_FILE_ENV not in text and PROBE_DELAY_ENV not in text
