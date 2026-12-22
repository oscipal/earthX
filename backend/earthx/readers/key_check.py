"""Whether a provider accepts a user's key (adr/0034 §6.1, §6.3; M5-46 plan §4; M5-47 plan §3.11).

A ``GET`` of the first byte of the provider's check object (``check_object`` of ``providers.yaml``), signed through
``gateway``, at most :data:`CHECK_TIMEOUT_S` each. Not ``HEAD``: with a key it does not accept, S3 answers a ``HEAD``
with a bare ``403``, a ``GET`` with the code in its XML (Otto's measurement M1, 19.12.2026).

Up to :data:`ATTEMPTS` attempts, each over a connection of its own (H22 = 1, Otto 21.12.2026): behind the load balancer
of CDSE a new key is known on some connections and not yet on others. The assumption, each measured once (§3.11): an
unknown key answers ``InvalidAccessKeyId``, a deleted or expired one ``SignatureDoesNotMatch``. So:

- a ``2xx`` makes the key *valid* (confirmed), and ends the check;
- ``SignatureDoesNotMatch`` makes it *invalid* and ends the check; with ``strict`` (a stored key, H23) only when every
  attempt says so, and the check goes on;
- ``InvalidAccessKeyId`` alone, or mixed with answers that say nothing of the key, makes it *unknown* (not yet or not
  now known to the provider; H26 = 1);
- everything else makes it *unavailable*, which keeps a stored key (M5-46 plan §4.2, G4 = 1). A ``429`` and the answers
  that would only repeat themselves (the object missing, a refusal of the bucket, a redirect, a refusal of our gateway)
  end the check at once; no answer and a ``5xx`` are tried again.

``reason`` is a short code for the log; neither it nor anything else here holds a word of the answer, the key or the
address.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from enum import Enum

from earthx.gateway import (
    Gateway,
    GatewayError,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    on_a_new_connection,
)
from earthx.readers.credential import Credential, in_use, s3_signing

__all__ = [
    "ATTEMPTS",
    "CHECK_BUDGET_S",
    "CHECK_TIMEOUT_S",
    "REJECTED_KEY_CODE",
    "UNKNOWN_KEY_CODE",
    "KeyCheckResult",
    "KeyState",
    "check_key",
]

CHECK_TIMEOUT_S = 5.0
#: Attempts of one check, and the time all of them together may take (plan §3.11).
ATTEMPTS = 5
CHECK_BUDGET_S = 15.0
_clock = time.monotonic

#: The two codes of :data:`earthx.readers.keyed.INVALID_KEY_CODES`, told apart (plan §3.11).
UNKNOWN_KEY_CODE = "InvalidAccessKeyId"
REJECTED_KEY_CODE = "SignatureDoesNotMatch"


class KeyState(Enum):
    VALID = "valid"
    INVALID = "invalid"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class KeyCheckResult:
    state: KeyState
    #: A short code for the log: ``ok``, ``invalid_key_id``, ``signature``, ``denied``, ``object_missing``,
    #: ``status_4xx``, ``rate_limited``, ``source_5xx``, ``timeout``, ``unreachable``, ``redirected``, ``gateway``; that
    #: of the attempt that decided, or of the last one.
    reason: str
    #: The attempts sent.
    attempts: int = 1

    @property
    def code(self) -> str | None:
        """The S3 code that made the key invalid or unknown, for the audit (plan §3.11); nothing else of an answer."""
        if self.state is KeyState.INVALID:
            return REJECTED_KEY_CODE
        if self.state is KeyState.UNKNOWN:
            return UNKNOWN_KEY_CODE
        return None


#: Reasons after which another attempt would only hear the same; ``rate_limited`` asks the source to rest.
_FINAL = frozenset({"denied", "object_missing", "status_4xx", "status_other", "rate_limited", "redirected", "gateway"})


def _rejected(error: UpstreamError) -> tuple[KeyState, str]:
    if error.code == UNKNOWN_KEY_CODE:
        return KeyState.UNKNOWN, "invalid_key_id"
    if error.code == REJECTED_KEY_CODE:
        return KeyState.INVALID, "signature"
    status = error.status_code
    if status == 403 and error.code == "AccessDenied":
        reason = "denied"
    elif status == 404:
        reason = "object_missing"
    elif status == 429:
        reason = "rate_limited"
    elif status >= 500:
        reason = "source_5xx"
    else:
        reason = "status_4xx" if 400 <= status < 500 else "status_other"
    return KeyState.UNAVAILABLE, reason


async def _attempt(credential: Credential, url: str, region: str, gateway: Gateway) -> tuple[KeyState, str]:
    signing = s3_signing(credential, region)
    with in_use(credential), on_a_new_connection():
        try:
            response = await asyncio.wait_for(
                gateway.get(
                    url, headers={"Range": "bytes=0-0"}, signing=signing, retry=False, kind="key_check", first_bytes=1
                ),
                CHECK_TIMEOUT_S,
            )
        except UpstreamError as error:
            return _rejected(error)
        except (TimeoutError, UpstreamTimeout):
            return KeyState.UNAVAILABLE, "timeout"
        except UpstreamUnreachable:
            return KeyState.UNAVAILABLE, "unreachable"
        except GatewayError:
            return KeyState.UNAVAILABLE, "gateway"
    if response.url != url:
        # Followed unsigned to another address: what answered there says nothing about the key.
        return KeyState.UNAVAILABLE, "redirected"
    if 200 <= response.status_code < 300:
        return KeyState.VALID, "ok"
    return KeyState.UNAVAILABLE, "status_other"


async def check_key(
    credential: Credential,
    url: str,
    *,
    region: str,
    gateway: Gateway,
    attempts: int = ATTEMPTS,
    strict: bool = False,
) -> KeyCheckResult:
    """Check ``credential`` against the check object at ``url``, signed for ``region``; see the module doc."""
    started = _clock()
    states: list[KeyState] = []
    reason = "gateway"
    for _ in range(attempts):
        state, reason = await _attempt(credential, url, region, gateway)
        states.append(state)
        if state is KeyState.VALID or (state is KeyState.INVALID and not strict) or reason in _FINAL:
            break
        if _clock() - started >= CHECK_BUDGET_S:
            break
    sent = len(states)
    if KeyState.VALID in states:
        return KeyCheckResult(KeyState.VALID, "ok", sent)
    if KeyState.INVALID in states and (not strict or (sent == attempts and set(states) == {KeyState.INVALID})):
        return KeyCheckResult(KeyState.INVALID, "signature", sent)
    if KeyState.UNKNOWN in states:
        return KeyCheckResult(KeyState.UNKNOWN, "invalid_key_id", sent)
    return KeyCheckResult(KeyState.UNAVAILABLE, reason if reason != "signature" else "mixed", sent)
