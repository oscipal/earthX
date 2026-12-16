"""Process entrypoint for `harvester` (architekturplan.md 3.2): the schedule of the pipeline (M5-24, adr/0025 §8).

The switch ``EARTHX_HARVESTER_SCHEDULE`` decides whether the process runs the schedule (plan
docs/plans/m5/m5-24-takt-und-health.md §3.6, F1): ``on`` on the server (M6), ``off`` (or empty) locally, where the double
click "EarthX Harvest" runs one pass instead. Any other value stops the start. With the switch on, a thread with an
event loop of its own runs a pass at once and then every :data:`PULSE_S` seconds; what a pass does is decided by
:mod:`earthx.discovery.schedule` alone, so ``/health`` keeps answering while ``materialize`` runs. The log names tasks
and their result only. While the stop of the server is set (M6-31, ``EARTHX_SOURCE_STOP``), a pulse runs no pass and
says so; a pass under way ends at the stop, and the thread goes on to the next pulse.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI

from earthx.discovery import schedule
from earthx.discovery.source_gateway import ends_on_stop, sources_stopped, stop_switch
from earthx.gateway import user_agent_from_env
from earthx.logging import RequestIdMiddleware, configure_logging

SWITCH_ENV = "EARTHX_HARVESTER_SCHEDULE"
#: The pulse of the schedule; that a task is due is decided per day, so an hour only bounds how late it starts.
PULSE_S = 3600.0

_log = logging.getLogger("earthx.discovery.main")


def schedule_on(environ: Mapping[str, str] = os.environ) -> bool:
    value = environ.get(SWITCH_ENV, "").strip()
    if value in ("", "off"):
        return False
    if value == "on":
        return True
    raise ValueError(f"{SWITCH_ENV} is on or off, not {value!r}")


def _pulse(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            if sources_stopped():
                _log.info("schedule pass skipped: sources stopped")
                stop.wait(PULSE_S)
                continue
            outcomes = asyncio.run(schedule.tick())
        except Exception as error:  # the next pulse tries again
            _log.error("schedule pass failed: %s", type(error).__name__)
        except BaseException as error:
            if not ends_on_stop(error):
                raise
            _log.info("schedule pass ended: sources stopped")
        else:
            for outcome in outcomes or []:
                _log.info("schedule task %s: %s", outcome.task, "ok" if outcome.ok else "failed")
            _log.info(schedule.summary(outcomes))
        stop.wait(PULSE_S)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    if app.state.schedule_on:
        threading.Thread(target=_pulse, args=(stop,), name="earthx-schedule", daemon=True).start()
    try:
        yield
    finally:
        stop.set()


# M3-16: this process's own JSON logging, before anything can log a line
# (K-01/K-02) — the compose command starts it with `--no-access-log`, so
# `RequestIdMiddleware` below is this process's only access log.
configure_logging()

app = FastAPI(title="earthx-harvester", lifespan=lifespan)
app.state.schedule_on = schedule_on()
if app.state.schedule_on:
    # Every process that fetches checks its User-Agent at start (M5-18 §3.1): a bad one stops it here, not each task.
    user_agent_from_env()
    # And the folder of the stop (M6-31): a mount forgotten in compose stops the start, not each pass.
    stop_switch()
app.add_middleware(RequestIdMiddleware)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "harvester", "schedule": "on" if app.state.schedule_on else "off"}
