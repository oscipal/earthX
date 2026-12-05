"""The key of the day (M6-16 E2, L2 = L3 = 1): per process and UTC day, in memory only, never in an output."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import sys
from datetime import date

import pytest

from earthx.gateway import day_key
from earthx.gateway.day_key import DIGEST_HEX, DayKey
from earthx.logging import JsonFormatter

PATH = "/collections/ds-1/items/FANGWERT_SZENE_TAG/asset.tif"


class Clock:
    def __init__(self, day: date) -> None:
        self.day = day

    def __call__(self) -> date:
        return self.day


def test_one_day_gives_one_digest_and_the_next_day_another() -> None:
    clock = Clock(date(2026, 12, 5))
    key = DayKey(clock)
    first = key.digest(PATH)
    assert key.digest(PATH) == first
    clock.day = date(2026, 12, 6)
    assert key.digest(PATH) != first
    clock.day = date(2026, 12, 5)
    assert key.digest(PATH) != first, "a day once left never comes back: its key is gone"


def test_two_processes_have_two_keys() -> None:
    clock = Clock(date(2026, 12, 5))
    assert DayKey(clock).digest(PATH) != DayKey(clock).digest(PATH)


def test_a_digest_is_short_hex_and_no_plain_hash() -> None:
    value = DayKey().digest(PATH)
    assert len(value) == DIGEST_HEX and int(value, 16) >= 0
    assert value != hashlib.sha256(PATH.encode()).hexdigest()[:DIGEST_HEX]


def test_text_and_bytes_digest_alike_and_nothing_is_empty() -> None:
    key = DayKey()
    assert key.digest(PATH) == key.digest(PATH.encode())
    assert key.digest("") == "" and key.digest(b"") == ""


def test_the_key_is_not_in_its_repr_nor_in_a_log_line() -> None:
    key = DayKey()
    key.digest(PATH)
    raw = key._key
    assert len(raw) == 32
    assert repr(key) == "DayKey()"
    record = logging.LogRecord("earthx.gateway", logging.INFO, __file__, 1, "gateway request", (), None)
    record.gateway_path_hmac = key.digest(PATH)
    line = JsonFormatter().format(record)
    for form in (raw.hex(), base64.b64encode(raw).decode(), str(raw)):
        assert form not in line


def test_forget_draws_a_new_key() -> None:
    key = DayKey(Clock(date(2026, 12, 5)))
    first = key.digest(PATH)
    key.forget()
    assert key.digest(PATH) != first


@pytest.mark.skipif(sys.platform == "win32", reason="fork is POSIX")
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
def test_a_forked_child_draws_its_own_key() -> None:
    parent = day_key.digest(PATH)
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - the child
        os.close(read)
        os.write(write, day_key.digest(PATH).encode())
        os._exit(0)
    os.close(write)
    child = os.read(read, 64).decode()
    os.close(read)
    os.waitpid(pid, 0)
    assert child and child != parent
    assert day_key.digest(PATH) == parent
