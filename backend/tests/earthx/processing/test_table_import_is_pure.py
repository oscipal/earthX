"""The table readers load no platform service (KLAERUNGEN B9; A21b).

Same probe as ``test_import_is_pure.py`` — a fresh process, ``boto3`` hidden as in the image —
but for the modules that read statistics tables: they run in the worker and must stay pure.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]

FORBIDDEN = ("psycopg", "psycopg_pool", "asyncpg", "botocore", "boto3", "earthx.objectstore", "requests")

MODULES = (
    "table_cells",
    "table_classes",
    "table_csv",
    "table_cube",
    "table_formats",
    "table_jsonstat",
    "table_keys",
    "table_layout",
    "table_px",
    "table_xlsx",
)


def test_the_table_modules_load_no_database_no_object_store_and_no_http_client() -> None:
    imports = "\n".join(f"import earthx.processing.{name}" for name in MODULES)
    loaded = "sorted(name for name, module in sys.modules.items() if module is not None)"
    script = f"import json, sys\nsys.modules['boto3'] = None\n{imports}\nprint(json.dumps({loaded}))"
    output = subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND, capture_output=True, text=True, check=True, timeout=120
    )
    names = json.loads(output.stdout.strip().splitlines()[-1])
    assert "earthx.processing.table_keys" in names
    assert not [n for n in names if n.split(".")[0] in FORBIDDEN or n.startswith(FORBIDDEN)]
