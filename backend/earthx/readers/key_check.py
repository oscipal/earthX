"""Whether a provider accepts a user's key (adr/0034 §6.1, §6.3; M5-46 plan §4).

One ``GET`` of the first byte of the provider's check object (``check_object`` of ``providers.yaml``), signed through
``gateway``, one attempt, at most :data:`CHECK_TIMEOUT_S`. Not ``HEAD``: with a key it does not accept, S3 answers a
``HEAD`` with a bare ``403``, a ``GET`` with the code in its XML (Otto's measurement M1, 19.12.2026).

Only ``InvalidAccessKeyId`` and ``SignatureDoesNotMatch`` make a key invalid; everything else that is not a ``2xx``
makes it *unavailable*, which keeps a stored key (plan §4.2, G4 = 1): deleting it is not undone, and a fault on our side
(an object moved, a region wrong) must not delete keys. ``reason`` is a short code for the log; neither it nor anything
else here holds a word of the answer, the key or the address.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum

from earthx.gateway import Gateway, GatewayError, UpstreamError, UpstreamTimeout, UpstreamUnreachable
from earthx.readers.credential import Credential, in_use, s3_signing
from earthx.readers.keyed import INVALID_KEY_CODES

__all__ = ["CHECK_TIMEOUT_S", "KeyCheckResult", "KeyState", "check_key"]

CHECK_TIMEOUT_S = 5.0


class KeyState(Enum):
    VALID = "valid"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class KeyCheckResult:
    state: KeyState
    #: A short code for the log: ``ok``, ``invalid_key_id``, ``signature``, ``denied``, ``object_missing``,
    #: ``status_4xx``, ``rate_limited``, ``source_5xx``, ``timeout``, ``unreachable``, ``redirected``, ``gateway``.
    reason: str


def _rejected(error: UpstreamError) -> KeyCheckResult:
    if error.code in INVALID_KEY_CODES:
        reason = "invalid_key_id" if error.code == "InvalidAccessKeyId" else "signature"
        return KeyCheckResult(KeyState.INVALID, reason)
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
    return KeyCheckResult(KeyState.UNAVAILABLE, reason)


async def check_key(credential: Credential, url: str, *, region: str, gateway: Gateway) -> KeyCheckResult:
    """Check ``credential`` against the check object at ``url``, signed for ``region``; see the module doc."""
    signing = s3_signing(credential, region)
    result: KeyCheckResult
    with in_use(credential):
        try:
            response = await asyncio.wait_for(
                gateway.get(
                    url, headers={"Range": "bytes=0-0"}, signing=signing, retry=False, kind="key_check", first_bytes=1
                ),
                CHECK_TIMEOUT_S,
            )
        except UpstreamError as error:
            result = _rejected(error)
        except (TimeoutError, UpstreamTimeout):
            result = KeyCheckResult(KeyState.UNAVAILABLE, "timeout")
        except UpstreamUnreachable:
            result = KeyCheckResult(KeyState.UNAVAILABLE, "unreachable")
        except GatewayError:
            result = KeyCheckResult(KeyState.UNAVAILABLE, "gateway")
        else:
            if response.url != url:
                # Followed unsigned to another address: what answered there says nothing about the key.
                result = KeyCheckResult(KeyState.UNAVAILABLE, "redirected")
            elif 200 <= response.status_code < 300:
                result = KeyCheckResult(KeyState.VALID, "ok")
            else:
                result = KeyCheckResult(KeyState.UNAVAILABLE, "status_other")
    return result
