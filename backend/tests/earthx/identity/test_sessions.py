"""The session ID, its cookie and the cache of a process (M6-17b plan §3.2, §5; adr/0043 §7.1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from earthx.identity import sessions
from earthx.identity.sessions import Session, SessionCache


def test_an_id_has_256_bits_and_the_table_keeps_only_its_sha256() -> None:
    first, second = sessions.new_secret(), sessions.new_secret()
    assert first != second and len(first) == 43 and sessions.plausible(first)
    assert len(sessions.digest(first)) == 32 and sessions.digest(first) != first.encode()
    assert len(sessions.new_account_id()) == 22


@pytest.mark.parametrize("value", [None, "", "a" * 42, "a" * 44, "a" * 42 + "/", "a" * 42 + "="])
def test_a_value_that_cannot_be_ours_is_not_looked_up(value) -> None:
    assert not sessions.plausible(value)


def test_the_session_cookie_has_every_attribute_of_the_host_prefix() -> None:
    header = sessions.set_cookie(sessions.SESSION_COOKIE, "v", max_age=60)
    parts = [part.strip() for part in header.split(";")]
    assert parts[0] == "__Host-earthx-session=v"
    assert {"Path=/", "Secure", "HttpOnly", "SameSite=Strict", "Max-Age=60"} == set(parts[1:])
    assert "domain" not in header.lower()


def test_the_login_cookie_is_lax_because_the_way_back_from_the_idp_is_a_navigation() -> None:
    header = sessions.set_cookie(sessions.LOGIN_COOKIE, "v", max_age=600, same_site="Lax")
    assert header.startswith("__Host-earthx-login=v;") and "SameSite=Lax" in header and "Path=/;" in header


def test_the_terms_are_those_of_adr_0043() -> None:
    assert (sessions.IDLE.days, sessions.LIFETIME.days) == (14, 30)
    assert sessions.LOGIN_LIFETIME.total_seconds() == sessions.FRESH_LOGIN.total_seconds() == 600
    assert sessions.CACHE_SECONDS <= 60


def _session(name: bytes, account: str = "a" * 22) -> Session:
    now = datetime.now(UTC)
    return Session(name, account, "sub", "user", True, now, now, now)


def test_the_cache_forgets_after_its_time_and_on_request() -> None:
    clock = [0.0]
    cache = SessionCache(seconds=60, clock=lambda: clock[0])
    cache.put(_session(b"1"))
    cache.put(_session(b"2", "b" * 22))
    assert cache.get(b"1") is not None
    clock[0] = 61
    assert cache.get(b"1") is None
    cache.put(_session(b"1"))
    cache.forget(b"1")
    assert cache.get(b"1") is None
    clock[0] = 0
    cache.put(_session(b"3", "b" * 22))
    cache.forget_account("b" * 22)
    assert cache.get(b"3") is None


def test_the_cache_holds_at_most_its_size() -> None:
    cache = SessionCache(size=2)
    for name in (b"1", b"2", b"3"):
        cache.put(_session(name))
    assert cache.get(b"1") is None and cache.get(b"3") is not None
