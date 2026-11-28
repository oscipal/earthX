-- The health check of every full entry (M5-24; docs/plans/m5/m5-24-takt-und-health.md §3.2; adr/0025 §6.6).
--
-- One row per entry, the latest check: the three requests of the live smoke (catalogue, one item, a range), run by the
-- schedule of the `harvester` or by the double click "EarthX Harvest". `api` adds the row to the collection under
-- `earthx:health`; the date never stands in the registry, so a check makes no pull request (adr/0025 §6.6). A failed
-- check keeps `last_passed_at` and changes nothing else (adr/0031 X1). An entry skipped by a run (not its day, a host
-- resting) keeps its row as it was.
--
-- `reason` names the step and why it failed, never an address, an item or a tile (V4 plan §3.4).
CREATE TABLE public.earthx_health_check (
    dataset_id      text        COLLATE "C" PRIMARY KEY,
    outcome         text        NOT NULL CHECK (outcome IN ('passed', 'failed')),
    reason          text        CHECK (length(reason) BETWEEN 1 AND 200 AND reason !~ '://'),
    checked_at      timestamptz NOT NULL,
    last_passed_at  timestamptz,
    CHECK ((outcome = 'passed') = (reason IS NULL)),
    CHECK (outcome = 'failed' OR last_passed_at = checked_at)
);
