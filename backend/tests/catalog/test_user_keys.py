"""The registry of user keys (adr/0034 §8, M5-44): ``providers.yaml``, ``credential`` in ``hosts.yaml`` and ``W3``.

Everything here is synthetic: the provider ``example`` on hosts under ``example.invalid`` and ``example.org``. The real
``providers.yaml`` has no provider until the first dataset with a key (M5-47).
"""

from __future__ import annotations

import copy
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yaml

from earthx.api.dependencies import policy_from_registry
from earthx.catalog.collection import to_stac_collection
from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.hosts import HostLimit, load_host_limits
from earthx.catalog.providers import CredentialKind, KeyProvider, load_providers
from earthx.catalog.registry import (
    AccessInfo,
    AccountKind,
    AccountPath,
    ConfigError,
    DatasetConfig,
    DatasetRegistry,
    LegalStatus,
    LicenseTier,
)
from tests.catalog.test_registry_loading import NOTE, _write

ASSETS = "assets.example.invalid"
CATALOGUE = "example.invalid"

PROVIDER = {
    "title": "Example Space Agency",
    "credential": "s3",
    "fields": ["access_key_id", "secret_access_key", "expires_on"],
    "check": "s3_range",
    "s3_region": "default",
    "check_object": "probe-bucket/check/one-byte.bin",
    "key_hosts": [ASSETS],
    "connections_per_key": 4,
    "job_connections_per_key": 2,
    "create_key_url": "https://www.example.org/keys",
    "terms_url": "https://www.example.org/terms",
    "results_shareable": True,
    "path_checked_at": "2026-12-08",
}


def _providers_file(tmp_path: Path, providers: object) -> Path:
    path = tmp_path / "providers.yaml"
    path.write_text(yaml.safe_dump({"providers": providers}, sort_keys=False), encoding="utf-8")
    return path


def _provider(**changes: object) -> KeyProvider:
    provider = KeyProvider(
        provider_id="example",
        title="Example Space Agency",
        credential=CredentialKind.S3,
        fields=("access_key_id", "secret_access_key", "expires_on"),
        check="s3_range",
        s3_region="default",
        check_object="probe-bucket/check/one-byte.bin",
        check_host=ASSETS,
        key_hosts=frozenset({ASSETS}),
        connections_per_key=4,
        job_connections_per_key=2,
        create_key_url="https://www.example.org/keys",
        terms_url="https://www.example.org/terms",
        results_shareable=True,
        path_checked_at=date(2026, 12, 8),
    )
    return replace(provider, **changes)


def _keyed(entry: DatasetConfig, *, tier: LicenseTier = LicenseTier.PROCESSING, **access: object) -> DatasetConfig:
    """``entry`` unlocked by a key of ``example`` (W3); a catalogue entry names no viewer (KLAERUNGEN B11)."""
    values = {
        "token_free_checked_at": None,
        "method": "S3 with the user's key",
        "cors": None,
        "account": AccountKind.FREE_ACCOUNT,
        "account_provider": "example",
        "account_paths": (AccountPath.W3,),
    } | access
    viewer = None if tier is LicenseTier.CATALOG else entry.viewer
    return replace(entry, access=AccessInfo(**values), license=replace(entry.license, tier=tier), viewer=viewer)


def _hosts(credential: str | None = "example") -> dict[str, HostLimit]:
    return {
        CATALOGUE: HostLimit(6, None, "synthetic"),
        ASSETS: HostLimit(4, None, "synthetic", credential=credential),
    }


class TestTheProvidersFile:
    def test_the_released_file_names_cdse_with_otto_s_values(self) -> None:
        # The first provider came with its first dataset (M5-47; Otto's measurements of 19.12. and 20.12.2026).
        loaded = load_providers(CATALOG_DIR / "providers.yaml")
        assert set(loaded) == set(read_registry().providers) == {"cdse"}
        cdse = loaded["cdse"]
        assert cdse.key_hosts == {"eodata.dataspace.copernicus.eu"} and cdse.check_host == "eodata.dataspace.copernicus.eu"
        assert (cdse.s3_region, cdse.connections_per_key, cdse.check) == ("default", 4, "s3_range")
        assert cdse.check_object.startswith("eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/2014/")
        assert cdse.check_object.endswith("_COG.SAFE/manifest.safe")
        # M5-48 J6 and J7 (Otto 23.12.2026): 2 of the 4 for the runs; private until the legal check, go-live V12.
        assert cdse.job_connections_per_key == 2
        assert cdse.results_shareable is False
        assert cdse.path_checked_at is not None

    def test_a_provider_as_adr_0034_writes_it(self, tmp_path: Path) -> None:
        loaded = load_providers(_providers_file(tmp_path, {"example": PROVIDER}))
        assert loaded == {"example": _provider()}

    def test_a_provider_not_yet_checked_against_the_fixture_server(self, tmp_path: Path) -> None:
        loaded = load_providers(_providers_file(tmp_path, {"example": PROVIDER | {"path_checked_at": None}}))
        assert loaded["example"].path_checked_at is None

    def test_the_check_reads_from_the_first_key_host(self, tmp_path: Path) -> None:
        hosts = ["b.example.invalid", ASSETS]
        loaded = load_providers(_providers_file(tmp_path, {"example": PROVIDER | {"key_hosts": hosts}}))["example"]
        assert loaded.check_host == "b.example.invalid"
        assert loaded.check_url == "https://b.example.invalid/probe-bucket/check/one-byte.bin"

    def test_the_expiry_field_is_optional(self, tmp_path: Path) -> None:
        fields = ["secret_access_key", "access_key_id"]
        loaded = load_providers(_providers_file(tmp_path, {"example": PROVIDER | {"fields": fields}}))
        assert loaded["example"].fields == tuple(fields)

    @pytest.mark.parametrize(
        ("document", "message"),
        [
            ([], "one key 'providers'"),
            ({"providers": []}, "one key 'providers'"),
            ({"providers": {}, "hosts": {}}, "one key 'providers'"),
        ],
    )
    def test_a_file_of_another_shape(self, tmp_path: Path, document: object, message: str) -> None:
        path = tmp_path / "providers.yaml"
        path.write_text(yaml.safe_dump(document), encoding="utf-8")
        with pytest.raises(EntryFileError, match=message):
            load_providers(path)

    def test_a_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="providers.yaml: file not found"):
            load_providers(tmp_path / "providers.yaml")

    @pytest.mark.parametrize("provider_id", ["Example", "ex ample", "1example", "ex-ample", "", "e" * 33])
    def test_a_provider_id_of_another_form(self, tmp_path: Path, provider_id: str) -> None:
        with pytest.raises(EntryFileError, match="no provider id"):
            load_providers(_providers_file(tmp_path, {provider_id: PROVIDER}))

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"secret": "x"}, "needs exactly the fields"),
            ({"title": " "}, "title is text"),
            ({"title": 7}, "title is text"),
            ({"credential": "oauth"}, "credential is one of"),
            ({"credential": None}, "credential is one of"),
            ({"fields": ["access_key_id"]}, "fields of a s3 key"),
            ({"fields": ["access_key_id", "secret_access_key", "password"]}, "fields of a s3 key"),
            ({"fields": ["access_key_id", "secret_access_key", "access_key_id"]}, "fields of a s3 key"),
            ({"fields": "access_key_id"}, "fields of a s3 key"),
            ({"check": "token_introspection"}, "check of a s3 key"),
            ({"check": "s3_head"}, "check of a s3 key"),
            ({"s3_region": ""}, "s3_region is a region code"),
            ({"s3_region": "EU-1"}, "s3_region is a region code"),
            ({"s3_region": "eu central"}, "s3_region is a region code"),
            ({"s3_region": None}, "s3_region is a region code"),
            ({"check_object": ""}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/"}, "check_object is <bucket>/<key>"),
            ({"check_object": "/probe-bucket/key"}, "check_object is <bucket>/<key>"),
            ({"check_object": "Probe_Bucket/key"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/key?versionId=1"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/key#a"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/a/../key"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/a//key"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/a key"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/a%2Fkey"}, "check_object is <bucket>/<key>"),
            ({"check_object": "probe-bucket/" + "k" * 513}, "check_object is <bucket>/<key>"),
            ({"check_object": ["probe-bucket/key"]}, "check_object is <bucket>/<key>"),
            ({"key_hosts": []}, "key_hosts is a list"),
            ({"key_hosts": ASSETS}, "key_hosts is a list"),
            ({"key_hosts": [ASSETS, ASSETS]}, "names a host twice"),
            ({"key_hosts": ["Assets.Example.Invalid"]}, "write the key host as assets.example.invalid"),
            ({"key_hosts": ["192.0.2.1"]}, "is not a host name"),
            ({"key_hosts": ["assets.example.invalid:443"]}, "is not a host name"),
            ({"connections_per_key": 0}, "connections_per_key is a whole number"),
            ({"connections_per_key": 100_000}, "connections_per_key is a whole number"),
            ({"connections_per_key": True}, "connections_per_key is a whole number"),
            ({"connections_per_key": 2.5}, "connections_per_key is a whole number"),
            ({"job_connections_per_key": 0}, "job_connections_per_key is a whole number"),
            ({"job_connections_per_key": 4}, "less than connections_per_key"),
            ({"job_connections_per_key": 5}, "less than connections_per_key"),
            ({"job_connections_per_key": True}, "job_connections_per_key is a whole number"),
            ({"job_connections_per_key": "2"}, "job_connections_per_key is a whole number"),
            ({"create_key_url": "http://www.example.org/keys"}, "create_key_url is an https address"),
            ({"create_key_url": "https://www.example.org/keys?user=me"}, "create_key_url is an https address"),
            ({"create_key_url": "https://me@www.example.org/keys"}, "create_key_url is an https address"),
            ({"create_key_url": "https://www.example.org:8443/keys"}, "create_key_url is an https address"),
            ({"terms_url": "https://www.example.org/terms#key"}, "terms_url is an https address"),
            ({"terms_url": "https://[::1"}, "terms_url is an https address"),
            ({"terms_url": "https:///terms"}, "terms_url is an https address"),
            ({"terms_url": "https://www..example.org/terms"}, "terms_url is an https address"),
            ({"terms_url": None}, "terms_url is an https address"),
            ({"results_shareable": "yes"}, "results_shareable is true or false"),
            ({"results_shareable": None}, "results_shareable is true or false"),
            ({"path_checked_at": "08.12.2026"}, "path_checked_at is a day"),
            ({"path_checked_at": "2026-02-30"}, "path_checked_at is a day"),
            ({"path_checked_at": "2026-12-08T10:00"}, "path_checked_at is a day"),
        ],
    )
    def test_a_field_written_wrong(self, tmp_path: Path, changes: dict[str, object], message: str) -> None:
        with pytest.raises(EntryFileError, match=message):
            load_providers(_providers_file(tmp_path, {"example": PROVIDER | changes}))

    @pytest.mark.parametrize("field", ["results_shareable", "path_checked_at", "terms_url", "job_connections_per_key"])
    def test_a_field_left_out(self, tmp_path: Path, field: str) -> None:
        # results_shareable has no default (adr/0034 §8.2): Otto sets it per provider.
        entry = {key: value for key, value in PROVIDER.items() if key != field}
        with pytest.raises(EntryFileError, match="needs exactly the fields"):
            load_providers(_providers_file(tmp_path, {"example": entry}))

    def test_one_host_for_two_providers(self, tmp_path: Path) -> None:
        with pytest.raises(EntryFileError, match="is a key host of example and other"):
            load_providers(_providers_file(tmp_path, {"example": PROVIDER, "other": copy.deepcopy(PROVIDER)}))


class TestTheCredentialOfAHost:
    def _load(self, tmp_path: Path, credential: object) -> HostLimit:
        path = tmp_path / "hosts.yaml"
        line = {"connections": 4, "reason": "synthetic", "credential": credential}
        path.write_text(yaml.safe_dump({"hosts": {ASSETS: line}}), encoding="utf-8")
        return load_host_limits(path)[ASSETS]

    def test_a_key_host(self, tmp_path: Path) -> None:
        assert self._load(tmp_path, "example").credential == "example"

    def test_every_host_but_the_key_host_of_cdse_has_none(self) -> None:
        limits = load_host_limits(CATALOG_DIR / "hosts.yaml")
        assert {host: limit.credential for host, limit in limits.items() if limit.credential} == {
            "eodata.dataspace.copernicus.eu": "cdse"
        }

    @pytest.mark.parametrize("credential", ["", "Example", 3, ["example"], True])
    def test_a_credential_written_wrong(self, tmp_path: Path, credential: object) -> None:
        with pytest.raises(EntryFileError, match="credential is the id of a provider"):
            self._load(tmp_path, credential)


class TestW3OnAnEntry:
    def test_free_account_above_the_catalogue(self, valid_config: DatasetConfig) -> None:
        # adr/0034 §8.1: with W3 the tier may go beyond the catalogue entry.
        for tier in LicenseTier:
            _keyed(valid_config, tier=tier)

    @pytest.mark.parametrize(
        ("account", "provider", "checked"),
        [
            (AccountKind.REQUESTER_PAYS, "example", None),
            (AccountKind.NONE, None, date(2026, 12, 8)),
            (AccountKind.ANONYMOUS_TOKEN, None, date(2026, 12, 8)),
        ],
    )
    def test_w3_with_another_account(
        self, valid_config: DatasetConfig, account: AccountKind, provider: str | None, checked: date | None
    ) -> None:
        # R1 = 1: requester_pays waits for M6-28.
        with pytest.raises(ConfigError, match="W3 needs access.account free_account"):
            _keyed(valid_config, account=account, account_provider=provider, token_free_checked_at=checked)

    def test_w3_twice(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="no other path is released"):
            _keyed(valid_config, account_paths=(AccountPath.W3, AccountPath.W3))

    def test_w3_with_another_path(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="no other path is released"):
            _keyed(valid_config, account_paths=(AccountPath.W3, AccountPath.W4))

    def test_w3_without_a_provider(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="names its account_provider"):
            _keyed(valid_config, account_provider=None)

    def test_w3_on_a_prototype(self, valid_config: DatasetConfig) -> None:
        # R8 = 1: a prototype reads with Otto's own account (W5).
        prototype = replace(valid_config, dataset_id="proto-test", legal_status=LegalStatus.UNCLEAR, legal_note=NOTE)
        with pytest.raises(ConfigError, match="a prototype entry has no access.account_paths W3"):
            _keyed(prototype)


class TestWhereTheyMeet:
    def test_an_entry_with_its_provider_and_key_host(self, valid_config: DatasetConfig) -> None:
        entry = _keyed(valid_config)
        loaded = DatasetRegistry((entry,), hosts=_hosts(), providers={"example": _provider()})
        assert loaded.key_provider(entry) == _provider()
        assert loaded.key_provider(valid_config) is None

    def test_the_read_policy_signs_for_the_key_host_only(self, valid_config: DatasetConfig) -> None:
        # M5-46 plan §3.2: the `credential` of hosts.yaml becomes the gateway's `key_hosts`, nothing else does.
        registry = DatasetRegistry((_keyed(valid_config),), hosts=_hosts(), providers={"example": _provider()})
        assert dict(policy_from_registry(registry).key_hosts) == {ASSETS: "example"}
        assert dict(policy_from_registry(DatasetRegistry((valid_config,))).key_hosts) == {}

    def test_a_provider_the_file_does_not_know(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="'other' is no provider of providers.yaml"):
            DatasetRegistry((_keyed(valid_config, account_provider="other"),), providers={"example": _provider()})

    def test_w3_without_any_providers_file(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="is no provider of providers.yaml"):
            DatasetRegistry((_keyed(valid_config),))

    def test_an_asset_host_that_is_no_key_host(self, valid_config: DatasetConfig) -> None:
        provider = _provider(key_hosts=frozenset({"keys.example.invalid"}))
        with pytest.raises(ConfigError, match="asset hosts assets.example.invalid are no key hosts of example"):
            DatasetRegistry((_keyed(valid_config),), providers={"example": provider})

    def test_the_catalogue_host_as_key_host(self, valid_config: DatasetConfig) -> None:
        provider = _provider(key_hosts=frozenset({ASSETS, CATALOGUE}))
        with pytest.raises(ConfigError, match="the catalogue host is read without a key"):
            DatasetRegistry((_keyed(valid_config),), providers={"example": provider})

    def test_above_the_catalogue_before_the_way_was_checked(self, valid_config: DatasetConfig) -> None:
        provider = _provider(path_checked_at=None)
        with pytest.raises(ConfigError, match="needs the path_checked_at of example"):
            DatasetRegistry((_keyed(valid_config),), providers={"example": provider})
        DatasetRegistry((_keyed(valid_config, tier=LicenseTier.CATALOG),), providers={"example": provider})

    def test_a_provider_without_a_dataset(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="names providers no entry with W3 reads from: example"):
            DatasetRegistry((valid_config,), providers={"example": _provider()})

    def test_a_key_host_without_its_credential(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="assets.example.invalid needs credential: example"):
            DatasetRegistry((_keyed(valid_config),), hosts=_hosts(None), providers={"example": _provider()})

    def test_a_key_host_with_the_credential_of_another_provider(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ConfigError, match="assets.example.invalid needs credential: example"):
            DatasetRegistry((_keyed(valid_config),), hosts=_hosts("other"), providers={"example": _provider()})

    def test_a_credential_on_a_host_no_key_goes_to(self, valid_config: DatasetConfig) -> None:
        hosts = _hosts() | {CATALOGUE: HostLimit(6, None, "synthetic", credential="example")}
        with pytest.raises(ConfigError, match="example.invalid has credential example, but is no key host"):
            DatasetRegistry((_keyed(valid_config),), hosts=hosts, providers={"example": _provider()})

    def test_a_credential_without_any_provider(self, valid_config: DatasetConfig) -> None:
        hosts = {CATALOGUE: HostLimit(6, None, "synthetic"), ASSETS: HostLimit(4, None, "synthetic", credential="x")}
        with pytest.raises(ConfigError, match="has credential x, but is no key host"):
            DatasetRegistry((valid_config,), hosts=hosts)


class TestTheFilesTogether:
    @pytest.fixture
    def catalog(self, tmp_path: Path, valid_config: DatasetConfig) -> Path:
        copy = tmp_path / "catalog"
        shutil.copytree(CATALOG_DIR / "datasets", copy / "datasets")
        shutil.copytree(CATALOG_DIR / "sources", copy / "sources")
        shutil.copy(CATALOG_DIR / "boundaries.yaml", copy / "boundaries.yaml")
        for name in ("retired.yaml", "categories.yaml"):
            shutil.copy(CATALOG_DIR / name, copy / name)
        hosts = (CATALOG_DIR / "hosts.yaml").read_text(encoding="utf-8")
        hosts += f"  {CATALOGUE}:\n    connections: 6\n    reason: synthetic\n"
        hosts += f"  {ASSETS}:\n    connections: 4\n    reason: synthetic\n    credential: example\n"
        (copy / "hosts.yaml").write_text(hosts, encoding="utf-8")
        _providers_file(copy, {"example": PROVIDER, **read_yaml(CATALOG_DIR / "providers.yaml")["providers"]})
        _write(copy / "datasets", _keyed(valid_config))
        return copy

    def test_an_entry_with_w3_reads_from_its_files(self, catalog: Path, valid_config: DatasetConfig) -> None:
        loaded = read_registry(catalog)
        entry = loaded.get(valid_config.dataset_id)
        assert entry.access.account_paths == (AccountPath.W3,)
        assert loaded.key_provider(entry) == _provider()
        assert loaded.host_limits[ASSETS].credential == "example"

    def test_the_line_of_the_key_host_left_out(self, catalog: Path) -> None:
        path = catalog / "hosts.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("    credential: example\n", ""), encoding="utf-8")
        with pytest.raises(ConfigError, match="needs credential: example"):
            read_registry(catalog)

    def test_a_prototype_host_with_a_credential(self, catalog: Path, tmp_path: Path) -> None:
        prototypes = tmp_path / "prototype"
        prototypes.mkdir()
        (prototypes / "hosts.yaml").write_text(
            "hosts:\n  keys.example.org:\n    connections: 2\n    reason: synthetic\n    credential: example\n",
            encoding="utf-8",
        )
        with pytest.raises(EntryFileError, match="a prototype host takes no credential: keys.example.org"):
            read_registry(catalog, prototype_dir=prototypes)


class TestTheCollection:
    def test_the_provider_goes_with_w3(self, valid_config: DatasetConfig) -> None:
        access = to_stac_collection(_keyed(valid_config), _provider())["earthx:access"]
        assert access["account_paths"] == ["W3"]
        assert access["account_provider"] == "example"
        # R3 = 1: what the lock and the form show, nothing of the key hosts, limits or checks.
        assert access["provider"] == {
            "id": "example",
            "title": "Example Space Agency",
            "fields": ["access_key_id", "secret_access_key", "expires_on"],
            "create_key_url": "https://www.example.org/keys",
        }

    def test_no_provider_without_w3(self, valid_config: DatasetConfig) -> None:
        assert "provider" not in to_stac_collection(valid_config)["earthx:access"]

    def test_w3_without_its_provider(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ValueError, match="goes with access.account_paths W3"):
            to_stac_collection(_keyed(valid_config))

    def test_a_provider_without_w3(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ValueError, match="goes with access.account_paths W3"):
            to_stac_collection(valid_config, _provider())

    def test_the_provider_of_another_entry(self, valid_config: DatasetConfig) -> None:
        with pytest.raises(ValueError, match="goes with access.account_paths W3"):
            to_stac_collection(_keyed(valid_config), _provider(provider_id="other"))
