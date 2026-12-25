"""The providers whose datasets a user unlocks with a key of their own (adr/0034 §8.2, M5-44).

One file, ``backend/catalog/providers.yaml``, one entry per provider and one key per provider. It names what kind of
key the provider hands out, the fields of the form, the hosts the key may go to and the provider's pages; never a key,
an example of one or a user. Read as strictly as ``hosts.yaml``; whether the key hosts, the ``credential`` of
``hosts.yaml`` and the entries with ``W3`` agree is checked where they meet
(:class:`~earthx.catalog.registry.DatasetRegistry`). `gateway` never reads the file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from types import MappingProxyType

from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.gateway import UrlRejected, normalize_host
from earthx.gateway.policy import MAX_CONNECTIONS_PER_HOST

__all__ = ["PROVIDERS_FILE", "CredentialKind", "KeyProvider", "load_providers"]

PROVIDERS_FILE = "providers.yaml"
PROVIDER_ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
_FIELDS = {
    "title",
    "credential",
    "fields",
    "check",
    "s3_region",
    "check_object",
    "key_hosts",
    "connections_per_key",
    "job_connections_per_key",
    "create_key_url",
    "terms_url",
    "results_shareable",
    "path_checked_at",
}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# The object the check reads one byte of (M5-46 G3): ``<bucket>/<key>`` in path style, a bucket name as S3 allows it and a
# key of printable characters without query, fragment, space or backslash.
_BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
_OBJECT_KEY = re.compile(r"[!-~]{1,512}")
_REGION = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*")


class CredentialKind(Enum):
    """The kinds of key a provider may hand out (adr/0034 §6). Only the S3 key is decided (F4 = 1); CLMS and AWS
    follow the research M6-28 (M5-44 plan, R1 = 1)."""

    S3 = "s3"


@dataclass(frozen=True, slots=True)
class _Kind:
    required: frozenset[str]
    optional: frozenset[str]
    checks: frozenset[str]


_KINDS = {
    CredentialKind.S3: _Kind(
        required=frozenset({"access_key_id", "secret_access_key"}),
        optional=frozenset({"expires_on"}),
        checks=frozenset({"s3_range"}),
    ),
}


@dataclass(frozen=True, slots=True)
class KeyProvider:
    """One provider of ``providers.yaml``.

    ``fields`` are the names of the form's fields in the file's order; ``check`` names the way a key is checked:
    ``s3_range`` reads one byte of ``check_object`` (``<bucket>/<key>``) at ``check_host``, the first of the key hosts
    as the file lists them, signed for ``s3_region`` (M5-46 plan §4, G3). ``job_connections_per_key``: the part of
    ``connections_per_key`` the runs of the worker have, the tiles of `api` the rest (M5-48 J6).
    ``results_shareable``: a shared result link works without a key (adr/0034 F6), set by Otto per provider like a
    licence tier; ``false``, a result read with the key is its owner's alone (M5-48 J7). ``path_checked_at``: the day the way with the key last passed against the fixture
    server (adr/0034 §8.1), ``None`` until then.
    """

    provider_id: str
    title: str
    credential: CredentialKind
    fields: tuple[str, ...]
    check: str
    s3_region: str
    check_object: str
    check_host: str
    key_hosts: frozenset[str]
    connections_per_key: int
    job_connections_per_key: int
    create_key_url: str
    terms_url: str
    results_shareable: bool
    path_checked_at: date | None

    @property
    def check_url(self) -> str:
        """The address of the object the check reads: path style, no query."""
        return f"https://{self.check_host}/{self.check_object}"


def load_providers(path: Path) -> Mapping[str, KeyProvider]:
    """The providers of ``path`` by id, or :class:`EntryFileError` naming the file, the provider and the field."""
    data = read_yaml(path)
    if not isinstance(data, dict) or set(data) != {"providers"} or not isinstance(data["providers"], dict):
        raise EntryFileError(f"{path.name}: one key 'providers', a mapping of provider ids to their fields")
    providers = {
        provider_id: _provider(path.name, provider_id, value) for provider_id, value in data["providers"].items()
    }
    seen: dict[str, str] = {}
    for provider in providers.values():
        for host in sorted(provider.key_hosts):
            if (other := seen.setdefault(host, provider.provider_id)) != provider.provider_id:
                raise EntryFileError(f"{path.name}: {host} is a key host of {other} and {provider.provider_id}")
    return MappingProxyType(providers)


def _provider(name: str, provider_id: object, value: object) -> KeyProvider:
    if not isinstance(provider_id, str) or not PROVIDER_ID.fullmatch(provider_id):
        raise EntryFileError(f"{name}: {provider_id!r} is no provider id (lower case letters, digits and _)")
    where = f"{name}: {provider_id}"
    if not isinstance(value, dict) or set(value) != _FIELDS:
        raise EntryFileError(f"{where}: needs exactly the fields {', '.join(sorted(_FIELDS))}")
    title = value["title"]
    if not isinstance(title, str) or not title.strip() or title != title.strip():
        raise EntryFileError(f"{where}: title is text")
    try:
        credential = CredentialKind(value["credential"])
    except (ValueError, TypeError):
        raise EntryFileError(f"{where}: credential is one of {[kind.value for kind in CredentialKind]}") from None
    kind = _KINDS[credential]
    fields = value["fields"]
    if (
        not isinstance(fields, list)
        or not all(isinstance(field, str) for field in fields)
        or len(set(fields)) != len(fields)
        or not kind.required <= set(fields) <= kind.required | kind.optional
    ):
        raise EntryFileError(
            f"{where}: fields of a {credential.value} key are {', '.join(sorted(kind.required))}, "
            f"may have {', '.join(sorted(kind.optional))}, each once"
        )
    check = value["check"]
    if check not in kind.checks:
        raise EntryFileError(f"{where}: check of a {credential.value} key is one of {sorted(kind.checks)}")
    hosts = value["key_hosts"]
    key_hosts = _key_hosts(where, hosts)
    connections = value["connections_per_key"]
    if (
        isinstance(connections, bool)
        or not isinstance(connections, int)
        or not 1 <= connections <= MAX_CONNECTIONS_PER_HOST
    ):
        raise EntryFileError(f"{where}: connections_per_key is a whole number from 1 to {MAX_CONNECTIONS_PER_HOST}")
    jobs = value["job_connections_per_key"]
    if isinstance(jobs, bool) or not isinstance(jobs, int) or not 1 <= jobs < connections:
        raise EntryFileError(
            f"{where}: job_connections_per_key is a whole number from 1 to less than connections_per_key"
        )
    shareable = value["results_shareable"]
    if not isinstance(shareable, bool):
        raise EntryFileError(f"{where}: results_shareable is true or false, set by Otto (adr/0034 F6)")
    return KeyProvider(
        provider_id=provider_id,
        title=title,
        credential=credential,
        fields=tuple(fields),
        check=check,
        s3_region=_region(where, value["s3_region"]),
        check_object=_check_object(where, value["check_object"]),
        check_host=hosts[0],
        key_hosts=key_hosts,
        connections_per_key=connections,
        job_connections_per_key=jobs,
        create_key_url=_page(where, "create_key_url", value["create_key_url"]),
        terms_url=_page(where, "terms_url", value["terms_url"]),
        results_shareable=shareable,
        path_checked_at=_day(where, value["path_checked_at"]),
    )


def _key_hosts(where: str, hosts: object) -> frozenset[str]:
    if not isinstance(hosts, list) or not hosts or not all(isinstance(host, str) for host in hosts):
        raise EntryFileError(f"{where}: key_hosts is a list of host names, at least one")
    if len(set(hosts)) != len(hosts):
        raise EntryFileError(f"{where}: key_hosts names a host twice")
    for host in hosts:
        try:
            spelled = normalize_host(host)
        except UrlRejected as error:
            raise EntryFileError(f"{where}: {host!r} is not a host name ({error.reason})") from None
        if spelled != host:
            raise EntryFileError(f"{where}: write the key host as {spelled}")
    return frozenset(hosts)


def _region(where: str, region: object) -> str:
    if not isinstance(region, str) or not _REGION.fullmatch(region):
        raise EntryFileError(f"{where}: s3_region is a region code of lower-case letters, digits and -")
    return region


def _check_object(where: str, value: object) -> str:
    bucket, _, key = value.partition("/") if isinstance(value, str) else ("", "", "")
    fit = (
        _BUCKET.fullmatch(bucket) is not None
        and _OBJECT_KEY.fullmatch(key) is not None
        and not any(character in key for character in "?#\\%")
        and not any(segment in {"", ".", ".."} for segment in key.split("/"))
    )
    if not fit:
        raise EntryFileError(
            f"{where}: check_object is <bucket>/<key> in path style, without query, fragment, %, empty, . or .. parts"
        )
    return value


def _page(where: str, field: str, url: object) -> str:
    """A public page of the provider: ``https``, a host, no user, port, query or fragment (no identifier in the repo)."""
    # Split by hand: urllib is the gateway's alone (.importlinter, http-only-in-gateway).
    rest = url.removeprefix("https://") if isinstance(url, str) and url.startswith("https://") else None
    host = rest.partition("/")[0] if rest is not None else ""
    fit = (
        rest is not None
        and _HOST.fullmatch(host) is not None
        and not any(character in url for character in "?#")
        and not any(character.isspace() for character in url)
    )
    if not fit:
        raise EntryFileError(f"{where}: {field} is an https address without user, port, query or fragment")
    return url


def _day(where: str, value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, str) and _DAY.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise EntryFileError(f"{where}: path_checked_at is a day (YYYY-MM-DD) or null")
