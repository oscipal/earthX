"""The job of the onboarding check, in a process of its own so that it can be stopped at its time limit (V5).

Imports only the core: a spawned process starts from nothing and should not load the tiler to run one recipe.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from rio_cogeo.cogeo import cog_validate

from earthx.processing import RunResult, run, worker_environment
from earthx.processing.operators import REGISTRY as OPERATORS
from earthx.processing.recipe import parse_recipe


def job_outcome(recipe: str, workdir: Path) -> dict[str, Any]:
    """Run ``recipe`` (its JSON) in ``workdir``; what the check needs of the result, never a path or an address."""
    try:
        with worker_environment():
            result = run(parse_recipe(recipe, OPERATORS), workdir=workdir, progress=lambda done, total: None)
        if not isinstance(result, RunResult):
            return {"error": "the recipe is no raster job"}
        is_cog, _, _ = cog_validate(str(result.path), quiet=True)
        return {
            "valid_pixels": result.valid_pixels,
            "is_cog": bool(is_cog),
            "kilobytes": round(result.path.stat().st_size / 1024),
            "properties": result.properties,
        }
    except Exception as error:  # noqa: BLE001 - the edge of the job: the kind of failure goes back, nothing else
        return {"error": type(error).__name__}


def run_job(recipe: str, workdir: str, answer: Any) -> None:
    """:func:`job_outcome` in the spawned process, into ``answer`` (a queue); no log record leaves the process, since
    GDAL's messages name the address of the file."""
    logging.disable(logging.CRITICAL)
    answer.put(job_outcome(recipe, Path(workdir)))
