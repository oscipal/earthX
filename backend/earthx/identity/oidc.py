"""The login as a confidential client: Authorization Code with PKCE, and the check of the ``id_token`` (adr/0043 §7.1).

`api` checks the ``id_token`` once, at the login, and throws it away (docs/plans/m6/m6-17b-konten-backend.md §3.3, A2):
RS256 only, with a key of the realm that `idp_client` read; ``iss`` is the public address of the realm, ``aud`` and
``azp`` the client, ``nonce`` the one of this login, ``exp``, ``iat`` and ``auth_time`` within bounds. No token of the
IdP is kept. ``sid`` names the session of the IdP so that logging out can end it there (A13).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import jwt

from earthx.identity.config import CLIENT_ID, REALM, IdentityConfig
from earthx.identity.idp_client import IdpClient

ALGORITHMS = ["RS256"]
LEEWAY_S = 60
MAX_TOKEN_BYTES = 16_384
OPERATOR_ROLE = "operator"
# The claim of the realm roles in the id_token of `earthx-api` (mapper in deploy/auth/realm/earthx-realm.json, A6).
ROLES_CLAIM = "earthx_roles"

# The actions a link of the account page may ask for (§3.3, A7); `delete_credential` takes the ID of a passkey.
ACTIONS = ("UPDATE_EMAIL", "UPDATE_PASSWORD", "webauthn-register-passwordless", "delete_credential")


class TokenError(Exception):
    """The id_token is not one this login may accept. The message names the check, never a claim's value."""


class UnknownKeyError(TokenError):
    """No key of the realm has the `kid` of the token: the realm may have a new key since the last read."""


@dataclass(frozen=True)
class Claims:
    subject: str
    email_verified: bool
    auth_time: datetime
    idp_session: str | None
    roles: frozenset[str]


def pkce_challenge(verifier: str) -> str:
    """``S256``: base64url of the SHA-256 of the verifier, without padding (RFC 7636 §4.2)."""
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def authorization_url(
    config: IdentityConfig,
    *,
    state: str,
    nonce: str,
    verifier: str,
    fresh: bool = False,
    action: str | None = None,
) -> str:
    """Where the browser signs in: the public address of the realm (the proxy passes `/auth/realms/earthx/*`)."""
    query = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": config.redirect_uri,
        "scope": "openid",
        "state": state,
        "nonce": nonce,
        "code_challenge": pkce_challenge(verifier),
        "code_challenge_method": "S256",
    }
    if fresh:
        query |= {"max_age": "0", "prompt": "login"}
    if action is not None:
        query["kc_action"] = action
    encoded = "&".join(f"{_quote(key)}={_quote(value)}" for key, value in query.items())
    return f"{config.public_url}/auth/realms/{REALM}/protocol/openid-connect/auth?{encoded}"


_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _quote(value: str) -> str:
    """Percent-encoding of RFC 3986 §2.1 for a query value (`urllib` is `gateway`'s alone, KLAERUNGEN B8)."""
    return "".join(c if c in _UNRESERVED else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in value)


def valid_action(action: str | None) -> bool:
    if action is None:
        return True
    name, _, argument = action.partition(":")
    if name not in ACTIONS:
        return False
    if name == "delete_credential":
        return re.fullmatch(r"[A-Za-z0-9-]{1,64}", argument) is not None
    return argument == ""


def verify_id_token(
    token: str,
    keys: Mapping[str, Any],
    *,
    issuer: str,
    nonce: str,
    now: datetime | None = None,
) -> Claims:
    """The claims of ``token`` if every check of the module docstring holds, else :class:`TokenError`.

    ``keys`` is the JWKS of the realm (``{"keys": [...]}``); the key is chosen by ``kid`` and must be an RSA key for
    signing. The header's ``alg`` is not trusted: only RS256 is accepted, whatever the token says.
    """
    if len(token) > MAX_TOKEN_BYTES:
        raise TokenError("token too large")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise TokenError("not a JWS") from None
    if header.get("alg") not in ALGORITHMS:
        raise TokenError("algorithm not allowed")
    key = _signing_key(keys, header.get("kid"))
    moment = now or datetime.now(UTC)
    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=ALGORITHMS,
            audience=CLIENT_ID,
            issuer=issuer,
            leeway=LEEWAY_S,
            options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce", "auth_time"], "verify_iat": False,
                     "verify_exp": False},
        )
    except jwt.PyJWTError as error:
        raise TokenError(type(error).__name__) from None
    _check_times(claims, moment)
    _check_party(claims)
    if not isinstance(claims["nonce"], str) or not hmac.compare_digest(claims["nonce"], nonce):
        raise TokenError("nonce does not match")
    subject = claims["sub"]
    if not isinstance(subject, str) or not 1 <= len(subject) <= 255:
        raise TokenError("sub unusable")
    sid = claims.get("sid")
    roles = claims.get(ROLES_CLAIM, [])
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        raise TokenError("roles unusable")
    return Claims(
        subject=subject,
        email_verified=claims.get("email_verified") is True,
        auth_time=datetime.fromtimestamp(claims["auth_time"], UTC),
        idp_session=sid if isinstance(sid, str) and 1 <= len(sid) <= 255 else None,
        roles=frozenset(roles),
    )


def role_of(claims: Claims, operators: frozenset[str]) -> tuple[str, bool]:
    """``operator`` only with the `sub` in ``EARTHX_OPERATORS`` **and** the realm role in the token (A6 = 1).

    The second value says whether exactly one of the two was there, which `api` logs as a warning without the ID.
    """
    listed = claims.subject in operators
    in_realm = OPERATOR_ROLE in claims.roles
    return ("operator" if listed and in_realm else "user"), listed != in_realm


def _signing_key(keys: Mapping[str, Any], kid: object) -> Any:
    candidates: Sequence[Any] = keys.get("keys", []) if isinstance(keys, Mapping) else []
    for candidate in candidates:
        if not isinstance(candidate, Mapping) or candidate.get("kid") != kid or kid is None:
            continue
        if candidate.get("kty") != "RSA" or candidate.get("use", "sig") != "sig":
            raise TokenError("key is not an RSA signing key")
        if candidate.get("alg", "RS256") not in ALGORITHMS:
            raise TokenError("key is not for RS256")
        try:
            return jwt.PyJWK.from_dict(dict(candidate), algorithm="RS256").key
        except jwt.PyJWTError:
            raise TokenError("key unusable") from None
    raise UnknownKeyError("no key of the realm with this kid")


def _check_times(claims: Mapping[str, Any], now: datetime) -> None:
    moment = now.timestamp()
    for name in ("exp", "iat", "auth_time"):
        if not isinstance(claims[name], int | float) or isinstance(claims[name], bool):
            raise TokenError(f"{name} unusable")
    if claims["exp"] <= moment - LEEWAY_S:
        raise TokenError("expired")
    if claims["iat"] > moment + LEEWAY_S:
        raise TokenError("issued in the future")
    if claims["auth_time"] > moment + LEEWAY_S or claims["auth_time"] > claims["iat"] + LEEWAY_S:
        raise TokenError("auth_time in the future")


def _check_party(claims: Mapping[str, Any]) -> None:
    """``aud`` must name the client; with more than one audience ``azp`` must be the client (OIDC Core 3.1.3.7)."""
    audience = claims["aud"]
    audiences = [audience] if isinstance(audience, str) else audience
    azp = claims.get("azp")
    if (len(audiences) > 1 or azp is not None) and azp != CLIENT_ID:
        raise TokenError("azp is not the client")


TOKEN_PATH = f"/realms/{REALM}/protocol/openid-connect/token"
CERTS_PATH = f"/realms/{REALM}/protocol/openid-connect/certs"


async def exchange_code(client: IdpClient, config: IdentityConfig, *, code: str, verifier: str) -> str:
    """The ``id_token`` for ``code``, over the back channel with the client secret (S21). The access token and any
    refresh token of the answer are dropped unread."""
    answer = await client.json(
        "token",
        "POST",
        TOKEN_PATH,
        form={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": config.redirect_uri,
            "code_verifier": verifier,
            "client_id": CLIENT_ID,
            "client_secret": config.client_secret,
        },
    )
    token = answer.get("id_token") if isinstance(answer, dict) else None
    if not isinstance(token, str):
        raise TokenError("no id_token in the answer")
    return token


async def realm_keys(client: IdpClient) -> Mapping[str, Any]:
    keys = await client.json("certs", "GET", CERTS_PATH)
    if not isinstance(keys, dict) or not isinstance(keys.get("keys"), list):
        raise TokenError("the keys of the realm are unusable")
    return keys
