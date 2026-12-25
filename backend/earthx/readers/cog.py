"""Partial COG reads on rio-tiler, behind the gateway (adr/0006 §5.1).

This module is the place where an asset address becomes something GDAL may open,
and it is the only one: `access` renders and `api` resolves, but neither of them
builds a path. KLAERUNGEN B8 asks for exactly that — one place that decides
whether an address may be fetched — and adr/0006 §3.3 names the two properties
that make the promise checkable rather than merely stated:

* **Every address passes ``check_url``.** :func:`asset_path` is the only way to
  build an :class:`AssetPath`, and it has no branch that skips the check.
* **A plain string cannot become a dataset.** :class:`CogReader` refuses anything
  but an :class:`AssetPath`, so even a factory whose path dependency was replaced
  by a free ``url`` parameter would open nothing.

Only ``https``: ``gateway.inspect_url`` refuses every other scheme, so ``s3://``
never gets here (adr/0006 §5 "Zu Frage 6"). What this module cannot do is take
the socket away from GDAL; B8 says so, and the network policy of M6 is what
closes it.

**One position for a file with ground control points (adr/0018 F1, DS-04a).** rio-tiler places such a
file with an affine fit through its GCPs, a plain ``WarpedVRT`` with GDAL's polynomial; the two lie up to
kilometres apart (adr/0018 §4.1). :class:`CogReader` therefore opens a GCP file itself, as a ``WarpedVRT``
with a thin-plate spline through the GCPs, and hands that to rio-tiler as its ``dataset``. Tile, crop,
export, mosaic and job all read through ``CogReader.dataset``, so all of them see the same grid. The path
carries the method the registry names; a file that disagrees with it is not read.

**Radar geometry (DS-04d, adr/0018 §9.5).** A GCP file is shown by the spline, but never delivered placed by it:
crop, export and job read :attr:`CogReader.raw`, the file's own pixel grid, and write its GCPs along. A file the
platform wrote itself (a job result) is read ``as_written``: by its GCPs where it carries them, else by its geotransform.

**A file the worker fetched (A14).** A raster copy fetches its source through ``gateway`` into the work directory of
its run; it is opened from there, not from its address. :func:`local_path` makes the path of such a file: a plain name
inside that directory, nothing that leaves it. :func:`open_file` opens a path by the one driver its caller names,
never by the one GDAL would guess, so that a VRT behind a ``.tif`` reads no other file.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from contextlib import AbstractAsyncContextManager, ExitStack, asynccontextmanager
from pathlib import Path
from typing import Any, Literal, get_args

import attr
import numpy
import rasterio
from rasterio.vrt import WarpedVRT
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io.rasterio import Reader
from rio_tiler.models import ImageData
from rio_tiler.utils import has_alpha_band

from earthx.gateway import GatewayError, Policy, Resolver, UrlRejected, address_key, check_url, host_of, resolve_host
from earthx.gateway.gdal import vsicurl_path
from earthx.readers.credential import Credential
from earthx.readers.errors import AssetRejected, GeoreferenceMismatch
from earthx.readers.keyed import KeyedVia, keyed_dataset
from earthx.readers.limits import read_slot, read_turn, read_turn_async
from earthx.readers.radar_slices import slice_document, slices_of

__all__ = [
    "AS_WRITTEN",
    "AssetPath",
    "CogReader",
    "FILE_DRIVERS",
    "SPLINE_WARNINGS",
    "SPLINE_WARNING_FILTER",
    "SplineWarningFilter",
    "Georeferencing",
    "KeyedAsset",
    "asset_host",
    "asset_path",
    "is_spline_warning",
    "is_unsupported_option",
    "keyed_asset",
    "listed_raster_policy",
    "local_path",
    "open_file",
    "source_address",
    "source_address_key",
    "source_host",
    "warp_options",
]

#: How a file is placed; the values of ``earthx.catalog.registry.Georeferencing``, which this module may not import.
Georeferencing = Literal["geotransform", "gcp_tps"]

#: How a file the platform wrote itself is placed: as the file says, by its GCPs or by its geotransform (DS-04d A3).
AS_WRITTEN = "as_written"


def warp_options(georeferencing: Georeferencing) -> dict[str, str]:
    """The GDAL transformer options of ``georeferencing`` for a ``WarpedVRT`` over the source file itself."""
    if georeferencing not in get_args(Georeferencing):
        raise ValueError(f"georeferencing is one of {get_args(Georeferencing)}")
    return {"SRC_METHOD": "GCP_TPS"} if georeferencing == "gcp_tps" else {}


#: The one warning every read through the spline gives with rasterio 1.5: rasterio hands ``SRC_METHOD`` to GDAL's
#: transformer, which takes it, and to the warp options, which GDAL checks and warns about (M5-47 plan §9.3, H28 = 1).
#: rasterio writes GDAL's one message in two ways: its error handler while a file opens, its check of a call's result
#: while it reads.
SPLINE_WARNINGS = (
    "CPLE_NotSupported in warp options does not support option SRC_METHOD",
    "CPLE_NotSupported:warp options does not support option SRC_METHOD",
)

_UNSUPPORTED_OPTION = re.compile(r"\bdoes not support option\b")


def is_spline_warning(message: str) -> bool:
    """Whether ``message`` is exactly one of :data:`SPLINE_WARNINGS`; nothing like it, no other option, no other text."""
    return message in SPLINE_WARNINGS


class SplineWarningFilter(logging.Filter):
    """Keeps :data:`SPLINE_WARNINGS` out of the log of the `tiler` and of `api`, exactly those lines of rasterio and
    nothing else (M5-47 H21 = 1): every tile of a GCP file would write one."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not record.name.startswith("rasterio"):
            return True
        try:
            return not is_spline_warning(record.getMessage())
        except Exception:  # noqa: BLE001 - a line that cannot be formatted is not the spline's
            return True


SPLINE_WARNING_FILTER = SplineWarningFilter()


def is_unsupported_option(message: str) -> bool:
    """Whether ``message`` is GDAL refusing an option other than the spline's: an error of the read (H28 = 1)."""
    return not is_spline_warning(message) and _UNSUPPORTED_OPTION.search(message) is not None


class AssetPath(str):
    """A ``/vsicurl/`` path that remembers which asset of which item it is.

    A ``str`` subclass rather than a wrapper, because rio-tiler takes the path as
    a string and passes it on to GDAL; carrying the identity along costs nothing
    and saves `access` from parsing a URL to find out what it is rendering — the
    statistics cache is keyed on these three values (adr/0006 §5 "Zu Frage 3").
    """

    __slots__ = ("_address", "asset", "dataset_id", "georeferencing", "item_id")

    def __new__(
        cls,
        path: str,
        *,
        dataset_id: str,
        item_id: str,
        asset: str,
        georeferencing: Georeferencing | Literal["as_written"] = "geotransform",
        address: str | None = None,
    ) -> AssetPath:
        if georeferencing not in (*get_args(Georeferencing), AS_WRITTEN):
            raise ValueError(f"georeferencing is one of {(*get_args(Georeferencing), AS_WRITTEN)}")
        self = super().__new__(cls, path)
        self.dataset_id = dataset_id
        self.item_id = item_id
        self.asset = asset
        self.georeferencing = georeferencing
        self._address = address
        return self


class KeyedAsset(AssetPath):
    """An asset on a key host (adr/0034 §5.4; M5-47 plan §3.5): read only through ``gateway`` with a user's key.

    Its text is a name GDAL cannot open (``/vsikeyed/…``), never a ``/vsicurl/`` path: whatever opens it without a key
    fails instead of reaching the key host unsigned. :class:`CogReader` opens it with ``credential`` and ``account``
    through :func:`earthx.readers.keyed.keyed_dataset`. ``url`` is the address ``check_url`` cleared.
    """

    __slots__ = ("host", "provider", "region", "url", "via")

    def __new__(
        cls,
        url: str,
        *,
        dataset_id: str,
        item_id: str,
        asset: str,
        georeferencing: Georeferencing,
        provider: str,
        region: str,
        via: KeyedVia,
        host: str = "",
    ) -> KeyedAsset:
        self = super().__new__(
            cls,
            f"/vsikeyed/{provider}/{dataset_id}/{item_id}/{asset}",
            dataset_id=dataset_id,
            item_id=item_id,
            asset=asset,
            georeferencing=georeferencing,
        )
        self.url = url
        self.provider = provider
        self.region = region
        self.via = via
        #: The key host, for the turns of a run (M6-26): its reads take them like every other read of a source.
        self.host = host
        return self


def keyed_asset(
    href: str,
    policy: Policy,
    *,
    dataset_id: str,
    item_id: str,
    asset: str,
    georeferencing: Georeferencing,
    provider: str,
    region: str,
    via: KeyedVia,
    resolve: Resolver = resolve_host,
) -> KeyedAsset:
    """Clear an asset address on a key host of ``provider``, as :func:`asset_path` clears any other; raises
    :class:`~earthx.readers.errors.AssetRejected` where ``check_url`` refuses it or its host is no key host of
    ``provider``."""
    try:
        checked = check_url(href, policy, resolve=resolve)
    except GatewayError as error:
        raise AssetRejected(str(error)) from error
    if policy.key_hosts.get(checked.host) != provider:
        raise AssetRejected("the asset is not on a key host of its provider")
    return KeyedAsset(
        checked.url,
        dataset_id=dataset_id,
        item_id=item_id,
        asset=asset,
        georeferencing=georeferencing,
        provider=provider,
        region=region,
        via=via,
        host=checked.host,
    )


def _keyed_place(via: KeyedVia, account: str, provider: str, host: str) -> AbstractAsyncContextManager[None]:
    """A place of the user's key, then the host's turn where the process keeps turns (the child of a run, M5-48 §2.4)."""

    @asynccontextmanager
    async def place():  # type: ignore[no-untyped-def]
        async with via.limits.place(account, provider), read_turn_async(host or None):
            yield

    return place()


def asset_host(path: AssetPath) -> str | None:
    """The host GDAL asks when it reads ``path``, in the gateway's spelling; ``None`` for a file on disk."""
    if not isinstance(path, AssetPath):
        raise TypeError("the host of a path is read from an AssetPath, not from a plain string")
    prefix = "/vsicurl/"
    return host_of(path[len(prefix) :]) if path.startswith(prefix) else None


def source_address(path: AssetPath) -> str | None:
    """The address GDAL connects to for ``path`` where the policy that cleared it groups its host by address (Takt je
    Adresse F16), else ``None``. Only for the counter of reads (``readers.limits``): never into a log, an output or a
    message."""
    return getattr(path, "_address", None)


def source_address_key(path: AssetPath) -> str | None:
    """The key the turn of :func:`source_address` is kept under, for the child of a job that asks its supervisor for it
    over its pipe (M6-26 §2.5); ``None`` where the path names no address. Never into a log, an output or an error."""
    address = source_address(path)
    return None if address is None else address_key(address)


def source_host(path: AssetPath) -> str | None:
    """The host a read counts against, ``None`` where it is no source: a file on disk, or the object store's own
    endpoint behind a result (adr/0015 §14c), whose name need not be one the gateway would accept."""
    try:
        return asset_host(path)
    except UrlRejected:
        return None


def asset_path(
    href: str,
    policy: Policy,
    *,
    dataset_id: str,
    item_id: str,
    asset: str,
    georeferencing: Georeferencing = "geotransform",
    resolve: Resolver = resolve_host,
) -> AssetPath:
    """Clear an asset address and return the path GDAL reads, or raise the reason why not.

    Raises :class:`~earthx.readers.errors.AssetRejected` for whatever
    :func:`earthx.gateway.check_url` refuses — an address on a host the registry
    does not name is the intended end of the road, not an accident (adr/0006 §3.3).
    The refusal of ``check_url`` stays attached as ``__cause__``.

    ``resolve`` is handed on to ``check_url`` unchanged. The tiler passes its
    :class:`~earthx.gateway.CachingResolver` here, because every tile of one item
    otherwise resolves the same asset host again (M2-14); every check around the
    resolution stays exactly where it was.

    ``georeferencing`` is what the registry names for the asset's dataset; it travels with the path to
    :class:`CogReader`.
    """
    try:
        checked = check_url(href, policy, resolve=resolve)
    except GatewayError as error:
        raise AssetRejected(str(error)) from error
    return AssetPath(
        vsicurl_path(checked),
        dataset_id=dataset_id,
        item_id=item_id,
        asset=asset,
        georeferencing=georeferencing,
        address=checked.address if policy.groups_by_address(checked.host) else None,
    )


#: The cap per host of a listed raster read in place where ``hosts.yaml`` has no line (adr/0039 §8.6, A14 §3.2).
LISTED_RASTER_CONNECTIONS = 2


def listed_raster_policy(
    hosts: frozenset[str],
    *,
    connections: Mapping[str, int] | None = None,
    read_timeouts: Mapping[str, float] | None = None,
    address_separate: Iterable[str] = (),
) -> Policy:
    """The policy under which the tiler reads the raster file of a listed entry in place (A14b; A14 plan §3.2).

    Exactly ``hosts``, the hosts of the direct raster blocks that may be served now. Two holders per host unless
    ``hosts.yaml`` gives a line (``connections``); a host without a line, and not in ``address_separate``, shares the
    places of its address with the others on it (Takt je Adresse, QS-2). No spacing: tiles of a user keep none (M6-26
    F9, ``api.dependencies.policy_from_registry``). GDAL makes the requests; the policy clears the address
    (:func:`asset_path`), counts the places (``ReadSlots``) and gives GDAL its timeouts.
    """
    return Policy(
        allowed_hosts=hosts,
        group_by_address=True,
        address_separate=frozenset(connections or ()) | frozenset(address_separate),
        max_connections_per_host=LISTED_RASTER_CONNECTIONS,
        host_connections={h: n for h, n in (connections or {}).items() if h in hosts},
        host_read_timeouts={h: s for h, s in (read_timeouts or {}).items() if h in hosts},
        obey_robots=True,
        log_paths=False,
        kind="listed_raster",
    )


#: A plain file name in a work directory: no separator, no leading dot (the rule of ``processing.workfile``).
_LOCAL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

#: The drivers :func:`open_file` opens: each reads one file and names no other (no VRT, no subdataset).
FILE_DRIVERS = frozenset({"GTiff", "JP2OpenJPEG", "HFA", "AAIGrid"})


def local_path(directory: Path, name: str, *, dataset_id: str, item_id: str, asset: str) -> AssetPath:
    """The path of the file ``name`` the worker fetched through ``gateway`` into ``directory`` (A14), or ``ValueError``.

    No address: the file is on disk, and :func:`asset_host` gives ``None`` for it. ``name`` is a plain file name; the file
    lies directly in ``directory``, not behind ``..`` and not behind a symbolic link.
    """
    if not isinstance(directory, Path) or not isinstance(name, str) or not _LOCAL_NAME.match(name) or ".." in name:
        raise ValueError("a local file is a plain file name in a directory")
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("a local file lies in a directory")
    path = root / name
    if path.is_symlink() or path.resolve().parent != root:
        raise ValueError("a local file stays inside its directory")
    return AssetPath(str(path), dataset_id=dataset_id, item_id=item_id, asset=asset)


def open_file(path: AssetPath, *, driver: str) -> rasterio.DatasetReader:
    """``path`` opened by ``driver`` and by no other, for a reader that takes the dataset (``CogReader(path, dataset=…)``).

    The caller names the driver from what it knows of the file (its first bytes, or the extension the gateway allows);
    GDAL does not choose one by the content. ``path`` comes from :func:`asset_path` or :func:`local_path`.
    """
    if not isinstance(path, AssetPath):
        raise TypeError("a file is opened from an AssetPath built by earthx.readers.cog, not from a plain string (KLAERUNGEN B8)")
    if driver not in FILE_DRIVERS:
        raise ValueError(f"a file is opened by one of {sorted(FILE_DRIVERS)}")
    return rasterio.open(path, driver=driver)


@attr.s
class CogReader(Reader):
    """rio-tiler's rasterio reader, narrowed to paths that passed the gateway.

    Everything it can do — ``tile``, ``part``, ``feature``, ``preview``,
    ``statistics`` — is rio-tiler's partial read over HTTP range requests. The
    only thing added here is the refusal.

    One exception to "every path comes from ``asset_path``", agreed in adr/0015 §14c:
    ``api/result_tiles.py`` builds the path of a job result from a URL that
    ``earthx.objectstore`` signed. A file the worker fetched through ``gateway`` has its path from
    :func:`local_path`, in this module. A test lists the places that build an ``AssetPath``.

    The file is opened here rather than by rio-tiler, to check it against ``input.georeferencing``: a
    ``gcp_tps`` file must carry GCPs and is read through a thin-plate spline (module docstring), a
    ``geotransform`` file must not carry them. Either mismatch is :class:`GeoreferenceMismatch`, never a
    silent approximation.

    :attr:`raw` is the file in its own pixel grid, never warped: the same as ``dataset`` for a geotransform, the file
    under the spline for GCPs (DS-04d).
    """

    raw: rasterio.DatasetReader | None = None
    #: The user's key and account for a :class:`KeyedAsset`; ``None`` for every other path, which a key never reaches.
    credential: Credential | None = attr.ib(default=None, kw_only=True, repr=False, eq=False)
    account: str | None = attr.ib(default=None, kw_only=True, repr=False, eq=False)

    def __attrs_post_init__(self) -> None:
        if not isinstance(self.input, AssetPath):
            raise TypeError(
                "a COG is opened from an AssetPath built by earthx.readers.cog.asset_path, "
                "not from a plain string (KLAERUNGEN B8)"
            )
        try:
            self._open()
        except BaseException:
            # The slot and the file go back with the reader that never came to be.
            self._ctx_stack.close()
            raise

    def _open(self) -> None:
        keyed = isinstance(self.input, KeyedAsset)
        if keyed != (self.credential is not None) or (self.account is not None) != (self.credential is not None):
            self._ctx_stack.close()
            raise TypeError("a key with its account opens a KeyedAsset, and nothing else")
        if keyed and self.dataset:
            self._ctx_stack.close()
            raise TypeError("a KeyedAsset is opened here, with its key, not handed in open")
        if keyed:
            via = self.input.via
            self.dataset = self._ctx_stack.enter_context(
                keyed_dataset(
                    self.input.url,
                    self.credential,
                    region=self.input.region,
                    gateway=via.gateway,
                    loop=via.loop,
                    place=lambda: _keyed_place(via, self.account, self.input.provider, self.input.host),
                    heads=via.heads,
                    blocks=via.blocks,
                    scope=(self.account, self.input.provider),
                )
            )
        elif not self.dataset:
            # A slot of the host from open to close, where the process counts them (M5-36 §5.2).
            self._ctx_stack.enter_context(read_slot(source_host(self.input), source_address(self.input)))
            # In a run on the host's turn (M6-26): the header and the size are the first requests of a file.
            with read_turn(source_host(self.input)):
                self.dataset = self._ctx_stack.enter_context(rasterio.open(self.input))
        self.raw = self.dataset
        gcps, gcp_crs = self.dataset.gcps
        placing = self.input.georeferencing
        if placing == AS_WRITTEN:
            placing = "gcp_tps" if gcps and gcp_crs is not None else "geotransform"
        if placing == "gcp_tps":
            if not gcps or gcp_crs is None:
                self._ctx_stack.close()
                raise GeoreferenceMismatch("the registry places this asset by its GCPs, but it carries none")
            self.dataset = self._ctx_stack.enter_context(
                WarpedVRT(self.dataset, crs=gcp_crs, **_gcp_vrt_options(self.dataset))
            )
        elif gcps:
            self._ctx_stack.close()
            raise GeoreferenceMismatch("this asset carries GCPs, but the registry places it by its geotransform")
        super().__attrs_post_init__()

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """A keyed read hands the failure of its body to :func:`~earthx.readers.keyed.keyed_dataset`, which turns it
        into :class:`~earthx.readers.keyed.KeyedReadFailed` (a changed file drops its head); rio-tiler's own close
        would drop it."""
        if isinstance(self.input, KeyedAsset):
            self._ctx_stack.__exit__(exc_type, exc_value, traceback)
            return
        super().__exit__(exc_type, exc_value, traceback)

    def tile_by_slices(self, tile_x: int, tile_y: int, tile_z: int, **kwargs: Any) -> ImageData | None:
        """The tile of a result in radar geometry drawn slice by slice as its scenes are (``readers.radar_slices``);
        ``None`` for a file that names no slices. Each slice is warped exactly as its scene: the same size, the same
        GCPs, the same spline and options, so every pixel lands where its source pixel lands. Where two slices meet,
        the first valid pixel wins (they do not overlap)."""
        pieces = slices_of(self.raw.tags())
        if pieces is None:
            return None
        images = []
        with ExitStack() as stack:
            for piece in pieces:
                document = slice_document(str(self.input), self.raw, piece)
                if document is None:
                    continue
                virtual = stack.enter_context(rasterio.open(document))
                warped = stack.enter_context(
                    WarpedVRT(virtual, crs=virtual.gcps[1], **_gcp_vrt_options(virtual))
                )
                reader = stack.enter_context(Reader(input=str(self.input), dataset=warped, tms=self.tms))
                try:
                    images.append(reader.tile(tile_x, tile_y, tile_z, **kwargs))
                except TileOutsideBounds:
                    continue
        if not images:
            raise TileOutsideBounds(f"Tile {tile_z}/{tile_x}/{tile_y} is outside the result")
        first = images[0]
        data, mask = numpy.ma.getdata(first.array).copy(), numpy.ma.getmaskarray(first.array).copy()
        for image in images[1:]:
            fill = mask & ~numpy.ma.getmaskarray(image.array)
            data[fill] = numpy.ma.getdata(image.array)[fill]
            mask &= ~fill
        first.array = numpy.ma.MaskedArray(data, mask=mask)
        return first


def _gcp_vrt_options(dataset: rasterio.DatasetReader) -> dict[str, object]:
    """rio-tiler's own options for a GCP file (nodata, or an alpha band), with the thin-plate spline."""
    options: dict[str, object] = {"add_alpha": True, **warp_options("gcp_tps")}
    if dataset.nodata is not None:
        options.update(nodata=dataset.nodata, src_nodata=dataset.nodata, add_alpha=False)
    if has_alpha_band(dataset):
        options["add_alpha"] = False
    return options
