"""Onboarding profiles and how the entries follow them (adr/0031 §7.1, §10.2 row 7; docs/plans/m5/v2-profile.md §5).

The profiles are the files under ``backend/catalog/profiles/``; the entries are the released registry. Cases of error
write a changed profile into ``tmp_path`` or change an entry with ``dataclasses.replace``.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import typing
from pathlib import Path

import pytest

from earthx.catalog import profiles as profiles_module
from earthx.catalog import registry as registry_module
from earthx.catalog.collection import to_stac_collection
from earthx.catalog.entry_files import EntryFileError, dump_yaml, read_yaml, to_plain
from earthx.catalog.profiles import (
    DATASET_FIELDS,
    DIFFERS,
    NEVER_FROM_PROFILE,
    NOT_A_MODEL,
    NOT_DERIVED,
    NOT_IN_PROFILE,
    PROFILES_DIR,
    STALE,
    UNKNOWN_PROFILE,
    Finding,
    Profile,
    ProfileError,
    check_entries,
    check_entry,
    compare,
    profile_fields,
    read_profile,
    read_profiles,
)
from earthx.catalog.registry import ConfigError, DatasetConfig, ProfileDeviation
from earthx.catalog.search_text import search_text
from tests.catalog.entries import BEV_ALS_DGM, COP_DEM_GLO_30, ESA_WORLDCOVER_2021, REGISTRY, SENTINEL_2_L2A

PROFILES = read_profiles()
ENTRIES = tuple(REGISTRY)
PROFILED = [entry for entry in ENTRIES if entry.profile is not None]

# sha256 of the collection JSON, of the plain data without `profile` and `deviations` and of the search text of each
# entry V2 put on a profile, measured on `main` f0b6d31 before V2 (plan §5, F3). A deliberate change to one of these
# entries renews its line: print `_fingerprints(REGISTRY.get("<id>"))` and copy it here.
# Renewed by DS-05a: the collection and the plain data gained `capabilities.sar_backscatter: false` and, at the step
# presets of the elevation models, `tooltip: null`; without those two they are the values of f0b6d31, the search text
# unchanged.
BEFORE_PROFILES = {
    "cop-dem-glo-30": (
        "67babb1bf4ebabb699ff19267523036095e5a2a5091bf28039b4e5a55ef13595",
        "9297cd1d4b811bca898cf02b91c85aab263f3af73152f707766506c7b558e8ea",
        "fdf8e8207a98807643096844803066f1d53f6d88480a324a26475d6732328cb5",
    ),
    "swissalti3d": (
        "b7b6d930d36e34fa078922d402c2ea7ffa8d64a07f00239bf098d2987d0a217d",
        "149d18ff8c236283446955b2ac87b1e35cc9d7add2f434d28aa7c5e46cf31cf0",
        "ae9bf70140587e6be40d3ecae499dde96561f7dcd5fbad2263758269df121522",
    ),
    "bev-als-dgm": (
        "24c04735af1b7ebae8a9633911ef7bc614afdb1b73c4c1dd06554d44047b56af",
        "bed1f2ea06f717fa6e2ef0e2cef74b8dd66dd2ba5f817906c413c32e221aab67",
        "058ceace81db5b763dcf52b9a68149fcdd8b927cca27318620d387ea15804c81",
    ),
    "esa-worldcover-2020": (
        "9bba110d2d5f295362893831edae51ddee77c35abcf01c7fc5ff1bd728a0ab1f",
        "c2d24eb6c1d1cdf821b007911c0235091d482204ff6cf8f34a6b705f35d384f5",
        "6726421824714ec0e5072c9cc2888326ad6f55afa34c8c9ca933522e11233713",
    ),
    "esa-worldcover-2021": (
        "d57d72e2b5b4bf59d3f6e99b4fddad5a1819e11ade2c79580df4d20278837c9c",
        "45693cb12ccb59e248cc781a33b11755e1c463986a06d20626b50e659fa25d88",
        "af240a60c622c243a031f61ed05b17311c43c7ea8e503e597087220680f87ef6",
    ),
}


def _hash(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _fingerprints(entry: DatasetConfig) -> tuple[str, str, str]:
    plain = to_plain(entry)
    plain.pop("profile", None)
    plain.pop("deviations", None)
    return (
        _hash(to_stac_collection(entry)),
        _hash(plain),
        _hash(dataclasses.asdict(search_text(entry))),
    )


def _leaves(data: object, path: str = "") -> list[str]:
    if isinstance(data, dict) and data:
        return [leaf for key, value in data.items() for leaf in _leaves(value, f"{path}.{key}" if path else key)]
    return [path]


def _set(data: dict, path: str, value: object) -> None:
    *parents, last = path.split(".")
    for key in parents:
        data = data[key]
    data[last] = value


def _with_fields(profile: Profile, path: str, value: object) -> Profile:
    fields = copy.deepcopy(dict(profile.fields))
    _set(fields, path, value)
    return dataclasses.replace(profile, fields=fields)


def _deviating(entry: DatasetConfig, *deviations: tuple[str, str]) -> DatasetConfig:
    return dataclasses.replace(entry, deviations=tuple(ProfileDeviation(field, reason) for field, reason in deviations))


# --- the entries of the registry ---------------------------------------------------------------------------------


def test_the_profiles_of_v2_are_there():
    assert set(PROFILES) == {"elevation", "land-cover"}
    assert {entry.dataset_id: entry.profile for entry in PROFILED} == {
        "cop-dem-glo-30": "elevation",
        "swissalti3d": "elevation",
        "bev-als-dgm": "elevation",
        "esa-worldcover-2020": "land-cover",
        "esa-worldcover-2021": "land-cover",
    }


def test_every_entry_follows_its_profile_and_every_profile_its_entries():
    """Profile fidelity (adr/0031 §10.2 row 7): each field of the profile equal or a deviation with its reason."""
    assert [str(finding) for finding in check_entries(ENTRIES, PROFILES)] == []


@pytest.mark.parametrize(
    ("name", "leaf"),
    [(name, leaf) for name, profile in PROFILES.items() for leaf in _leaves(dict(profile.fields))],
    ids=lambda value: value,
)
def test_a_change_to_a_profile_shows_in_every_entry_of_it(name: str, leaf: str):
    """adr/0031 §13: a change to a profile turns every entry red that does not name the field as a deviation."""
    changed = {**PROFILES, name: _with_fields(PROFILES[name], leaf, "changed in the test")}
    for entry in (entry for entry in PROFILED if entry.profile == name):
        covered = any(leaf == d.field or leaf.startswith(f"{d.field}.") for d in entry.deviations)
        expected = [] if covered else [Finding(entry.dataset_id, leaf, DIFFERS)]
        assert check_entry(entry, changed) == expected


@pytest.mark.parametrize("entry", PROFILED, ids=lambda entry: entry.dataset_id)
def test_the_entries_behave_as_before_the_profiles(entry: DatasetConfig):
    """Plan §1 point 4: the same collection, the same fields and the same search text as on `main` before V2."""
    assert _fingerprints(entry) == BEFORE_PROFILES[entry.dataset_id]


@pytest.mark.parametrize("entry", PROFILED, ids=lambda entry: entry.dataset_id)
def test_profile_and_deviations_change_no_output(entry: DatasetConfig):
    bare = dataclasses.replace(entry, profile=None, deviations=())
    assert to_stac_collection(bare) == to_stac_collection(entry)
    assert search_text(bare) == search_text(entry)


def test_an_entry_without_a_profile_is_not_compared():
    assert SENTINEL_2_L2A.profile is None
    assert check_entry(SENTINEL_2_L2A, PROFILES) == []


# --- the classes of the fields ----------------------------------------------------------------------------------


def _resolves(kind: type, parts: list[str]) -> bool:
    """Whether the path of ``parts`` names a field of ``kind``, through dataclasses, optionals and tuples."""
    if not parts:
        return True
    name = parts[0].removesuffix("[]")
    hints = typing.get_type_hints(kind, vars(registry_module))
    if name not in hints:
        return False
    stack, rest = [hints[name]], parts[1:]
    if not rest:
        return True
    while stack:
        hint = stack.pop()
        if isinstance(hint, type) and dataclasses.is_dataclass(hint) and _resolves(hint, rest):
            return True
        stack.extend(typing.get_args(hint))
    return name == "params" and len(rest) == 1  # the parameters of a preset are a mapping of the operator's


@pytest.mark.parametrize("pattern", [*DATASET_FIELDS, *NEVER_FROM_PROFILE])
def test_every_field_of_a_class_is_a_field_of_an_entry(pattern: str):
    assert _resolves(DatasetConfig, pattern.split("."))


def test_every_field_of_an_entry_is_in_exactly_one_class():
    """A new field of the registry is a profile field until it is classed, and every profile then lacks it."""
    whole = [pattern for pattern in (*DATASET_FIELDS, *NEVER_FROM_PROFILE) if "." not in pattern]
    classes = [*whole, *profile_fields(), "profile", "deviations"]
    assert sorted(classes) == sorted(field.name for field in dataclasses.fields(DatasetConfig))


def test_a_profile_never_sets_the_licence_or_the_legal_status():
    """adr/0031 §7.2."""
    for name in ("license", "legal_status", "legal_note", "access", "source"):
        assert name not in profile_fields()


# --- the comparison ---------------------------------------------------------------------------------------------


def test_a_value_that_differs_is_found_with_its_path():
    assert compare({"viewer": {"min_zoom": 9}}, {"viewer": {"min_zoom": 13}}, []) == [("viewer.min_zoom", DIFFERS)]


def test_a_deviation_covers_the_fields_below_it():
    assert (
        compare({"viewer": {"min_zoom": 9, "max_zoom": 19}}, {"viewer": {"min_zoom": 7, "max_zoom": 15}}, ["viewer"])
        == []
    )


def test_a_deviation_that_equals_the_profile_is_stale():
    assert compare({"maturity": "stable"}, {"maturity": "stable"}, ["maturity"]) == [("maturity", STALE)]


def test_a_deviation_outside_the_profile_is_found():
    assert compare({"maturity": "stable"}, {"maturity": "stable"}, ["viewer.group_by"]) == [
        ("viewer.group_by", NOT_IN_PROFILE)
    ]


def test_a_field_the_profile_lacks_or_has_alone_differs():
    assert compare({"mask": {"a": 1}}, {"mask": {"b": 1}}, []) == [("mask.a", DIFFERS), ("mask.b", DIFFERS)]
    assert compare({"mask": None}, {"mask": {"b": 1}}, []) == [("mask", DIFFERS)]


def test_a_boolean_never_equals_a_number():
    assert compare({"capabilities": {"roi": True}}, {"capabilities": {"roi": 1}}, []) == [("capabilities.roi", DIFFERS)]


def test_the_bands_of_a_preset_are_the_entry_s():
    """`step_presets[].params.bands` is a field of the dataset: `data` and `dtm` follow the same profile."""
    assert COP_DEM_GLO_30.step_presets[0].params["bands"] != BEV_ALS_DGM.step_presets[0].params["bands"]
    assert not any(finding.field.startswith("step_presets") for finding in check_entries(ENTRIES, PROFILES))


def test_a_changed_entry_is_found():
    changed = dataclasses.replace(
        BEV_ALS_DGM, capabilities=dataclasses.replace(BEV_ALS_DGM.capabilities, normalization=False)
    )
    assert check_entry(changed, PROFILES) == [Finding("bev-als-dgm", "capabilities.normalization", DIFFERS)]


def test_a_stale_deviation_of_an_entry_is_found():
    entry = _deviating(BEV_ALS_DGM, ("default_render.rescale", "x."), ("maturity", "Stable as the profile."))
    assert check_entry(entry, PROFILES) == [Finding("bev-als-dgm", "maturity", STALE)]


@pytest.mark.parametrize("field", ["title", "viewer.group_by", "coverage.max_geotile_level", "viewer.zoom"])
def test_a_deviation_on_a_field_of_the_dataset_or_none_at_all_is_found(field: str):
    entry = _deviating(BEV_ALS_DGM, ("default_render.rescale", "x."), (field, "Something."))
    assert check_entry(entry, PROFILES) == [Finding("bev-als-dgm", field, NOT_IN_PROFILE)]


def test_an_entry_naming_an_unknown_profile_is_found():
    entry = dataclasses.replace(BEV_ALS_DGM, profile="orthophoto", deviations=())
    assert check_entry(entry, PROFILES) == [Finding("bev-als-dgm", "profile", UNKNOWN_PROFILE)]


def test_a_profile_value_no_model_holds_is_found():
    changed = {**PROFILES, "land-cover": _with_fields(PROFILES["land-cover"], "viewer.max_zoom", 16)}
    found = check_entries(ENTRIES, changed)
    assert Finding("profile land-cover", "viewer.max_zoom", NOT_DERIVED) in found


def test_a_model_that_does_not_name_the_profile_is_found():
    changed = {
        **PROFILES,
        "land-cover": dataclasses.replace(PROFILES["land-cover"], derived_from=("sentinel-2-c1-l2a",)),
    }
    found = check_entries(ENTRIES, changed)
    assert Finding("profile land-cover", "sentinel-2-c1-l2a", NOT_A_MODEL) in found


def test_a_finding_names_the_field_and_never_the_value():
    changed = dataclasses.replace(
        ESA_WORLDCOVER_2021, viewer=dataclasses.replace(ESA_WORLDCOVER_2021.viewer, min_zoom=11)
    )
    (finding,) = check_entry(changed, PROFILES)
    assert "11" not in str(finding) and "viewer.min_zoom" in str(finding)


# --- the fields of an entry -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("profile", "deviations", "message"),
    [
        (None, (("viewer.min_zoom", "A reason."),), "need a profile"),
        ("Elevation", (), "name of a profile"),
        ("elevation", (("viewer..min_zoom", "A reason."),), "path of names"),
        ("elevation", (("Viewer", "A reason."),), "path of names"),
        ("elevation", (("viewer", ""),), "one line"),
        ("elevation", (("viewer", " padded"),), "one line"),
        ("elevation", (("viewer", "two\nlines"),), "one line"),
        ("elevation", (("viewer", "A."), ("viewer", "B.")), "twice"),
        ("elevation", (("viewer", "A."), ("viewer.min_zoom", "B.")), "covers the fields below"),
    ],
)
def test_the_profile_fields_of_an_entry_are_checked(profile, deviations, message: str):
    with pytest.raises(ConfigError, match=message):
        dataclasses.replace(
            BEV_ALS_DGM, profile=profile, deviations=tuple(ProfileDeviation(f, r) for f, r in deviations)
        )


# --- the profile files ------------------------------------------------------------------------------------------


def _profile_data(name: str = "land-cover") -> dict:
    return read_yaml(PROFILES_DIR / f"{name}.yaml")


def _write(directory: Path, data: object, name: str = "land-cover") -> Path:
    path = directory / f"{name}.yaml"
    path.write_text(dump_yaml(data), encoding="utf-8")
    return path


def test_a_profile_comes_back_equal_through_its_file(tmp_path: Path):
    assert read_profile(_write(tmp_path, _profile_data())) == PROFILES["land-cover"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(colour="red"), "exactly"),
        (lambda d: d.pop("derived_from"), "exactly"),
        (lambda d: d.update(profile="landcover"), "named <profile>.yaml"),
        (lambda d: d.update(way="display"), "way is one of"),
        (lambda d: d.pop("check_step"), "exactly"),
        (lambda d: d.update(check_step="mask"), "check_step"),
        (lambda d: d.update(check_step={"op": "mask"}), "check_step"),
        (lambda d: d.update(check_step={"op": "mask", "op_version": 0}), "check_step"),
        (lambda d: d.update(check_step={"op": "mask", "op_version": True}), "check_step"),
        (lambda d: d.update(check_step={"op": "", "op_version": 1}), "check_step"),
        (lambda d: d.update(derived_from=[]), "derived_from"),
        (lambda d: d.update(derived_from=["a", "a"]), "derived_from"),
        (lambda d: d.update(fields=[]), "fields is a mapping"),
        (lambda d: d["fields"].pop("viewer"), r"lacks the profile fields \['viewer'\]"),
        (lambda d: d["fields"].update(title="Land"), r"no profile field: \['title'\]"),
        (lambda d: d["fields"].update(legal_status="cleared"), "no profile field"),
        (lambda d: d["fields"]["viewer"].update(group_by=["datetime"]), r"\['viewer.group_by'\]"),
        (lambda d: d["fields"]["mask"].update(classes=[]), r"\['mask.classes'\]"),
    ],
)
def test_a_wrong_profile_file_is_an_error(tmp_path: Path, change, message: str):
    data = _profile_data()
    change(data)
    with pytest.raises(ProfileError, match=message):
        read_profile(_write(tmp_path, data))


def test_a_band_in_a_preset_of_a_profile_is_an_error(tmp_path: Path):
    data = _profile_data("elevation")
    data["fields"]["step_presets"][0]["params"]["bands"] = ["data"]
    with pytest.raises(ProfileError, match=r"step_presets\[\]\.params\.bands"):
        read_profile(_write(tmp_path, data, "elevation"))


def test_a_profile_that_is_no_mapping_is_an_error(tmp_path: Path):
    with pytest.raises(ProfileError, match="mapping"):
        read_profile(_write(tmp_path, ["elevation"]))


def test_a_profile_that_is_no_valid_yaml_is_an_error(tmp_path: Path):
    path = tmp_path / "land-cover.yaml"
    path.write_text("profile: &a land-cover\nway: *a\n", encoding="utf-8")
    with pytest.raises(EntryFileError, match="anchor"):
        read_profile(path)


def test_a_directory_of_profiles_holds_profiles_and_a_readme(tmp_path: Path):
    _write(tmp_path, _profile_data())
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    assert set(read_profiles(tmp_path)) == {"land-cover"}


def test_the_display_profiles_of_adr_0039_are_not_read_yet(tmp_path: Path):
    (tmp_path / "display").mkdir()
    with pytest.raises(ProfileError, match="adr/0039"):
        read_profiles(tmp_path)


def test_a_stray_file_among_the_profiles_is_an_error(tmp_path: Path):
    (tmp_path / "elevation.yml").write_text("x", encoding="utf-8")
    with pytest.raises(ProfileError, match="only <profile>.yaml"):
        read_profiles(tmp_path)


def test_no_process_reads_the_profiles():
    """F4: the profiles stay out of the image, and only `catalog.profiles` reads them."""
    dockerfile = (Path(profiles_module.__file__).resolve().parents[2] / "Dockerfile").read_text(encoding="utf-8")
    assert "profiles" not in dockerfile
