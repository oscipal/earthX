"""The check of the id_token (M6-17b plan §3.3, §5, A2, A6): what a login may accept and what it refuses."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

import jwt
import pytest
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from earthx.identity import oidc
from earthx.identity.oidc import Claims, TokenError, authorization_url, role_of, valid_action, verify_id_token
from tests.earthx.identity.oidc_idp import KID, PUBLIC_URL, SUBJECT, config, jwk_of, new_key

ISSUER = f"{PUBLIC_URL}/auth/realms/earthx"
NONCE = "n" * 43


@pytest.fixture(scope="module")
def key():
    return new_key()


@pytest.fixture(scope="module")
def keys(key):
    return {"keys": [jwk_of(key)]}


def claims(**changes):
    now = int(time.time())
    values = {
        "iss": ISSUER, "sub": SUBJECT, "aud": "earthx-api", "azp": "earthx-api", "exp": now + 300, "iat": now,
        "auth_time": now, "nonce": NONCE, "sid": "abc", "email_verified": True, "earthx_roles": ["operator"],
    }
    for name, value in changes.items():
        if value is None:
            values.pop(name)
        else:
            values[name] = value
    return values


def token(key, headers=None, **changes):
    return jwt.encode(claims(**changes), key, algorithm="RS256", headers={"kid": KID} | (headers or {}))


def test_a_good_token_gives_its_claims(key, keys) -> None:
    got = verify_id_token(token(key), keys, issuer=ISSUER, nonce=NONCE)
    assert got.subject == SUBJECT and got.email_verified and got.idp_session == "abc"
    assert got.roles == {"operator"} and got.auth_time.tzinfo is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://elsewhere.example.invalid/auth/realms/earthx"},
        {"aud": "another-client"},
        {"aud": ["earthx-api", "another"], "azp": None},
        {"azp": "another-client"},
        {"nonce": "x" * 43},
        {"exp": int(time.time()) - 3600},
        {"iat": int(time.time()) + 3600},
        {"auth_time": int(time.time()) + 3600},
        {"auth_time": None},
        {"nonce": None},
        {"sub": None},
        {"exp": "soon"},
        {"earthx_roles": "operator"},
    ],
    ids=lambda changes: ",".join(changes),
)
def test_a_wrong_claim_is_refused(key, keys, changes) -> None:
    with pytest.raises(TokenError):
        verify_id_token(token(key, **changes), keys, issuer=ISSUER, nonce=NONCE)


def test_a_foreign_key_is_refused(keys) -> None:
    with pytest.raises(TokenError):
        verify_id_token(token(new_key()), keys, issuer=ISSUER, nonce=NONCE)


def test_an_unknown_kid_is_refused(key, keys) -> None:
    with pytest.raises(TokenError, match="kid"):
        verify_id_token(token(key, headers={"kid": "other"}), keys, issuer=ISSUER, nonce=NONCE)


def test_alg_none_is_refused(keys) -> None:
    unsigned = jwt.encode(claims(), None, algorithm="none", headers={"kid": KID})
    with pytest.raises(TokenError, match="algorithm"):
        verify_id_token(unsigned, keys, issuer=ISSUER, nonce=NONCE)


def test_hs256_with_the_public_key_as_secret_is_refused(key, keys) -> None:
    """The classic confusion: a token signed with HMAC over the public key must not pass as RS256."""
    public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    signing_input = b".".join(
        base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=")
        for part in ({"alg": "HS256", "typ": "JWT", "kid": KID}, claims())
    )
    signature = base64.urlsafe_b64encode(hmac.new(public, signing_input, hashlib.sha256).digest()).rstrip(b"=")
    forged = (signing_input + b"." + signature).decode()
    with pytest.raises(TokenError):
        verify_id_token(forged, keys, issuer=ISSUER, nonce=NONCE)


@pytest.mark.parametrize("change", [{"kty": "oct"}, {"use": "enc"}, {"alg": "RS512"}])
def test_a_key_that_is_not_for_rs256_signatures_is_refused(key, change) -> None:
    with pytest.raises(TokenError, match="key"):
        verify_id_token(token(key), {"keys": [jwk_of(key) | change]}, issuer=ISSUER, nonce=NONCE)


@pytest.mark.parametrize("keys", [{}, {"keys": "x"}, [], {"keys": [None]}])
def test_unusable_keys_are_refused(key, keys) -> None:
    with pytest.raises(TokenError):
        verify_id_token(token(key), keys, issuer=ISSUER, nonce=NONCE)


def test_a_huge_or_broken_token_is_refused(key, keys) -> None:
    with pytest.raises(TokenError, match="large"):
        verify_id_token(token(key, padding="x" * 20_000), keys, issuer=ISSUER, nonce=NONCE)
    with pytest.raises(TokenError, match="JWS"):
        verify_id_token("not-a-token", keys, issuer=ISSUER, nonce=NONCE)


def test_the_claims_the_login_does_not_need_are_optional(key, keys) -> None:
    got = verify_id_token(token(key, sid=None, email_verified=None, earthx_roles=None, azp=None), keys,
                          issuer=ISSUER, nonce=NONCE)
    assert got.idp_session is None and not got.email_verified and got.roles == frozenset()


def _claims(subject: str, roles: set[str]) -> Claims:
    return Claims(subject, True, datetime.now(UTC), None, frozenset(roles))


@pytest.mark.parametrize(
    ("listed", "roles", "expected"),
    [(True, {"operator"}, ("operator", False)), (True, set(), ("user", True)), (False, {"operator"}, ("user", True)),
     (False, set(), ("user", False))],
)
def test_operator_needs_the_list_and_the_realm_role(listed: bool, roles: set[str], expected) -> None:
    """A6 = 1: no operator without the second factor the realm role brings."""
    operators = frozenset({SUBJECT}) if listed else frozenset()
    assert role_of(_claims(SUBJECT, roles), operators) == expected


def test_the_authorization_url_carries_pkce_and_points_at_the_public_realm() -> None:
    verifier = "v" * 43
    url = authorization_url(config(), state="s" * 43, nonce=NONCE, verifier=verifier, fresh=True,
                            action="delete_credential:1234-abcd")
    assert url.startswith(f"{PUBLIC_URL}/auth/realms/earthx/protocol/openid-connect/auth?response_type=code&")
    assert f"code_challenge={oidc.pkce_challenge(verifier)}&code_challenge_method=S256" in url
    assert "redirect_uri=https%3A%2F%2Fplatform.example.invalid%2Faccount%2Fcallback" in url
    assert "max_age=0&prompt=login" in url and url.endswith("kc_action=delete_credential%3A1234-abcd")


def test_the_pkce_challenge_is_the_one_of_rfc_7636() -> None:
    """RFC 7636 Appendix B."""
    assert oidc.pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.mark.parametrize("action", [None, "UPDATE_EMAIL", "UPDATE_PASSWORD", "webauthn-register-passwordless",
                                    "delete_credential:0f1e2d3c-aaaa"])
def test_the_actions_of_the_account_page_are_allowed(action) -> None:
    assert valid_action(action)


@pytest.mark.parametrize("action", ["delete_account", "UPDATE_EMAIL:x", "delete_credential", "delete_credential:a/b",
                                    "delete_credential:" + "a" * 65, "", "TERMS_AND_CONDITIONS",
                                    "delete_credential:\u00e9", "delete_credential:\u0663", "delete_credential:a_b"])
def test_any_other_action_is_refused(action) -> None:
    assert not valid_action(action)
