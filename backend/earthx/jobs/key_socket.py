"""The worker's side of the socket to `api` that opens the key of a run (M5-48; docs/plans/m5/m5-48-jobs-mit-key.md
§2.1, §2.6, §9a; KLAERUNGEN B8, Nachtrag Otto 23.12.2026).

The worker holds no instance key and reads nothing of `identity`. For a run that reads with a user's key it asks `api`
over a Unix socket in a volume that only `api` and `worker` mount, with no port on any network: one line of JSON with
the run, the attempt and the ticket of the attempt, one line back with the values of the key or a refusal. The supervisor
hands the values to the child over the pipe at once and keeps nothing of them. A refusal of the source is reported the
same way, with the second ticket, so that `api` checks the key (H23); the worker never deletes or locks a key.

This is the one module of the platform that connects to a socket of its own (the test of the Auflage J1 reads every
module for it), and it connects only to ``AF_UNIX`` sockets in :data:`SOCKET_DIR_ENV`. Nothing it sends or receives is
logged, not even its length; an error is named by its class.
"""

from __future__ import annotations

import json
import os
import socket
import stat
from collections.abc import Mapping
from pathlib import Path

__all__ = [
    "MAX_LINE",
    "SOCKET_DIR_ENV",
    "TIMEOUT_S",
    "KeyUnreachable",
    "open_key",
    "report_refusal",
    "socket_dir",
    "socket_dir_ready",
]

#: The directory of the sockets of `api` (the volume of both services).
SOCKET_DIR_ENV = "EARTHX_KEY_SOCKET_DIR"
#: The most one answer may hold, the line break included (plan §2.1).
MAX_LINE = 1024
#: How long one question waits for its answer.
TIMEOUT_S = 5.0
#: The codes of a refusal the worker reports (``readers.keyed.INVALID_KEY_CODES``, named here: `jobs` imports no `readers`).
REPORTED_CODES = frozenset({"InvalidAccessKeyId", "SignatureDoesNotMatch"})
_MAX_SOCKETS = 8


class KeyUnreachable(Exception):
    """No socket of `api` answered; the run goes back to the queue (``key_unreachable``). The text names nothing."""


def socket_dir(environ: Mapping[str, str] = os.environ) -> Path | None:
    """The directory of :data:`SOCKET_DIR_ENV`, ``None`` where it is not set (no keyed runs on this worker)."""
    raw = environ.get(SOCKET_DIR_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        raise ValueError(f"{SOCKET_DIR_ENV} is an absolute directory")
    return path


def socket_dir_ready(directory: Path) -> bool:
    """The volume is there as `compose` mounts it: a directory, not a link, open to its owner and group alone (0770)."""
    try:
        found = os.lstat(directory)
    except OSError:
        return False
    return stat.S_ISDIR(found.st_mode) and stat.S_IMODE(found.st_mode) & 0o007 == 0


def _sockets(directory: Path) -> list[Path]:
    try:
        names = sorted(entry for entry in directory.iterdir() if entry.suffix == ".sock" and entry.is_socket())
    except OSError:
        return []
    return names[:_MAX_SOCKETS]


def _ask(path: Path, question: dict[str, object]) -> dict[str, object] | None:
    """One question to the socket at ``path``; ``None`` if it does not answer in time or answers nothing usable."""
    line = json.dumps(question, separators=(",", ":")).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(TIMEOUT_S)
            connection.connect(str(path))
            connection.sendall(line)
            connection.shutdown(socket.SHUT_WR)
            answer = b""
            while len(answer) <= MAX_LINE:
                chunk = connection.recv(MAX_LINE + 1 - len(answer))
                if not chunk:
                    break
                answer += chunk
    except OSError:
        return None
    if len(answer) > MAX_LINE or not answer.endswith(b"\n"):
        return None
    try:
        document = json.loads(answer)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def _first_answer(directory: Path, question: dict[str, object]) -> dict[str, object]:
    for path in _sockets(directory):
        answer = _ask(path, question)
        if answer is not None:
            return answer
    raise KeyUnreachable("no socket of api answered")


def open_key(directory: Path, run_id: int, attempt: int, ticket: str) -> dict[str, str] | None:
    """The values of the key of the run, or ``None`` if `api` refuses (no key, no grant, a ticket used or late).

    Raises :class:`KeyUnreachable` if no socket answers.
    """
    answer = _first_answer(directory, {"ticket": ticket, "run": run_id, "attempt": attempt})
    values = answer.get("values")
    if (
        isinstance(values, dict)
        and values
        and all(isinstance(name, str) and isinstance(value, str) for name, value in values.items())
    ):
        return dict(values)
    return None


def report_refusal(directory: Path, run_id: int, attempt: int, ticket: str, code: str) -> bool:
    """Tell `api` that the source refused the key of the run with ``code``; ``True`` if it took the report."""
    if code not in REPORTED_CODES:
        raise ValueError("a refusal is reported with an S3 code of a key")
    try:
        answer = _first_answer(directory, {"report": ticket, "run": run_id, "attempt": attempt, "code": code})
    except KeyUnreachable:
        return False
    return answer.get("reported") is True
