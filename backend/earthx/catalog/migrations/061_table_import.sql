-- The table blocks of the statistics map and their imports (A21c; docs/plans/anzeige/a21-statistik-auf-der-karte.md
-- §8.3, §17.4).
--
-- * `earthx_listed_display`: a fourth kind, `table` (art `table`, which migration 057 already allows). A table block
--   names the boundary set and stand its keys were matched to (`boundary_set`, `boundary_stand`), so that the map finds
--   its tiles and `catalog-load` its area without reading the file of values; both empty for every other kind and
--   both set before a table block is shown. No foreign key to `earthx_boundary_set`: `catalog-load` writes a set anew
--   when Git changes it, and a block must not go with it.
-- * `earthx_table_import`: one row per listed entry, the latest version of its table. The step `harvest-display`
--   writes a request (`queued`) after the probe of a table; the worker claims it (`running`, with a lease), reads the
--   file through `gateway` with the readers of A21b in a child, matches its keys to the built sets, writes the file of
--   values to `display/{dataset_id}/{version}/` and closes the row as `done` with the outcome of its check, or as
--   `failed` with a code. A table of its own and not a profile in `earthx_display_import` (044): that table still has
--   `dataset_id` alone as its key, and an entry with a vector file and a table would share one row. `country` is the
--   country of the entry's source, the scheme the reader reads the keys in (A21b: a CSV of the BFS is Swiss, H11).
--   `source` is read by the worker and never logged (B8).
--
-- Additive: an image without this migration runs on the new schema (it never writes `table`). The way back is
-- `down/061_table_import.sql`.
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_kind_check;
ALTER TABLE public.earthx_listed_display ADD CONSTRAINT earthx_listed_display_kind_check
    CHECK (kind IN ('map_wms', 'map_wmts', 'map_ogcapi', 'vector', 'raster', 'table'));
ALTER TABLE public.earthx_listed_display
    ADD COLUMN boundary_set text CHECK (boundary_set ~ '^[a-z]{2}-[a-z_]{2,32}$'),
    ADD COLUMN boundary_stand date,
    ADD CONSTRAINT earthx_listed_display_boundary CHECK ((boundary_set IS NULL) = (boundary_stand IS NULL)),
    ADD CONSTRAINT earthx_listed_display_boundary_kind CHECK (boundary_set IS NULL OR kind = 'table'),
    ADD CONSTRAINT earthx_listed_display_table_shown
        CHECK (kind <> 'table' OR state <> 'display_visible' OR boundary_set IS NOT NULL);

CREATE TABLE public.earthx_table_import (
    dataset_id       text             COLLATE "C" PRIMARY KEY
                                      REFERENCES public.earthx_listed_entry (dataset_id) ON DELETE CASCADE,
    version          text             NOT NULL CHECK (version ~ '^[a-z0-9]{4,64}$'),
    source           text             NOT NULL CHECK (source ~ '^https://[^/?#\s@]+([/?#]|$)'),
    host             text             NOT NULL CHECK (host <> ''),
    country          text             NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
    status           text             NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'expired')),
    attempts         smallint         NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim            uuid,
    worker           text,
    lease_until      timestamptz,
    reason           text             CHECK (reason ~ '^[a-z0-9_]{2,40}$'),
    detail           text[]           CHECK (cardinality(detail) <= 16),
    outcome          text             CHECK (outcome IN ('passed', 'failed')),
    -- `ok`, or why the table has no map: a note of the match (`no_region_key`, `keys_unmatched`, `stand_missing` ...)
    -- or of the check of plan §8.4.
    check_reason     text             CHECK (check_reason ~ '^[a-z0-9_]{2,40}$'),
    -- The format by the bytes, as the reader read it.
    format           text             CHECK (format IN ('csv', 'xlsx', 'px', 'jsonstat')),
    boundary_set     text             CHECK (boundary_set ~ '^[a-z]{2}-[a-z_]{2,32}$'),
    boundary_stand   date,
    regions          integer          CHECK (regions >= 0),
    matched          integer          CHECK (matched >= 0),
    rows_other_level integer          CHECK (rows_other_level >= 0),
    measures         smallint         CHECK (measures >= 0),
    periods          smallint         CHECK (periods >= 0),
    west             double precision CHECK (west BETWEEN -180 AND 180),
    south            double precision CHECK (south BETWEEN -90 AND 90),
    east             double precision CHECK (east BETWEEN -180 AND 180),
    north            double precision CHECK (north BETWEEN -90 AND 90),
    source_bytes     bigint           CHECK (source_bytes >= 0),
    seconds          real             CHECK (seconds >= 0),
    peak_mb          real             CHECK (peak_mb >= 0),
    checked_at       timestamptz,
    confirmed_at     timestamptz,
    requested_at     timestamptz      NOT NULL DEFAULT now(),
    updated_at       timestamptz      NOT NULL DEFAULT now(),
    CHECK ((status = 'running') = (worker IS NOT NULL AND lease_until IS NOT NULL AND claim IS NOT NULL)),
    CHECK (status <> 'failed' OR reason IS NOT NULL),
    CHECK (status <> 'done' OR (outcome IS NOT NULL AND format IS NOT NULL AND checked_at IS NOT NULL)),
    CHECK ((outcome IS NULL) = (check_reason IS NULL)),
    CHECK (outcome IS NULL OR (outcome = 'passed') = (check_reason = 'ok')),
    CHECK ((boundary_set IS NULL) = (boundary_stand IS NULL)),
    CHECK (outcome IS DISTINCT FROM 'passed' OR (boundary_set IS NOT NULL AND regions IS NOT NULL
                                                 AND west IS NOT NULL AND south IS NOT NULL AND east IS NOT NULL
                                                 AND north IS NOT NULL)),
    CHECK (south <= north)
);

-- The worker claims the oldest request first; the upkeep finds the files to extend or let expire.
CREATE INDEX earthx_table_import_queued_idx ON public.earthx_table_import (requested_at) WHERE status = 'queued';
CREATE INDEX earthx_table_import_done_idx ON public.earthx_table_import (checked_at) WHERE status = 'done';
