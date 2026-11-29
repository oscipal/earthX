"""The onboarding check lives outside ``backend/tests/`` and ``backend/tests_live/`` on purpose (V5, adr/0002 §2).

``pytest`` alone collects only ``backend/tests`` (``pyproject.toml``), and the daily live smoke collects only
``backend/tests_live``; only ``.github/workflows/onboarding-check.yml`` names this directory. The network guard of
``backend/tests/conftest.py`` does not apply: this is a place that is supposed to reach the source.
"""

from __future__ import annotations

import pytest


def pytest_xdist_auto_num_workers(config: pytest.Config) -> int:
    """One process: the check keeps one gateway with the limits per host for the whole run (as ``tests_live``)."""
    return 0
