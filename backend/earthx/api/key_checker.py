"""The way `api` checks a user's key at its provider (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §4, §5).

`identity` hands over the provider, the kind and the values of a key and gets one of four answers back; it knows no
provider, host or request. Here the values become a :class:`~earthx.readers.credential.Credential`, and
:func:`~earthx.readers.key_check.check_key` reads one byte of the provider's check object through the gateway of the
process, signed with the key, in up to five attempts over connections of their own (M5-47 plan §3.11). The log line names the provider and a short reason, never a value, an address or a word
of the answer.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from earthx.catalog.providers import KeyProvider
from earthx.gateway import Gateway
from earthx.identity.keys import CheckOutcome
from earthx.identity.user_keys import Secret
from earthx.readers.credential import Credential
from earthx.readers.key_check import KeyState, check_key

LOGGER = logging.getLogger("earthx.api.keys")

_OUTCOMES = {
    KeyState.VALID: CheckOutcome.VALID,
    KeyState.INVALID: CheckOutcome.INVALID,
    KeyState.UNKNOWN: CheckOutcome.UNKNOWN,
    KeyState.UNAVAILABLE: CheckOutcome.UNAVAILABLE,
}


class KeyChecker:
    """A :class:`~earthx.identity.keys.KeyCheck` over ``providers`` and ``gateway``. A provider it does not know, or a
    kind other than the provider's, is *unavailable*: the key is neither stored nor deleted for it."""

    def __init__(self, providers: Mapping[str, KeyProvider], gateway: Gateway) -> None:
        self._providers = providers
        self._gateway = gateway

    async def __call__(
        self, provider: str, kind: str, values: Mapping[str, Secret], *, strict: bool = False
    ) -> CheckOutcome:
        spec = self._providers.get(provider)
        if spec is None or spec.credential.value != kind or spec.check != "s3_range":
            LOGGER.warning("key check impossible", extra={"provider": provider, "key_check": "no_way"})
            return CheckOutcome.UNAVAILABLE
        try:
            credential = Credential(provider, kind, {name: secret.reveal() for name, secret in values.items()})
        except ValueError:
            LOGGER.warning("key check impossible", extra={"provider": provider, "key_check": "values"})
            return CheckOutcome.UNAVAILABLE
        result = await check_key(
            credential, spec.check_url, region=spec.s3_region, gateway=self._gateway, strict=strict
        )
        LOGGER.info(
            "key checked",
            extra={
                "provider": provider,
                "key_check": result.reason,
                "key_state": result.state.value,
                "key_check_attempts": result.attempts,
            },
        )
        return _OUTCOMES[result.state]
