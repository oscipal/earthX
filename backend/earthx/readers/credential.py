"""A user's key on its way to a read (adr/0034 §5.4, §5.5; M5-46 plan §3.1, §6).

:class:`Credential` carries the provider, the kind of key and its values from the place that opened the sealed row
(``api``; in M5-48 the child of a run) to the read in ``readers``. It prints as ``Credential(<provider>)`` and nothing
more, cannot be pickled, copied or compared by value, and has no ``__dict__``: no log line, cache key, recipe, hash,
child process or JSON document can take its values along by accident. ``access`` and ``processing`` pass it on
without looking inside; only this package reads the values, and ``gateway`` gets them as bare strings in an
:class:`~earthx.gateway.sigv4.S3Signing` built per read (no type from above, plan §3.1).

**The net under the net (plan §6).** While a key is in use (:func:`in_use`), every log record the process makes has
the key's values replaced by ``[credential]`` in its message, its string fields and its traceback. The tests demand that
no value reaches a log even with this switched off; it is there for the line nobody thought of.
"""

from __future__ import annotations

import logging
import threading
import traceback
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any, NoReturn

from earthx.gateway.sigv4 import PROVIDER_ID, S3Signing

__all__ = ["KINDS", "REDACTED", "Credential", "in_use", "s3_signing"]

#: The fields of each kind of key (adr/0034 §6, M6-28 §7): only S3 so far.
KINDS: Mapping[str, tuple[str, ...]] = {"s3": ("access_key_id", "secret_access_key")}
REDACTED = "[credential]"
_MAX_VALUE_CHARS = 1024


class Credential:
    """A provider's key of one user; see the module doc."""

    __slots__ = ("_kind", "_provider", "_values")

    def __init__(self, provider: str, kind: str, values: Mapping[str, str]) -> None:
        if not isinstance(provider, str) or not PROVIDER_ID.fullmatch(provider):
            raise ValueError("provider is the id of a provider of providers.yaml")
        if kind not in KINDS:
            raise ValueError(f"kind is one of {sorted(KINDS)}")
        if not isinstance(values, Mapping) or set(values) != set(KINDS[kind]):
            raise ValueError(f"a {kind} key has exactly the values {', '.join(KINDS[kind])}")
        for value in values.values():
            # Never the value in the message: it is a key, or a typo of one.
            if not isinstance(value, str) or not value or len(value) > _MAX_VALUE_CHARS:
                raise ValueError(f"each value of a key is text of 1 to {_MAX_VALUE_CHARS} characters")
        self._provider = provider
        self._kind = kind
        self._values = tuple(values[name] for name in KINDS[kind])

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def kind(self) -> str:
        return self._kind

    def __repr__(self) -> str:
        return f"Credential({self._provider})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return format(repr(self), spec)

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return id(self)

    def _refuse(self, *_: object) -> NoReturn:
        raise TypeError("a Credential cannot be pickled or copied")

    __reduce__ = __reduce_ex__ = __getstate__ = __copy__ = __deepcopy__ = _refuse


def _values(credential: Credential) -> tuple[str, ...]:
    return credential._values  # noqa: SLF001 - this module is the one place that reads them


def s3_signing(credential: Credential, region: str) -> S3Signing:
    """The bare strings ``gateway`` signs a read with, for ``region`` of the provider (``providers.yaml``)."""
    if not isinstance(credential, Credential) or credential.kind != "s3":
        raise TypeError("an S3 read is signed with the Credential of an S3 key")
    access_key_id, secret_access_key = _values(credential)
    return S3Signing(credential.provider, access_key_id, secret_access_key, region)


_LOCK = threading.Lock()
_ACTIVE: Counter[str] = Counter()
_INSTALLED: list[bool] = []


@contextmanager
def in_use(credential: Credential) -> Iterator[None]:
    """Hide the values of ``credential`` in every log record created until the block ends (module doc)."""
    if not isinstance(credential, Credential):
        raise TypeError("in_use takes a Credential")
    hidden = {spelling for value in _values(credential) for spelling in (value, _percent(value))}
    with _LOCK:
        if not _INSTALLED:
            _install()
        _ACTIVE.update(hidden)
    try:
        yield
    finally:
        with _LOCK:
            _ACTIVE.subtract(hidden)
            for spelling in hidden:
                if _ACTIVE[spelling] <= 0:
                    del _ACTIVE[spelling]


def _percent(value: str) -> str:
    """``value`` as it stands in a URL (urllib is the gateway's alone, ``.importlinter``)."""
    keep = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    return "".join(chr(b) if b in keep else f"%{b:02X}" for b in value.encode("utf-8"))


def _scrub(text: str, hidden: list[str]) -> str:
    for value in hidden:
        text = text.replace(value, REDACTED)
    return text


def _install() -> None:
    """Wrap :meth:`logging.Logger.makeRecord` once (called under the lock): it is where every logger's record gets its
    ``extra`` fields, after the record factory has run, so a value there is caught too."""
    make = logging.Logger.makeRecord

    def make_record(self: logging.Logger, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = make(self, *args, **kwargs)
        if _ACTIVE:
            with _LOCK:
                hidden = sorted(_ACTIVE, key=len, reverse=True)
            if hidden:
                _hide(record, hidden)
        return record

    logging.Logger.makeRecord = make_record  # type: ignore[method-assign]
    _INSTALLED.append(True)


def _hide(record: logging.LogRecord, hidden: list[str]) -> None:
    record.msg = _scrub(record.getMessage(), hidden)
    record.args = None
    for name, value in list(record.__dict__.items()):
        if isinstance(value, str) and name not in {"name", "levelname", "pathname", "filename", "module", "funcName"}:
            setattr(record, name, _scrub(value, hidden))
    if record.exc_info:
        # The traceback as text, scrubbed; the exception itself (whose text could hold a value) stays out.
        record.exc_text = _scrub("".join(traceback.format_exception(*record.exc_info)), hidden).rstrip("\n")
        record.exc_redacted = record.exc_text
        record.exc_info = None
