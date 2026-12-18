"""``robots.txt`` after RFC 9309: read the rules, answer whether a path may be fetched.

Pure parsing, no network: the client fetches the file and asks :class:`RobotsRules`
(M5-18 §3.3). The groups for our own product token and for the tokens we used
before win over ``*`` (M6-32): each token with a group is asked on its own, and a
path is allowed only if every one of them allows it. Within a token's groups the
longest matching rule decides, ``Allow`` on a tie; ``*`` and ``$`` work in paths.
``Crawl-delay`` is not part of RFC 9309, but is read as a courtesy (M5-18 F5): the
longest of the groups that apply.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import quote

# RFC 9309 §2.5: a crawler must parse at least the first 500 KiB.
MAX_ROBOTS_BYTES = 500 * 1024
ROBOTS_PATH = "/robots.txt"

_PERCENT = re.compile(r"%[0-9a-fA-F]{2}")
# Everything printable in ASCII stays as written; the rest is percent-encoded (RFC 9309 §2.2.2).
_SAFE = "".join(chr(code) for code in range(33, 127) if chr(code) != "%")


def _normalize(text: str) -> str:
    encoded = quote(text, safe=_SAFE + "%")
    return _PERCENT.sub(lambda match: match.group(0).upper(), encoded)


@dataclass(frozen=True)
class _Rule:
    allow: bool
    pattern: str
    regex: re.Pattern[str]

    @classmethod
    def build(cls, allow: bool, raw: str) -> _Rule:
        pattern = _normalize(raw)
        anchored = pattern.endswith("$")
        body = pattern[:-1] if anchored else pattern
        regex = ".*".join(re.escape(part) for part in body.split("*")) + ("$" if anchored else "")
        return cls(allow=allow, pattern=pattern, regex=re.compile(regex))


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[_Rule] = field(default_factory=list)
    crawl_delay: float | None = None


def describe(rule: _Rule) -> tuple[str, ...]:
    """What kind of rule decided, without its path (A4, Otto 01.12.2026): ``rule:root`` (all of the site),
    ``rule:prefix`` (a literal start of the path) or ``rule:pattern`` (with ``*`` or ``$``), and ``depth:<n>``, the
    number of path segments the rule names before any wildcard."""
    if rule.pattern == "/":
        return ("rule:root", "depth:0")
    literal = re.split(r"[*$]", rule.pattern, maxsplit=1)[0]
    depth = min(9, len([part for part in literal.split("/") if part]))
    kind = "rule:pattern" if literal != rule.pattern else "rule:prefix"
    return (kind, f"depth:{depth}")


@dataclass(frozen=True)
class _Ruleset:
    """The merged rules of one token's groups, or of ``*``; ``whose``: ``product``, ``former`` or ``star``."""

    whose: str
    rules: tuple[_Rule, ...]

    def deciding(self, target: str) -> _Rule | None:
        best: _Rule | None = None
        for rule in self.rules:
            if not rule.regex.match(target):
                continue
            if best is None or len(rule.pattern) > len(best.pattern):
                best = rule
            elif len(rule.pattern) == len(best.pattern) and rule.allow:
                best = rule
        return best


@dataclass(frozen=True)
class RobotsRules:
    """The rules that apply to our tokens on one host: one ruleset per token with a group of its own (the current
    first), else the one of ``*``. ``group``: whose answer counts first (``product``, ``former``, ``star``, ``none``)."""

    rulesets: tuple[_Ruleset, ...] = ()
    crawl_delay: float | None = None

    @classmethod
    def allow_all(cls) -> RobotsRules:
        return cls()

    @property
    def group(self) -> str:
        return self.rulesets[0].whose if self.rulesets else "none"

    @classmethod
    def parse(cls, content: bytes, product: str, former: Iterable[str] = ()) -> RobotsRules:
        """The rules for ``product`` and each ``former`` token (case-insensitive) that has a group, else for ``*``,
        else none."""
        text = content[:MAX_ROBOTS_BYTES].decode("utf-8", errors="replace")
        groups: list[_Group] = []
        current: _Group | None = None
        in_agents = False
        for line in text.splitlines():
            key, sep, value = line.split("#", 1)[0].partition(":")
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if current is None or not in_agents:
                    current = _Group()
                    groups.append(current)
                current.agents.append(value.lower())
                in_agents = True
                continue
            in_agents = False
            if current is None:
                continue
            if key in {"allow", "disallow"} and value:
                current.rules.append(_Rule.build(key == "allow", value))
            elif key == "crawl-delay":
                current.crawl_delay = _delay(value, current.crawl_delay)

        tokens = [(product.lower(), "product")]
        for token in former:
            if all(token.lower() != seen for seen, _ in tokens):
                tokens.append((token.lower(), "former"))
        chosen: list[tuple[str, list[_Group]]] = []
        for token, whose in tokens:
            mine = [group for group in groups if token in group.agents]
            if mine:
                chosen.append((whose, mine))
        if not chosen:
            star = [group for group in groups if "*" in group.agents]
            if star:
                chosen.append(("star", star))
        delays = [group.crawl_delay for _, mine in chosen for group in mine if group.crawl_delay is not None]
        return cls(
            rulesets=tuple(
                _Ruleset(whose, tuple(rule for group in mine for rule in group.rules)) for whose, mine in chosen
            ),
            crawl_delay=max(delays) if delays else None,
        )

    def allows(self, path_and_query: str) -> bool:
        """Whether a path (with its query) may be fetched: every ruleset allows it. ``/robots.txt`` always may."""
        return self.refusal(path_and_query) is None

    def refusal(self, path_and_query: str) -> tuple[str, _Rule] | None:
        """Whose ruleset refuses a path (with its query) and by which rule, the current token's first; ``None`` if
        all allow it."""
        target = _normalize(path_and_query or "/")
        if target == ROBOTS_PATH:
            return None
        for ruleset in self.rulesets:
            best = ruleset.deciding(target)
            if best is not None and not best.allow:
                return ruleset.whose, best
        return None

    def deciding(self, path_and_query: str) -> _Rule | None:
        """The rule that decides for a path (with its query): the refusing one if any refuses, else the one of the
        first ruleset; ``None`` where none matches (or for ``/robots.txt``)."""
        refused = self.refusal(path_and_query)
        if refused is not None:
            return refused[1]
        target = _normalize(path_and_query or "/")
        if target == ROBOTS_PATH or not self.rulesets:
            return None
        return self.rulesets[0].deciding(target)


def robots_fingerprint(content: bytes, tokens: Iterable[str]) -> str:
    """SHA-256 (hex) of a robots.txt together with the tokens it was read for (A3b F17, M6-32 F3): a changed list of
    tokens changes the answer as much as a changed file, so a remembered refusal is asked again after either."""
    names = ",".join(sorted({token.lower() for token in tokens}))
    return hashlib.sha256(names.encode("ascii") + b"\n" + content).hexdigest()


def _delay(value: str, previous: float | None) -> float | None:
    try:
        seconds = float(value)
    except ValueError:
        return previous
    if math.isnan(seconds) or seconds < 0:
        return previous
    return seconds if previous is None else max(previous, seconds)
