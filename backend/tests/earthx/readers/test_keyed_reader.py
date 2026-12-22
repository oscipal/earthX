"""A scene on a key host as tiles read it: ``CogReader`` over the opener, through the GCPs' spline, with the head cache
and the places of the user's key (M5-47 plan §3.5–§3.7; adr/0034 C1a, T7).

The scene is ``mini_gcp``: placed by GCPs only, bent so that only the spline finds its pixels, like a Sentinel-1 GRD COG
of CDSE (Otto's measurement of 19.12.2026). The source is the S3 fixture; the keys are canaries.
"""

from __future__ import annotations

import logging
import warnings
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import morecantile
import numpy
import pytest
import rasterio
import rasterio.shutil
from rasterio.errors import NotGeoreferencedWarning, RasterioIOError

from earthx.access.tiles import open_asset
from earthx.readers.cog import AssetPath, CogReader, KeyedAsset, is_spline_warning, is_unsupported_option, keyed_asset
from earthx.readers.credential import Credential
from earthx.readers.errors import AssetRejected
from earthx.readers.head_cache import HEAD_MAX_BYTES, Head, HeadCache, header_layout
from earthx.readers.key_limits import KeyLimits
from earthx.readers.keyed import CHUNK_BYTES, HEAD_FILL_REQUESTS, KeyedReadFailed, KeyedVia
from earthx.readers.zarr_reader import ZarrAsset
from tests.canaries import found_in
from tests.earthx.readers import mini_gcp
from tests.earthx.readers.keyed_support import KEY_HOST, PLAIN_HOST, PROVIDER, REGION, gateway_on_loop, keyed_policy
from tests.s3_fixture import S3Fixture

KEY_A = "AKIAFANGWERTREADERA1"
SECRET_A = "fangwert/reader-a+secret0000000000000000"
KEY_B = "AKIAFANGWERTREADERB1"
SECRET_B = "fangwert/reader-b+secret0000000000000000"
CANARIES = (KEY_A, SECRET_A, KEY_B, SECRET_B)
SCENE = "/eodata/synth/measurement/scene-vv-cog.tiff"
URL = f"https://{KEY_HOST}{SCENE}"
TMS = morecantile.tms.get("WebMercatorQuad")


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``mini_gcp`` as a COG: header first, ZSTD, its overviews, its GCPs and no geotransform, like a GRD COG of CDSE."""
    directory = tmp_path_factory.mktemp("keyed-gcp")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        rasterio.shutil.copy(
            plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD", OVERVIEWS="FORCE_USE_EXISTING"
        )
    return directory / "scene.tif"


def scene_with_note(directory: Path, note_bytes: int) -> bytes:
    """``mini_gcp`` as a COG whose header carries a note of ``note_bytes``: like the header of a GRD COG of CDSE, which
    is longer than GDAL's first request (Otto's run 2, 21.12.2026)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        with rasterio.open(plain, "r+") as dataset:
            dataset.update_tags(NOTE="n" * note_bytes)
        rasterio.shutil.copy(plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD")
    return (directory / "scene.tif").read_bytes()


@pytest.fixture(scope="module")
def long_scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return scene_with_note(tmp_path_factory.mktemp("keyed-long"), 40_000)


class Refusing(httpx.AsyncBaseTransport):
    """The S3 fixture, but ``refuse`` requests are answered ``503``."""

    def __init__(self, s3: S3Fixture, refuse: Callable[[httpx.Request], bool]) -> None:
        self._s3, self._refuse = s3.transport(), refuse

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._refuse(request):
            return httpx.Response(503, content=b"<Error><Code>SlowDown</Code></Error>")
        return await self._s3.handle_async_request(request)


@pytest.fixture
def s3(scene: Path) -> S3Fixture:
    fixture = S3Fixture(secrets={KEY_A: SECRET_A, KEY_B: SECRET_B}, message=f"refused {' '.join(CANARIES)}")
    fixture.put(KEY_HOST, SCENE, scene.read_bytes(), KEY_A, KEY_B)
    return fixture


@contextmanager
def via(s3: S3Fixture, *, share: int = 2, heads: HeadCache | None = None) -> Iterator[KeyedVia]:
    with gateway_on_loop(s3.transport()) as (gateway, loop):
        yield KeyedVia(gateway, loop, HeadCache() if heads is None else heads, KeyLimits({PROVIDER: share}))


def asset(through: KeyedVia, url: str = URL) -> KeyedAsset:
    return KeyedAsset(
        url, dataset_id="d", item_id="i", asset="vv", georeferencing="gcp_tps", provider=PROVIDER, region=REGION,
        via=through,
    )


def credential(key: str = KEY_A, secret: str = SECRET_A) -> Credential:
    return Credential(PROVIDER, "s3", {"access_key_id": key, "secret_access_key": secret})


def tile_at(reader: CogReader, gcp: rasterio.control.GroundControlPoint) -> numpy.ndarray:
    tile = TMS.tile(gcp.x, gcp.y, 15)
    return reader.tile(tile.x, tile.y, tile.z, resampling_method="nearest", reproject_method="nearest").data


class TestATileWithAKey:
    def test_it_is_the_tile_of_the_same_file_read_from_disk_through_the_spline(self, s3: S3Fixture, scene: Path) -> None:
        local = AssetPath(str(scene), dataset_id="d", item_id="i", asset="vv", georeferencing="gcp_tps")
        middle = mini_gcp.gcps()[len(mini_gcp.gcps()) // 2]
        with via(s3) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as keyed:
                assert keyed.crs == mini_gcp.GCP_CRS and keyed.dataset.gcps[0] == []
                got = tile_at(keyed, middle)
            with CogReader(local) as plain:
                expected = tile_at(plain, middle)
        assert numpy.array_equal(got, expected)
        assert s3.seen and all(seen.key_id == KEY_A and seen.status == 206 for seen in s3.seen)

    def test_access_opens_it_with_the_key_it_is_given(self, s3: S3Fixture) -> None:
        with via(s3) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with open_asset(asset(through), credential=credential(), account="account-a", tms=TMS) as reader:
                assert reader.info().dtype == "uint16"

    def test_no_key_reaches_a_log_line(self, s3: S3Fixture, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)
        with via(s3) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
        assert found_in(caplog.text, CANARIES) == []

    def test_gdal_refuses_no_option_but_the_splines_own(self, s3: S3Fixture, caplog: pytest.LogCaptureFixture) -> None:
        """H28 = 1: the keyed way opens through the same spline; GDAL's warning about it is the only one of its kind."""
        caplog.set_level(logging.WARNING, logger="rasterio")
        with via(s3) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
        messages = [record.getMessage() for record in caplog.records if record.name.startswith("rasterio")]
        assert any(is_spline_warning(message) for message in messages)
        assert not any(is_unsupported_option(message) for message in messages)


class TestTheHeadCache:
    def test_the_second_user_gets_the_head_from_the_cache_and_signs_every_range_with_its_own_key(
        self, s3: S3Fixture
    ) -> None:
        heads = HeadCache()
        with via(s3, heads=heads) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
            first = len(s3.seen)
            with CogReader(asset(through), credential=credential(KEY_B, SECRET_B), account="account-b") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
        second = s3.seen[first:]
        assert list(heads._entries) == [URL]
        cached = heads.get(URL)
        assert cached is not None and 0 < len(cached.data) <= CHUNK_BYTES
        # No request of the second user for the head, and each of its ranges is its own and asks for the same file.
        assert second and all(seen.key_id == KEY_B for seen in second)
        assert all(seen.headers.get("range") != f"bytes=0-{CHUNK_BYTES - 1}" for seen in second)
        assert all(seen.headers.get("if-match") == cached.etag for seen in second)

    def test_a_file_changed_under_the_head_drops_it_and_the_next_read_reads_the_new_file(
        self, s3: S3Fixture, scene: Path
    ) -> None:
        heads = HeadCache()
        with via(s3, heads=heads) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                reader.dataset.read(1)
            old = heads.get(URL)
            changed = bytearray(scene.read_bytes())
            changed[-1] ^= 0xFF
            s3.put(KEY_HOST, SCENE, bytes(changed), KEY_A)
            with pytest.raises(KeyedReadFailed) as caught:
                with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                    reader.dataset.read(1)
            assert caught.value.kind == "changed"
            assert heads.get(URL) is None
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                reader.dataset.read(1)
        assert old is not None and heads.get(URL) is not None and heads.get(URL).etag != old.etag
        assert [seen.status for seen in s3.seen].count(412) == 1

    def test_a_head_too_short_for_the_header_is_left_while_opening_and_the_open_starts_afresh(
        self, s3: S3Fixture, scene: Path
    ) -> None:
        heads = HeadCache()
        data = scene.read_bytes()
        heads.put(URL, Head(len(data), '"an-older-file"', data[:64]))
        with via(s3, heads=heads) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                assert reader.dataset.read(1).any()
        statuses = [seen.status for seen in s3.seen]
        assert statuses[0] == 412 and statuses.count(412) == 1
        assert heads.get(URL) is not None and heads.get(URL).etag != '"an-older-file"'

    def test_a_header_longer_than_the_first_request_is_filled_and_kept_whole(self, long_scene: bytes) -> None:
        """GDAL reads a header longer than :data:`CHUNK_BYTES` where its IFDs point, with gaps; the open fetches the
        bytes between, of the file of the first ``ETag``, and keeps the header up to the first block."""
        s3 = S3Fixture(secrets={KEY_A: SECRET_A})
        s3.put(KEY_HOST, SCENE, long_scene, KEY_A)
        end = header_layout(long_scene).end
        assert end is not None and CHUNK_BYTES < end < HEAD_MAX_BYTES
        heads = HeadCache()
        with via(s3, heads=heads) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
            fills = [seen for seen in s3.seen if "if-match" in seen.headers]
            first = len(s3.seen)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                again = tile_at(reader, mini_gcp.gcps()[0])
        cached = heads.get(URL)
        assert cached is not None and cached.data == long_scene[:end] and cached.size == len(long_scene)
        assert 1 <= len(fills) <= HEAD_FILL_REQUESTS and all(seen.status == 206 for seen in fills)
        assert all(seen.headers["if-match"] == cached.etag for seen in fills)
        assert all(seen.headers.get("range") != f"bytes=0-{CHUNK_BYTES - 1}" for seen in s3.seen[first:])
        assert again.any()

    def test_a_failed_fill_keeps_no_head_and_the_tile_is_read(self, long_scene: bytes) -> None:
        s3 = S3Fixture(secrets={KEY_A: SECRET_A})
        s3.put(KEY_HOST, SCENE, long_scene, KEY_A)
        heads = HeadCache()
        refusing = Refusing(s3, lambda request: "if-match" in request.headers)
        with gateway_on_loop(refusing) as (gateway, loop), warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            through = KeyedVia(gateway, loop, heads, KeyLimits({PROVIDER: 2}))
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                assert tile_at(reader, mini_gcp.gcps()[0]).any()
        assert len(heads) == 0

    def test_a_header_over_the_cap_is_not_fetched_to_the_end_and_not_kept(self, tmp_path: Path) -> None:
        data = scene_with_note(tmp_path, HEAD_MAX_BYTES + 1024)
        s3 = S3Fixture(secrets={KEY_A: SECRET_A})
        s3.put(KEY_HOST, SCENE, data, KEY_A)
        heads = HeadCache()
        with via(s3, heads=heads) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                assert tile_at(reader, mini_gcp.gcps()[0]).any()
        fills = [seen for seen in s3.seen if "if-match" in seen.headers]
        assert len(heads) == 0 and len(fills) <= HEAD_FILL_REQUESTS
        assert sum(seen.sent_bytes for seen in fills) <= HEAD_MAX_BYTES

    def test_a_refused_key_leaves_the_cache_as_it_was(self, s3: S3Fixture) -> None:
        heads = HeadCache()
        with via(s3, heads=heads) as through:
            with pytest.raises(KeyedReadFailed) as caught:
                with CogReader(asset(through), credential=credential(KEY_A, "wrong" + SECRET_A[5:]), account="a"):
                    pass
        assert caught.value.kind == "credential_rejected" and len(heads) == 0


class TestThePlacesOfTheKey:
    def test_every_request_holds_a_place_of_its_account_and_gives_it_back(self, s3: S3Fixture) -> None:
        with via(s3, share=1) as through, warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            asked: list[tuple[str, str]] = []
            original = through.limits.place

            def counted(account: str, provider: str):  # type: ignore[no-untyped-def]
                asked.append((account, provider))
                return original(account, provider)

            object.__setattr__(through.limits, "place", counted)
            with CogReader(asset(through), credential=credential(), account="account-a") as reader:
                tile_at(reader, mini_gcp.gcps()[0])
            assert len(asked) == len(s3.seen) and set(asked) == {("account-a", PROVIDER)}
            assert through.limits.in_use("account-a", PROVIDER) == 0


class TestMisuse:
    def test_a_keyed_asset_without_a_key_is_never_opened(self, s3: S3Fixture) -> None:
        with via(s3) as through:
            with pytest.raises(TypeError):
                CogReader(asset(through))
            with pytest.raises(TypeError):
                CogReader(asset(through), credential=credential())
        assert s3.seen == []

    def test_a_key_never_goes_with_any_other_path(self, scene: Path) -> None:
        local = AssetPath(str(scene), dataset_id="d", item_id="i", asset="vv", georeferencing="gcp_tps")
        with pytest.raises(TypeError):
            CogReader(local, credential=credential(), account="account-a")
        with pytest.raises(TypeError):
            CogReader(local, account="account-a")

    def test_a_keyed_asset_cannot_be_handed_in_open(self, s3: S3Fixture, scene: Path) -> None:
        with via(s3) as through, rasterio.open(scene) as dataset:
            with pytest.raises(TypeError):
                CogReader(asset(through), dataset=dataset, credential=credential(), account="account-a")

    def test_a_zarr_asset_is_not_read_with_a_key(self) -> None:
        zarr = object.__new__(ZarrAsset)
        with pytest.raises(TypeError):
            open_asset(zarr, credential=credential(), account="account-a")

    def test_its_text_is_nothing_gdal_can_open(self, s3: S3Fixture) -> None:
        with via(s3) as through:
            keyed = asset(through)
            assert KEY_HOST not in keyed and keyed.startswith("/vsikeyed/")
            with pytest.raises(RasterioIOError):
                rasterio.open(keyed)
        assert s3.seen == []

    def test_only_a_key_host_of_its_provider_makes_a_keyed_asset(self, s3: S3Fixture) -> None:
        policy = keyed_policy()
        with via(s3) as through:
            made = keyed_asset(
                URL, policy, dataset_id="d", item_id="i", asset="vv", georeferencing="gcp_tps", provider=PROVIDER,
                region=REGION, via=through, resolve=lambda host, port: ("93.184.216.34",),
            )
            assert made.url == URL
            for href, provider in [(f"https://{PLAIN_HOST}{SCENE}", PROVIDER), (URL, "other"), ("https://elsewhere.invalid/x", PROVIDER)]:
                with pytest.raises(AssetRejected):
                    keyed_asset(
                        href, policy, dataset_id="d", item_id="i", asset="vv", georeferencing="gcp_tps",
                        provider=provider, region=REGION, via=through, resolve=lambda host, port: ("93.184.216.34",),
                    )
