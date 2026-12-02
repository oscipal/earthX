-- The vector imports of the display way (adr/0039 §5.2, §5.3, §8.4; A4, docs/plans/anzeige/a4-vektor.md §3.2).
--
-- One row per listed entry, the latest version of its source. The step `harvest-display` writes a request (`queued`)
-- after the probe of a vector file; the worker claims it (`running`, with a lease like a pyramid build), reads the file
-- through `gateway` (the attempt owns the row by its `claim`), writes FlatGeobuf, PMTiles and the style to `display/{dataset_id}/{version}/` and closes the row as
-- `done` with the result of its own check of the tiles (`outcome`, `check_reason`), or as `failed` with the code of an
-- abort rule (`reason`). `expired`: the files ran out because the source was not confirmed within 30 days. The table is
-- the seam between `discovery` and `jobs`: neither imports the other, as with `earthx_overview_request`.
--
-- `source` is the checked address of the file; it is read by the worker and never logged or handed to a browser (B8).
-- The data bounds (`west` … `north`, EPSG:4326) and zoom levels are what the block takes over when the step accepts the
-- import. `checked_at` is the time the source was read, the `checked-at` of the files; `confirmed_at` the last time the
-- step found the same version at the source, which lets the worker extend the files (adr/0032 §5.3).
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/044_display_import.sql`.
CREATE TABLE public.earthx_display_import (
    dataset_id       text             COLLATE "C" PRIMARY KEY
                                      REFERENCES public.earthx_listed_entry (dataset_id) ON DELETE CASCADE,
    profile          text             NOT NULL CHECK (profile ~ '^[a-z][a-z0-9-]{1,31}$'),
    version          text             NOT NULL CHECK (version ~ '^[a-z0-9]{4,64}$'),
    source           text             NOT NULL CHECK (source ~ '^https://[^/?#\s@]+([/?#]|$)'),
    host             text             NOT NULL CHECK (host <> ''),
    status           text             NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'expired')),
    attempts         smallint         NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim            uuid,
    worker           text,
    lease_until      timestamptz,
    reason           text             CHECK (reason ~ '^[a-z0-9_]{2,40}$'),
    -- What the run counts of a failure (extensions in a ZIP, the media type of a page, the kind of robots rule).
    detail           text[]           CHECK (cardinality(detail) <= 16),
    outcome          text             CHECK (outcome IN ('passed', 'failed')),
    check_reason     text             CHECK (check_reason ~ '^[a-z0-9_]{2,40}$'),
    geometry         text             CHECK (geometry IN ('point', 'line', 'polygon')),
    features         bigint           CHECK (features >= 0),
    source_bytes     bigint           CHECK (source_bytes >= 0),
    columns_dropped  smallint         CHECK (columns_dropped >= 0),
    west             double precision CHECK (west BETWEEN -180 AND 180),
    south            double precision CHECK (south BETWEEN -90 AND 90),
    east             double precision CHECK (east BETWEEN -180 AND 180),
    north            double precision CHECK (north BETWEEN -90 AND 90),
    min_zoom         smallint         CHECK (min_zoom BETWEEN 0 AND 24),
    max_zoom         smallint         CHECK (max_zoom BETWEEN 0 AND 24),
    seconds          real             CHECK (seconds >= 0),
    peak_mb          real             CHECK (peak_mb >= 0),
    checked_at       timestamptz,
    confirmed_at     timestamptz,
    requested_at     timestamptz      NOT NULL DEFAULT now(),
    updated_at       timestamptz      NOT NULL DEFAULT now(),
    CHECK ((status = 'running') = (worker IS NOT NULL AND lease_until IS NOT NULL AND claim IS NOT NULL)),
    CHECK (status <> 'failed' OR reason IS NOT NULL),
    CHECK (status <> 'done' OR (outcome IS NOT NULL AND geometry IS NOT NULL AND features IS NOT NULL
                                AND west IS NOT NULL AND south IS NOT NULL AND east IS NOT NULL
                                AND north IS NOT NULL AND min_zoom IS NOT NULL AND max_zoom IS NOT NULL
                                AND checked_at IS NOT NULL)),
    CHECK ((outcome IS NULL) = (check_reason IS NULL)),
    CHECK (outcome IS NULL OR (outcome = 'passed') = (check_reason = 'ok')),
    CHECK (south <= north),
    CHECK (min_zoom <= max_zoom)
);

-- The worker claims the oldest request first; the upkeep finds the files to extend or let expire.
CREATE INDEX earthx_display_import_queued_idx ON public.earthx_display_import (requested_at) WHERE status = 'queued';
CREATE INDEX earthx_display_import_done_idx ON public.earthx_display_import (checked_at) WHERE status = 'done';
