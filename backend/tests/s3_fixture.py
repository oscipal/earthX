"""A small S3 for the tests of M5-46: objects in memory, a signature check with botocore, a log of every request.

It answers ``GET`` and ``HEAD`` of ``/<bucket>/<key>`` in path style with one ``Range`` or none, as S3 does, with the
object's ``ETag`` (the MD5 of its bytes in quotes) and ``412`` for an ``If-Match`` that names another (M5-47), and its
errors as S3 writes them (``<Error><Code>…</Code><Message>…</Message><RequestId>…</RequestId></Error>``). Each object
names the key IDs that may read it; a request signed with another known key gets ``AccessDenied``, an unknown key ID
``InvalidAccessKeyId``, a wrong signature ``SignatureDoesNotMatch`` (Otto's measurement M1, plan §4.2). The signature is
checked with botocore, not with the gateway's own signer, so the two are independent.

Two ways in, one logic: :meth:`S3Fixture.transport` for ``httpx.MockTransport`` and :func:`serve` for a real server on
the loopback address, with :class:`LoopbackTransport` to send the gateway's requests there (the address the gateway
pinned is replaced by the server's, the ``Host`` header stays). ``/vsicurl/`` reads the same server for the comparison
of plan §3.3.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import httpx
from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

_AUTH = re.compile(
    r"AWS4-HMAC-SHA256 Credential=(?P<key>[^/]+)/(?P<day>\d{8})/(?P<region>[^/]+)/s3/aws4_request, "
    r"SignedHeaders=(?P<signed>[a-z0-9;-]+), Signature=(?P<signature>[0-9a-f]{64})"
)
_RANGE = re.compile(r"bytes=(\d+)-(\d*)")


class _Unsigned(S3SigV4Auth):
    def _should_sha256_sign_payload(self, request: AWSRequest) -> bool:
        return False


@dataclass(frozen=True)
class Seen:
    """One request as the server saw it."""

    method: str
    host: str
    path: str
    headers: Mapping[str, str]
    status: int
    sent_bytes: int

    @property
    def key_id(self) -> str | None:
        found = _AUTH.fullmatch(self.headers.get("authorization", ""))
        return found["key"] if found else None


@dataclass
class S3Fixture:
    """Objects by ``(host, "/bucket/key")``, keys by ID, and what came in."""

    region: str = "default"
    secrets: dict[str, str] = field(default_factory=dict)
    #: ``None`` among the readers of an object lets an unsigned request read it.
    objects: dict[tuple[str, str], tuple[bytes, frozenset[str | None]]] = field(default_factory=dict)
    #: An answer of its own for a path (any host): ``(status, headers, body)``, e.g. a redirect.
    answers: dict[str, tuple[int, dict[str, str], bytes]] = field(default_factory=dict)
    #: Hosts that answer every request with this, signed or not (a foreign host after a redirect).
    hosts: dict[str, tuple[int, dict[str, str], bytes]] = field(default_factory=dict)
    #: Text put into the ``<Message>`` of every error, to see that no error passes it on.
    message: str = "The request was refused."
    delay_s: float = 0.0
    seen: list[Seen] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def put(self, host: str, path: str, data: bytes, *readers: str | None) -> None:
        self.objects[(host, path)] = (data, frozenset(readers))

    def answer(
        self, method: str, host: str, raw_path: str, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        headers = {name.lower(): value for name, value in headers.items()}
        status, out, body = self._answer(method, host, raw_path, headers)
        if self.delay_s:
            time.sleep(self.delay_s)
        body = b"" if method == "HEAD" else body
        with self._lock:
            self.seen.append(Seen(method, host, raw_path, headers, status, len(body)))
        return status, out, body

    def _error(self, status: int, code: str) -> tuple[int, dict[str, str], bytes]:
        body = (
            f'<?xml version="1.0" encoding="UTF-8"?><Error><Code>{code}</Code><Message>{self.message}</Message>'
            "<RequestId>0000FIXTURE0000</RequestId></Error>"
        ).encode()
        return status, {"content-type": "application/xml"}, body

    def _answer(
        self, method: str, host: str, raw_path: str, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        if host in self.hosts:
            return self.hosts[host]
        path = unquote(raw_path.partition("?")[0])
        if path in self.answers:
            return self.answers[path]
        key_id = self._signer(method, host, raw_path, headers)
        if key_id in {"InvalidAccessKeyId", "SignatureDoesNotMatch", "AccessDenied"}:
            return self._error(403, key_id)
        if (host, path) not in self.objects:
            return self._error(404, "NoSuchKey")
        data, readers = self.objects[(host, path)]
        if key_id not in readers:
            return self._error(403, "AccessDenied")
        etag = f'"{hashlib.md5(data).hexdigest()}"'  # noqa: S324 - S3's ETag of a single-part object, no security
        if "if-match" in headers and headers["if-match"] != etag:
            return self._error(412, "PreconditionFailed")
        wanted = _RANGE.fullmatch(headers.get("range", ""))
        if not wanted:
            return 200, {"content-length": str(len(data)), "etag": etag}, data
        start = int(wanted[1])
        end = min(int(wanted[2]) if wanted[2] else len(data) - 1, len(data) - 1)
        if start >= len(data):
            return self._error(416, "InvalidRange")
        part = data[start : end + 1]
        return 206, {"content-range": f"bytes {start}-{end}/{len(data)}", "content-length": str(len(part)), "etag": etag}, part

    def _signer(self, method: str, host: str, raw_path: str, headers: Mapping[str, str]) -> str | None:
        """The key ID of a valid signature, ``None`` for no signature, else the S3 code of the refusal."""
        found = _AUTH.fullmatch(headers.get("authorization", ""))
        if found is None:
            return None if "authorization" not in headers else "AccessDenied"
        if found["key"] not in self.secrets:
            return "InvalidAccessKeyId"
        signed = found["signed"].split(";")
        request = AWSRequest(
            method=method,
            url=f"https://{host}{raw_path}",
            headers={name: (host if name == "host" else headers.get(name, "")) for name in signed},
        )
        request.context["timestamp"] = headers.get("x-amz-date", "")
        signer = _Unsigned(Credentials(found["key"], self.secrets[found["key"]]), "s3", found["region"])
        expected = signer.signature(signer.string_to_sign(request, signer.canonical_request(request)), request)
        if found["region"] != self.region or expected != found["signature"]:
            return "SignatureDoesNotMatch"
        return found["key"]

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            status, headers, body = self.answer(
                request.method, request.headers["host"], request.url.raw_path.decode("ascii"), request.headers
            )
            return httpx.Response(status, headers=headers, content=body)

        return httpx.MockTransport(handle)

    def requests_to(self, host: str) -> list[Seen]:
        with self._lock:
            return [seen for seen in self.seen if seen.host == host]


class _Handler(BaseHTTPRequestHandler):
    fixture: S3Fixture
    protocol_version = "HTTP/1.1"
    # Headers and body go out in two writes; without this, Nagle and the client's delayed ACK add 40 ms to each answer.
    disable_nagle_algorithm = True

    def _reply(self) -> None:
        host = self.headers.get("host", "").partition(":")[0]
        status, headers, body = self.fixture.answer(self.command, host, self.path, dict(self.headers.items()))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        if "content-length" not in headers:
            self.send_header("content-length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = _reply

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base class's name
        return None


@contextmanager
def serve(fixture: S3Fixture) -> Iterator[int]:
    """Run ``fixture`` as a server on ``127.0.0.1``; yields its port."""
    handler = type("Handler", (_Handler,), {"fixture": fixture})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class LoopbackTransport(httpx.AsyncBaseTransport):
    """Sends what the gateway sends to the pinned address to the fixture server instead, ``Host`` unchanged."""

    def __init__(self, port: int, on_send: Callable[[httpx.Request], None] | None = None) -> None:
        self._port = port
        self._inner = httpx.AsyncHTTPTransport()
        self._on_send = on_send

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._on_send is not None:
            self._on_send(request)
        request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        request.extensions = {key: value for key, value in request.extensions.items() if key != "sni_hostname"}
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()
