"""Probes of a key host for the measuring tool of M5-47 (plan §4.2), and for nothing else.

The values of a key stay in ``readers`` (M5-46 plan §3.1), so the tool in ``api`` asks here:

* :func:`range_answer`: one range with a user's key through ``gateway``, answered with a :class:`ProbeAnswer`: the
  status, the S3 ``<Code>`` of an error (a word the gateway checked, ``[A-Za-z]{1,64}``), the size of the file, whether
  an ``ETag`` came, and for a range from 0 on how its header lies (:func:`~earthx.readers.head_cache.header_layout`).
  Never the ETag itself, a byte of the file, the text of an error or an address: for ``If-Match``, the head and
  several requests at once (M4).
* :func:`signed_gdal_headers`: the signature of one ``GET`` of one path, as ``GDAL_HTTP_HEADERS``, for the comparison
  way ``/vsicurl/`` (H15 = 1, Otto 20.12.2026): GDAL gets a signature valid for that path for a few minutes, never the
  secret. The tiles of the platform never read this way.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from earthx.gateway import Gateway, UpstreamError
from earthx.readers.credential import Credential, in_use, s3_signing
from earthx.readers.head_cache import HeaderLayout, header_layout

__all__ = ["ProbeAnswer", "range_answer", "signed_gdal_headers"]

_CONTENT_RANGE = re.compile(r"bytes \d+-\d+/(\d+)")


@dataclass(frozen=True, slots=True)
class ProbeAnswer:
    """What one probe may tell: numbers, a status, an S3 code and fixed words."""

    #: The HTTP status, ``None`` where no answer came.
    status: int | None
    #: The ``<Code>`` of an S3 error answer, as the gateway read it.
    code: str | None = None
    #: The name of the failure's type where no answer came.
    kind: str | None = None
    #: The size of the file, from ``Content-Range``.
    size: int | None = None
    etag: bool = False
    layout: HeaderLayout | None = None

    @property
    def label(self) -> str:
        """``206``, ``403 AccessDenied`` or the kind of the failure."""
        if self.status is None:
            return self.kind or "no_answer"
        return f"{self.status} {self.code}" if self.code else str(self.status)


async def range_answer(
    credential: Credential,
    url: str,
    *,
    region: str,
    gateway: Gateway,
    headers: Mapping[str, str],
    first_bytes: int,
) -> ProbeAnswer:
    """One ``GET`` of ``url`` with ``headers`` (a ``Range``, maybe ``If-Match``), signed with ``credential``."""
    wanted = headers.get("Range", "")
    if not wanted.startswith("bytes="):
        raise ValueError("a probe asks for a range")
    signing = s3_signing(credential, region)
    with in_use(credential):
        try:
            response = await gateway.get(
                url, headers=dict(headers), signing=signing, retry=False, kind="keyed", first_bytes=first_bytes
            )
        except UpstreamError as error:
            return ProbeAnswer(error.status_code, code=error.code)
        except Exception as error:  # noqa: BLE001 - the kind only, never the text
            return ProbeAnswer(None, kind=type(error).__name__)
    found = _CONTENT_RANGE.fullmatch(response.headers.get("content-range", ""))
    layout = header_layout(response.content) if wanted.startswith("bytes=0-") and response.status_code == 206 else None
    return ProbeAnswer(
        response.status_code,
        size=int(found[1]) if found else None,
        etag=bool(response.headers.get("etag")),
        layout=layout,
    )


def signed_gdal_headers(credential: Credential, region: str, host: str, path: str) -> str:
    """``GDAL_HTTP_HEADERS`` that sign a ``GET`` of ``path`` (decoded, no query) on ``host``."""
    _, headers = s3_signing(credential, region).headers("GET", host, path)
    return "\r\n".join(f"{name}: {value}" for name, value in headers.items())
