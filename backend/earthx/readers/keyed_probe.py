"""Two probes of a key host for the measuring tool of M5-47 (plan §4.2), and for nothing else.

The values of a key stay in ``readers`` (M5-46 plan §3.1), so the tool in ``api`` asks here:

* :func:`range_outcome`: one range with a user's key through ``gateway``, answered with its status (or the kind of the
  failure), never with anything of the answer: for ``If-Match`` and for several requests at once (M4).
* :func:`signed_gdal_headers`: the signature of one ``GET`` of one path, as ``GDAL_HTTP_HEADERS``, for the comparison
  way ``/vsicurl/`` (H15 = 1, Otto 20.12.2026): GDAL gets a signature valid for that path for a few minutes, never the
  secret. The tiles of the platform never read this way.
"""

from __future__ import annotations

from collections.abc import Mapping

from earthx.gateway import Gateway, UpstreamError
from earthx.readers.credential import Credential, in_use, s3_signing

__all__ = ["range_outcome", "signed_gdal_headers"]


async def range_outcome(
    credential: Credential,
    url: str,
    *,
    region: str,
    gateway: Gateway,
    headers: Mapping[str, str],
    first_bytes: int,
) -> str:
    """The status of one ``GET`` of ``url`` with ``headers`` (a ``Range``, maybe ``If-Match``), signed with
    ``credential``; for a failure without status the name of its kind."""
    if "Range" not in headers:
        raise ValueError("a probe asks for a range")
    signing = s3_signing(credential, region)
    with in_use(credential):
        try:
            response = await gateway.get(
                url, headers=dict(headers), signing=signing, retry=False, kind="keyed", first_bytes=first_bytes
            )
        except UpstreamError as error:
            return str(error.status_code)
        except Exception as error:  # noqa: BLE001 - the kind only, never the text
            return type(error).__name__
    return str(response.status_code)


def signed_gdal_headers(credential: Credential, region: str, host: str, path: str) -> str:
    """``GDAL_HTTP_HEADERS`` that sign a ``GET`` of ``path`` (decoded, no query) on ``host``."""
    _, headers = s3_signing(credential, region).headers("GET", host, path)
    return "\r\n".join(f"{name}: {value}" for name, value in headers.items())
