"""Only `jobs/key_socket.py` connects to a socket of its own; only `api/key_socket.py` binds one (M5-48 plan §4;
Auflage Otto zu J1, 23.12.2026; KLAERUNGEN B8, Nachtrag Otto 23.12.2026).

A walk over the syntax tree of every module of the package, which also sees an import inside a function. The standard
library's ``socket`` and ``_socket`` are imported only where the list below says, and use only the names it gives;
nothing anywhere asks ``asyncio`` or a loop for a connection or a server of its own. The HTTP clients are the matter of
``test_no_outbound_outside_gateway.py`` and the contract ``http-only-in-gateway``; the database driver and the object
store's client open their own connections to the platform's own services, which B8 allows.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "earthx"

#: Who imports ``socket`` and which of its names each one uses.
ALLOWED = {
    "jobs/key_socket.py": frozenset({"socket", "AF_UNIX", "SOCK_STREAM", "SHUT_WR"}),
    "api/key_socket.py": frozenset({"gethostname"}),
    "jobs/worker.py": frozenset({"gethostname"}),
    "gateway/resolver.py": frozenset({"getaddrinfo", "SOCK_STREAM"}),
}
#: Calls that open a connection or a server through asyncio, and the one module that may make each.
ASYNC_OPENERS = {
    "start_unix_server": "api/key_socket.py",
    "open_unix_connection": None,
    "create_unix_connection": None,
    "create_unix_server": None,
    "open_connection": None,
    "create_connection": None,
    "start_server": None,
    "create_server": None,
    "sock_connect": None,
    "socketpair": None,
}


def _modules() -> list[Path]:
    return sorted(path for path in PACKAGE.rglob("*.py") if "__pycache__" not in path.parts)


def _name(path: Path) -> str:
    return path.relative_to(PACKAGE).as_posix()


def _socket_uses(tree: ast.AST) -> tuple[bool, set[str]]:
    """Whether the module imports ``socket``/``_socket``, and the names it reads from it."""
    imported, names, aliases = False, set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ("socket", "_socket"):
                    imported = True
                    aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module in ("socket", "_socket"):
            imported = True
            names.update(alias.name for alias in node.names)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
            names.add(node.attr)
    return imported, names


@pytest.mark.parametrize("path", _modules(), ids=_name)
def test_a_module_uses_sockets_only_as_allowed(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported, names = _socket_uses(tree)
    name = _name(path)
    if imported:
        assert name in ALLOWED, f"{name} imports socket"
        assert names <= ALLOWED[name], f"{name} uses socket.{sorted(names - ALLOWED[name])}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ASYNC_OPENERS:
            assert ASYNC_OPENERS[node.attr] == name, f"{name} opens a connection or a server: {node.attr}"


def test_the_client_opens_unix_sockets_alone() -> None:
    tree = ast.parse((PACKAGE / "jobs" / "key_socket.py").read_text(encoding="utf-8"))
    families = [
        node.args[0].attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "socket"
    ]
    assert families == ["AF_UNIX"]


def test_the_list_names_modules_that_exist() -> None:
    names = {_name(path) for path in _modules()}
    assert set(ALLOWED) <= names
    assert {module for module in ASYNC_OPENERS.values() if module} <= names


def test_the_walk_sees_a_socket_inside_a_function(tmp_path: Path) -> None:
    hidden = "def f():\n    import socket as s\n    return s.create_connection(('h', 1))\n"
    imported, names = _socket_uses(ast.parse(hidden))
    assert imported and names == {"create_connection"}
    tree = ast.parse("async def f(loop):\n    await loop.create_unix_connection(None, '/x')\n")
    assert any(isinstance(node, ast.Attribute) and node.attr in ASYNC_OPENERS for node in ast.walk(tree))
