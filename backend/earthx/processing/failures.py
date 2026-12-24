"""What a failed run is called (adr/0013 §5.6, plan M4-08a F1, K7).

`jobs` keeps a run's ``error_kind`` and decides from it alone whether a second
attempt can help; it may not look at the exception itself (it imports neither
`gateway` nor `readers`). The child calls :func:`failure_kind` at its edge and sends
the name over the pipe. Nothing but the name leaves: no message, no address, no
coordinate.
"""

from __future__ import annotations

from earthx.processing.errors import (
    AoiOutsideInputs,
    CredentialMissing,
    GridMismatch,
    PassDoesNotJoin,
    RecipeInvalid,
    RunCancelled,
    ScalingMismatch,
    UnsupportedRecipe,
)
from earthx.readers import read_failure_kind, source_failure_kind
from earthx.readers.failures import SOURCE_KINDS
from earthx.readers.keyed import KeyedReadFailed

__all__ = ["failure_kind", "run_failure_kind"]


def failure_kind(error: BaseException) -> str:
    """One short name for ``error``; ``"unknown"`` when nothing here recognises it."""
    if isinstance(error, RunCancelled):
        return "cancelled"
    if isinstance(error, MemoryError):
        return "out_of_memory"
    if isinstance(error, RecipeInvalid):
        return "recipe_invalid"
    if isinstance(error, UnsupportedRecipe):
        return "unsupported_recipe"
    if isinstance(error, ScalingMismatch):
        return "scaling_mismatch"
    if isinstance(error, PassDoesNotJoin):
        return error.kind
    if isinstance(error, GridMismatch):
        return "grid_mismatch"
    if isinstance(error, AoiOutsideInputs):
        return "aoi_outside_inputs"
    if isinstance(error, CredentialMissing):
        return "credential_missing"
    if isinstance(error, KeyedReadFailed):
        # A read with a user's key (M5-48 §2.7): its refusals by name, the source's failures as for any read.
        if error.kind.startswith("credential_") or error.kind in SOURCE_KINDS:
            return error.kind
        return "unknown"
    return source_failure_kind(error) or "unknown"


def run_failure_kind(error: BaseException) -> str:
    """:func:`failure_kind` for the child of a run, which also names a block that could not be read (M6-36).

    A name of its own only here: the children of the display way take ``unknown`` as a code they repeat, and a name they do
    not know would end the repetition.
    """
    kind = failure_kind(error)
    return read_failure_kind(error) or kind if kind == "unknown" else kind
