"""The socket of the keys of runs in the running stack probe (M5-48 PR 2; docs/plans/m5/m5-48-jobs-mit-key.md §3, Otto
24.12.2026; KLAERUNGEN B8, Nachtrag Otto 23.12.2026).

    python socket_check.py api|worker|stranger

The start runs it in api and in worker (``exec``) and once as the step ``socket-stranger``, a container with the volume
``key-socket`` but as a user that is neither api's nor worker's. In api and worker the folder has mode 0770 and the one
socket in it 0660, both owned by the user and group the service runs as, and the worker may write to the socket. The
stranger may neither list the folder nor reach a socket in it: the folder refuses it before any line reaches api.
Nothing connects to api's socket here. Prints fixed words and numbers only and exits 1 where a check fails.
"""

from __future__ import annotations

import errno
import os
import socket
import stat
import sys
from pathlib import Path

FOLDER = Path("/run/earthx/keys")
SERVICES = ("api", "worker", "stranger")


def owner(found: os.stat_result) -> str:
    return f"{found.st_uid}:{found.st_gid}"


def own(found: os.stat_result) -> bool:
    return (found.st_uid, found.st_gid) == (os.geteuid(), os.getegid())


def inside(service: str, folder: Path = FOLDER) -> list[tuple[bool, str]]:
    """The checks in api or worker: folder and socket open to their owner and group alone, owned by the service."""
    try:
        found = os.lstat(folder)
    except OSError as error:
        return [(False, f"Ordner fehlt ({type(error).__name__})")]
    lines = [
        (stat.S_ISDIR(found.st_mode) and stat.S_IMODE(found.st_mode) == 0o770,
         f"Ordner {stat.S_IMODE(found.st_mode):04o} (erwartet 0770)"),
        (own(found), f"Ordner gehoert {owner(found)} (erwartet der Nutzer des Dienstes, {os.geteuid()}:{os.getegid()})"),
    ]
    sockets = [path for path in folder.iterdir() if stat.S_ISSOCK(os.lstat(path).st_mode)]
    others = [path for path in folder.iterdir() if path not in sockets]
    lines.append((len(sockets) == 1 and not others, f"im Ordner {len(sockets)} Socket(s), {len(others)} anderes (erwartet 1, 0)"))
    for path in sockets:
        bound = os.lstat(path)
        lines.append((stat.S_IMODE(bound.st_mode) == 0o660, f"Socket {stat.S_IMODE(bound.st_mode):04o} (erwartet 0660)"))
        lines.append((own(bound), f"Socket gehoert {owner(bound)} (erwartet {os.geteuid()}:{os.getegid()})"))
        if service == "worker":
            lines.append((os.access(path, os.R_OK | os.W_OK), "worker darf den Socket erreichen"))
    return lines


def stranger(folder: Path = FOLDER) -> list[tuple[bool, str]]:
    """The checks as another user: the folder can be neither listed nor passed, so no socket in it can be reached."""
    lines = []
    try:
        os.listdir(folder)
    except PermissionError:
        lines.append((True, "fremder Nutzer kann den Ordner nicht lesen"))
    except OSError as error:
        lines.append((False, f"Ordner fehlt ({type(error).__name__})"))
    else:
        lines.append((False, "fremder Nutzer liest den Ordner"))
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.connect(str(folder / "any.sock"))
    except PermissionError:
        lines.append((True, "fremder Nutzer erreicht keinen Socket im Ordner"))
    except OSError as error:
        lines.append((False, f"Verbindung scheitert anders als am Recht ({errno.errorcode.get(error.errno, 'unbekannt')})"))
    else:
        lines.append((False, "fremder Nutzer erreicht einen Socket"))
    finally:
        probe.close()
    if os.geteuid() == 0 or os.getegid() == 0:
        lines.append((False, "laeuft als root, ist also kein fremder Nutzer"))
    return lines


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in SERVICES:
        print("usage: socket_check.py api|worker|stranger", file=sys.stderr)
        return 2
    service = argv[0]
    lines = stranger() if service == "stranger" else inside(service)
    for good, said in lines:
        print(f"{'ok' if good else 'FEHLER'} socket {service}: {said}")
    return 0 if all(good for good, _ in lines) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
