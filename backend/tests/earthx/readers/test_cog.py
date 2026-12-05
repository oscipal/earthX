"""The address a COG is read from passed the gateway — or there is no address.

Part (b) of KLAERUNGEN B8, which M1-03 could only prepare because there was no
reader yet: every URL handed to rasterio has passed ``check_url`` first. The two
tests that carry it are :func:`test_an_address_outside_the_allowlist_is_refused`
and :func:`test_a_plain_string_is_not_a_dataset` — one for the way in, one for
the way around it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.errors import RasterioIOError
from rasterio.transform import from_origin

from earthx.gateway import Policy, UrlRejected, check_url
from earthx.readers.cog import AssetPath, CogReader, asset_host, asset_path, local_path, open_file

HOST = "assets.example.invalid"
HREF = f"https://{HOST}/collection/item/TCI.tif"


@pytest.fixture
def policy() -> Policy:
    return Policy(allowed_hosts=frozenset({HOST}))


@pytest.fixture
def without_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve from memory. The refusals below happen before any lookup; the two
    tests that get as far as an address would otherwise need one."""
    monkeypatch.setattr(
        "earthx.readers.cog.check_url",
        # `**_` swallows the resolver `asset_path` hands on (M2-14): these tests
        # answer from memory whatever the caller would have resolved with.
        lambda url, policy, **_: check_url(url, policy, resolve=lambda host, port: ("93.184.216.34",)),
    )


def path(href: str, policy: Policy) -> AssetPath:
    return asset_path(href, policy, dataset_id="test-dataset", item_id="test-item", asset="visual")


def test_a_cleared_address_becomes_a_vsicurl_path(policy: Policy, without_dns: None) -> None:
    assert path(HREF, policy) == f"/vsicurl/{HREF}"


def test_the_path_remembers_what_it_is(policy: Policy, without_dns: None) -> None:
    """`access` keys the statistics cache on these three, instead of parsing the URL."""
    built = path(HREF, policy)
    assert (built.dataset_id, built.item_id, built.asset) == ("test-dataset", "test-item", "visual")


@pytest.mark.parametrize(
    "href",
    [
        # The host of the older Sentinel-2 collection: reachable, and still not ours
        # (adr/0006 §3.7). This is the failure the registry's asset_hosts prevents.
        "https://sentinel-cogs.s3.us-west-2.amazonaws.com/x/TCI.tif",
        "https://attacker.example.invalid/x.tif",
        # Same name as the allowed host, one label short of it.
        "https://evil-assets.example.invalid/x.tif",
    ],
)
def test_an_address_outside_the_allowlist_is_refused(href: str, policy: Policy) -> None:
    with pytest.raises(UrlRejected):
        path(href, policy)


@pytest.mark.parametrize(
    "href",
    [
        f"http://{HOST}/x.tif",  # adr/0006 §5 "Zu Frage 6": https only
        f"s3://{HOST}/x.tif",
        f"https://user:secret@{HOST}/x.tif",
        f"https://{HOST}:8443/x.tif",
        # Neither the cloud metadata address nor its decimal spelling is a name.
        "https://169.254.169.254/latest/meta-data/",
        "https://2852039166/x.tif",
    ],
)
def test_an_address_that_is_not_a_plain_https_name_is_refused(href: str, policy: Policy) -> None:
    with pytest.raises(UrlRejected):
        path(href, policy)


def test_a_plain_string_is_not_a_dataset() -> None:
    """The way around the check: hand the reader an address that never saw one.

    It has to fail at the reader too, not only at the dependency that normally builds
    the path — otherwise the guarantee would rest on nobody ever wiring it differently.
    """
    with pytest.raises(TypeError, match="AssetPath"):
        CogReader("/vsicurl/https://attacker.example.invalid/x.tif")


def test_a_looks_like_a_path_string_is_not_one_either() -> None:
    with pytest.raises(TypeError, match="AssetPath"):
        CogReader("https://attacker.example.invalid/x.tif")


def test_the_caller_s_resolver_is_the_one_that_is_asked(policy: Policy) -> None:
    """``asset_path`` hands ``resolve`` on to ``check_url`` rather than resolving
    itself — that argument is how the tiler gets its cached resolver in (M2-14)."""
    asked: list[str] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        asked.append(host)
        return ("93.184.216.34",)

    path = asset_path(HREF, policy, dataset_id="d", item_id="i", asset="visual", resolve=resolve)
    assert path == f"/vsicurl/{HREF}"
    assert asked == [HOST]


def test_only_two_places_build_an_asset_path() -> None:
    """The path a reader opens comes from `asset_path` after `check_url` — and, agreed in adr/0015 §14c,
    from `api/result_tiles.py` for a job result, whose signed URL `earthx.objectstore` made."""
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[3] / "earthx"
    builders = set()
    for path in package.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) == "AssetPath":
                builders.add(str(path.relative_to(package)))
    assert builders == {"readers/cog.py", "api/result_tiles.py"}


def _tiff(path: Path) -> Path:
    with rasterio.open(path, "w", driver="GTiff", width=4, height=4, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_origin(8.0, 49.0, 0.1, 0.1)) as out:
        out.write(np.ones((1, 4, 4), dtype="uint8"))
    return path


def test_a_fetched_file_has_a_path_on_disk_and_no_host(tmp_path: Path) -> None:
    path = local_path(tmp_path, "source.bin", dataset_id="raster", item_id="source", asset="data")
    assert isinstance(path, AssetPath) and path == str(tmp_path.resolve() / "source.bin")
    assert (path.dataset_id, path.item_id, path.asset, path.georeferencing) == ("raster", "source", "data", "geotransform")
    assert asset_host(path) is None


@pytest.mark.parametrize("name", ["../x.tif", "a/b.tif", ".hidden", "", "/etc/passwd", "/vsicurl/https://a.example.org/x.tif",
                                  "x" * 200])
def test_a_local_name_that_is_no_plain_file_name_is_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        local_path(tmp_path, name, dataset_id="raster", item_id="file", asset="data")


def test_a_local_file_behind_a_link_or_outside_a_directory_is_refused(tmp_path: Path) -> None:
    outside = _tiff(tmp_path / "outside.tif")
    work = tmp_path / "work"
    work.mkdir()
    (work / "source.bin").symlink_to(outside)
    with pytest.raises(ValueError, match="inside"):
        local_path(work, "source.bin", dataset_id="raster", item_id="file", asset="data")
    with pytest.raises(ValueError, match="directory"):
        local_path(outside, "x.tif", dataset_id="raster", item_id="file", asset="data")
    with pytest.raises(FileNotFoundError):
        local_path(tmp_path / "missing", "x.tif", dataset_id="raster", item_id="file", asset="data")
    with pytest.raises(ValueError):
        local_path(str(work), "x.tif", dataset_id="raster", item_id="file", asset="data")  # type: ignore[arg-type]


def test_a_file_is_opened_by_the_driver_named_and_no_other(tmp_path: Path) -> None:
    _tiff(tmp_path / "data.tif")
    tiff = local_path(tmp_path, "data.tif", dataset_id="raster", item_id="copy", asset="data")
    with open_file(tiff, driver="GTiff") as dataset:
        assert dataset.driver == "GTiff" and dataset.count == 1
    # A VRT behind a .tif names another file; by the driver of a TIFF it is nothing.
    (tmp_path / "page.tif").write_text(
        '<VRTDataset rasterXSize="4" rasterYSize="4"><VRTRasterBand dataType="Byte" band="1"><SimpleSource>'
        f"<SourceFilename>{tmp_path / 'data.tif'}</SourceFilename><SourceBand>1</SourceBand></SimpleSource>"
        "</VRTRasterBand></VRTDataset>")
    vrt = local_path(tmp_path, "page.tif", dataset_id="raster", item_id="file", asset="data")
    with pytest.raises(RasterioIOError):
        open_file(vrt, driver="GTiff")


@pytest.mark.parametrize("driver", ["VRT", "GDAL", "", "netCDF"])
def test_a_driver_that_may_name_other_files_is_refused(tmp_path: Path, driver: str) -> None:
    _tiff(tmp_path / "data.tif")
    with pytest.raises(ValueError, match="one of"):
        open_file(local_path(tmp_path, "data.tif", dataset_id="raster", item_id="copy", asset="data"), driver=driver)


def test_a_plain_string_is_not_opened_by_open_file(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="AssetPath"):
        open_file(str(_tiff(tmp_path / "data.tif")), driver="GTiff")  # type: ignore[arg-type]
