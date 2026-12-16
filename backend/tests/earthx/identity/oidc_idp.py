"""A small OIDC provider in Python standing in for Keycloak in tests (M6-17b plan §5; adr/0002: no real source).

It answers the calls `identity` makes over `idp_client` (token, keys, Admin API) through an ``httpx.MockTransport``,
signs ``id_token`` with an RSA key of its own made for each instance, and plays the browser's part of a login with
:meth:`FixtureIdp.authorize`. Switches for every failure: a status per kind of call, claims to change or drop, a
foreign key, an answer too large. Everything it holds is invented; addresses end in ``.invalid``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from earthx.identity.config import IdentityConfig

PUBLIC_URL = "https://platform.example.invalid"
INTERNAL_URL = "http://auth:8080/auth"
CLIENT_SECRET = "client-secret-of-the-fixture-0001"
SERVICE_SECRET = "service-secret-of-the-fixture-01"
SERVICE_TOKEN = "service-token-of-the-fixture"
KID = "fixture-key"
SUBJECT = "0b5e8a52-3f0c-4d2e-9b7a-6c1d2e3f4a5b"
OTHER_SUBJECT = "7c9d0e1f-2a3b-4c5d-8e6f-7a8b9c0d1e2f"


def config(**changes: Any) -> IdentityConfig:
    values: dict[str, Any] = {
        "access": "accounts",
        "accounts": frozenset({SUBJECT}),
        "operators": frozenset(),
        "public_url": PUBLIC_URL,
        "idp_internal_url": INTERNAL_URL,
        "client_secret": CLIENT_SECRET,
        "service_secret": SERVICE_SECRET,
        "db_passfile": "/nonexistent/identity-pgpass",
    }
    return IdentityConfig(**(values | changes))


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk_of(key: rsa.RSAPrivateKey, kid: str = KID) -> dict[str, Any]:
    document = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return document | {"kid": kid, "use": "sig", "alg": "RS256"}


@dataclass
class FixtureUser:
    subject: str
    email: str
    email_verified: bool = True
    created_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    roles: tuple[str, ...] = ()
    passkeys: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Code:
    subject: str
    nonce: str
    challenge: str
    auth_time: int
    sid: str


class FixtureIdp:
    """The IdP of one test. ``fail[kind] = status`` makes the next calls of that kind answer with ``status``."""

    def __init__(self, key: rsa.RSAPrivateKey | None = None) -> None:
        self.key = key or new_key()
        self.kid = KID  # the key of the realm: a new key and kid stand for a rotation
        self.users: dict[str, FixtureUser] = {}
        self.codes: dict[str, _Code] = {}
        self.sessions: set[str] = set()
        self.events: list[dict[str, Any]] = []
        self.fail: dict[str, int] = {}
        self.claims: dict[str, Any] = {}  # changed or added claims of the next id_tokens; `None` drops one
        self.sign_with: rsa.RSAPrivateKey | None = None
        self.header: dict[str, Any] = {}
        self.calls: list[tuple[str, str, str]] = []  # (kind, method, path)
        self.huge = False

    def add_user(self, subject: str = SUBJECT, **values: Any) -> FixtureUser:
        user = FixtureUser(subject=subject, email=values.pop("email", f"user-{subject[:4]}@example.invalid"), **values)
        self.users[subject] = user
        return user

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    # --- The browser at the login page --------------------------------------------------------------------------------

    def authorize(self, location: str, subject: str = SUBJECT, *, auth_time: int | None = None) -> dict[str, str]:
        """What the IdP sends the browser back with: ``code`` and ``state`` for the redirect to the callback."""
        parts = urlsplit(location)
        assert f"{parts.scheme}://{parts.netloc}" == PUBLIC_URL
        assert parts.path == "/auth/realms/earthx/protocol/openid-connect/auth"
        query = {name: values[0] for name, values in parse_qs(parts.query).items()}
        assert query["code_challenge_method"] == "S256" and query["client_id"] == "earthx-api"
        assert query["redirect_uri"] == f"{PUBLIC_URL}/account/callback"
        code = secrets.token_urlsafe(24)
        sid = secrets.token_hex(8)
        self.sessions.add(sid)
        moment = int(time.time()) if auth_time is None else auth_time
        self.codes[code] = _Code(subject, query["nonce"], query["code_challenge"], moment, sid)
        return {"code": code, "state": query["state"]}

    def location_query(self, location: str) -> dict[str, str]:
        return {name: values[0] for name, values in parse_qs(urlsplit(location).query).items()}

    # --- The back channel ---------------------------------------------------------------------------------------------

    def _handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "auth" and request.url.port == 8080, "only the internal address is ever called"
        path = request.url.path.removeprefix("/auth")
        kind = self._kind(request.method, path)
        self.calls.append((kind, request.method, path))
        if kind in self.fail:
            return httpx.Response(self.fail[kind], json={"error": "fixture"})
        if self.huge:
            return httpx.Response(200, content=b"[" + b" " * 1_100_000 + b"]")
        if kind == "token":
            return self._token(dict(_form(request)))
        if kind == "certs":
            return httpx.Response(200, json={"keys": [jwk_of(self.key, self.kid)]})
        if request.headers.get("authorization") != f"Bearer {SERVICE_TOKEN}":
            return httpx.Response(401, json={"error": "HTTP 401 Unauthorized"})
        return self._admin(request, path)

    @staticmethod
    def _kind(method: str, path: str) -> str:
        if path.endswith("/protocol/openid-connect/token"):
            return "token"
        if path.endswith("/protocol/openid-connect/certs"):
            return "certs"
        if path.startswith("/admin/realms/earthx/sessions/"):
            return "end-session"
        if path.startswith("/admin/realms/earthx/events"):
            return "events"
        if path.endswith("/credentials"):
            return "credentials"
        if path == "/admin/realms/earthx/users":
            return "users"
        return "delete-user" if method == "DELETE" else "user"

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if form.get("grant_type") == "client_credentials":
            if (form.get("client_id"), form.get("client_secret")) != ("earthx-admin-api", SERVICE_SECRET):
                return httpx.Response(401, json={"error": "unauthorized_client"})
            return httpx.Response(200, json={"access_token": SERVICE_TOKEN, "expires_in": 300})
        if (form.get("client_id"), form.get("client_secret")) != ("earthx-api", CLIENT_SECRET):
            return httpx.Response(401, json={"error": "unauthorized_client"})
        code = self.codes.pop(form.get("code", ""), None)
        if code is None or form.get("redirect_uri") != f"{PUBLIC_URL}/account/callback":
            return httpx.Response(400, json={"error": "invalid_grant"})
        if _challenge(form.get("code_verifier", "")) != code.challenge:
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE"})
        user = self.users[code.subject]
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": f"{PUBLIC_URL}/auth/realms/earthx",
            "sub": user.subject,
            "aud": "earthx-api",
            "azp": "earthx-api",
            "exp": now + 300,
            "iat": now,
            "auth_time": code.auth_time,
            "nonce": code.nonce,
            "sid": code.sid,
            "email": user.email,
            "email_verified": user.email_verified,
            "earthx_roles": list(user.roles),
        }
        for name, value in self.claims.items():
            if value is None:
                claims.pop(name, None)
            else:
                claims[name] = value
        token = jwt.encode(claims, self.sign_with or self.key, algorithm="RS256", headers={"kid": self.kid} | self.header)
        return httpx.Response(200, json={"id_token": token, "access_token": "unused", "refresh_token": "unused"})

    def _admin(self, request: httpx.Request, path: str) -> httpx.Response:
        rest = path.removeprefix("/admin/realms/earthx")
        if rest.startswith("/sessions/"):
            self.sessions.discard(rest.removeprefix("/sessions/"))
            return httpx.Response(204)
        if rest.startswith("/events"):
            return httpx.Response(200, json=self.events)
        if rest == "/users":
            first = int(request.url.params.get("first", "0"))
            size = int(request.url.params.get("max", "100"))
            page = list(self.users.values())[first : first + size]
            return httpx.Response(200, json=[_brief(user) for user in page])
        subject = rest.removeprefix("/users/").split("/")[0]
        user = self.users.get(subject)
        if user is None:
            return httpx.Response(404, json={"error": "User not found"})
        if rest.endswith("/credentials"):
            return httpx.Response(200, json=user.passkeys)
        if request.method == "DELETE":
            del self.users[subject]
            return httpx.Response(204)
        return httpx.Response(200, json=_brief(user))


def _brief(user: FixtureUser) -> dict[str, Any]:
    return {
        "id": user.subject,
        "username": user.email,
        "email": user.email,
        "emailVerified": user.email_verified,
        "createdTimestamp": user.created_ms,
        "enabled": True,
    }


def _form(request: httpx.Request) -> list[tuple[str, str]]:
    return [(name, values[0]) for name, values in parse_qs(request.content.decode("ascii")).items()]


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
