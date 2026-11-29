-- The schedule of the `harvester` (M5-24; docs/plans/m5/m5-24-takt-und-health.md §3.5).
--
-- One row per task, its latest start: `health` (the health check of every full entry) and `materialize:<dataset_id>`.
-- What is due follows from this table and the clock alone, so a restart, a second instance and the double click
-- "EarthX Harvest" all see the same schedule. A start without an end (`outcome` NULL) was cut off and counts as failed.
CREATE TABLE public.earthx_schedule_run (
    task         text        COLLATE "C" PRIMARY KEY CHECK (task ~ '^(health|materialize:[a-z0-9][a-z0-9._-]*)$'),
    started_at   timestamptz NOT NULL,
    finished_at  timestamptz,
    outcome      text        CHECK (outcome IN ('ok', 'failed')),
    CHECK ((outcome IS NULL) = (finished_at IS NULL))
);
