"""The public name of the platform, for the texts a visitor or a user reads (M6, Entscheid Otto 02.12.2026).

The name comes from ``EARTHX_PUBLIC_NAME``, the same variable the proxy renders into the title and meta tags of the
frontend (``deploy/proxy/Caddyfile``); it stands in no code. Without it, or with a value of a form
``deploy/check-secrets.sh`` would refuse, the internal name stands in: a development machine or a test has no variable,
and a name that could carry markup never reaches a page. Internal names (the package, ``EARTHX_*``, headers such as
``X-EarthX-Source``) are not this name and do not change.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

__all__ = ["DEFAULT_NAME", "public_name"]

#: The internal name, shown where no public one is set.
DEFAULT_NAME = "EarthX"
#: A letter, then up to 31 of letters, digits, ``.``, ``_`` and ``-``: the form ``deploy/check-secrets.sh`` demands.
_FORM = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,31}")


def public_name(environ: Mapping[str, str] | None = None) -> str:
    """The display name of the platform: ``EARTHX_PUBLIC_NAME`` of ``environ`` (the process's by default) or :data:`DEFAULT_NAME`."""
    values = environ if environ is not None else os.environ
    value = values.get("EARTHX_PUBLIC_NAME", "").strip()
    return value if _FORM.fullmatch(value) else DEFAULT_NAME
