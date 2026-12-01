"""pgstac's pool in `api` connects with the password from PGPASSFILE alone (M6-06, adr/0042 §6.3).

The file is written from the test database's own settings into a temporary directory with mode 0600, the only mode
libpq and asyncpg accept; PGPASSWORD is removed for the test.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from stac_fastapi.pgstac.db import _create_pool

from earthx.api.main import postgres_settings

pytestmark = pytest.mark.anyio


async def test_the_pool_of_pgstac_connects_through_the_password_file(
    require_postgres_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = os.environ
    passfile = tmp_path / "pgpass"
    passfile.touch(mode=0o600)
    fields = (env["PGHOST"], env.get("PGPORT", "5432"), env["PGDATABASE"], env["PGUSER"], env["PGPASSWORD"])
    passfile.write_text(":".join(fields) + "\n", encoding="utf-8")
    monkeypatch.delenv("PGPASSWORD")
    monkeypatch.setenv("PGPASSFILE", str(passfile))

    pool = await _create_pool(postgres_settings())
    try:
        async with pool.acquire() as conn:
            assert await conn.fetchval("select 1") == 1
    finally:
        await pool.close()
