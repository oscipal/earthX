"""The secret of the place-search cache's keys (M6-16 E4, L7 = 1): from `geocode/cache_key`, without the file random."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from earthx.api.dependencies import GEOCODE_KEY_FILE_ENV, GeocodeKeyError, geocode_cache_secret, resolve_geocoder_config


class TestTheSecretOfThePlaceSearchCache:
    """M6-16 E4 (L7 = 1): the keys of the cache are an HMAC with `geocode/cache_key`; without the file, a random one."""

    URL = {"EARTHX_GEOCODER_URL": "https://geocoder.example.org"}

    def test_the_file_gives_the_secret(self, tmp_path: Path) -> None:
        key = tmp_path / "cache_key"
        key.write_text("ab" * 32 + "\n", encoding="utf-8")
        assert geocode_cache_secret({GEOCODE_KEY_FILE_ENV: str(key)}) == bytes.fromhex("ab" * 32)

    def test_without_the_file_every_process_draws_its_own(self) -> None:
        first, second = geocode_cache_secret({}), geocode_cache_secret({})
        assert len(first) == 32 and first != second

    @pytest.mark.parametrize(
        "content",
        ["", "ab" * 31, "ab" * 33, "AB" * 32, "zz" * 32, "ab" * 16 + " " + "ab" * 16, "changeme"],
        ids=["empty", "short", "long", "upper case", "not hex", "space inside", "placeholder"],
    )
    def test_a_file_that_is_not_64_hex_characters_turns_place_search_off(
        self, content: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        key = tmp_path / "cache_key"
        key.write_text(content, encoding="utf-8")
        with pytest.raises(GeocodeKeyError):
            geocode_cache_secret({GEOCODE_KEY_FILE_ENV: str(key)})
        with caplog.at_level(logging.WARNING, logger="earthx.api.dependencies"):
            assert resolve_geocoder_config({**self.URL, GEOCODE_KEY_FILE_ENV: str(key)}) is None
        assert GEOCODE_KEY_FILE_ENV in caplog.text and "place search stays off" in caplog.text
        assert str(tmp_path) not in caplog.text
        if content:
            assert content not in caplog.text

    def test_a_file_that_cannot_be_read_names_the_variable_not_the_path(self, tmp_path: Path) -> None:
        with pytest.raises(GeocodeKeyError) as raised:
            geocode_cache_secret({GEOCODE_KEY_FILE_ENV: str(tmp_path / "missing")})
        assert GEOCODE_KEY_FILE_ENV in str(raised.value) and str(tmp_path) not in str(raised.value)

    def test_the_secret_is_not_in_the_repr_of_the_config(self, tmp_path: Path) -> None:
        key = tmp_path / "cache_key"
        key.write_text("cd" * 32, encoding="utf-8")
        config = resolve_geocoder_config({**self.URL, GEOCODE_KEY_FILE_ENV: str(key)})
        assert config is not None and config.cache_secret == bytes.fromhex("cd" * 32)
        assert "cd" * 4 not in repr(config) and "\\xcd" not in repr(config)
