-- The raster jobs of the display way (A14; docs/plans/anzeige/a14-raster-dateien.md §5.3, adr/0039 §6.2).
--
-- One row per listed entry, the latest version of its raster file. The step `harvest-display` writes a request (`queued`)
-- after the probe of a raster file; the worker claims it (`running`, with a lease like a vector import), reads the file
-- through `gateway` and closes the row as `done` with the result of its own check of the values (`outcome`,
-- `check_reason`; the deeper check `deep_outcome`, `deep_reason`), or as `failed` with the code of an abort rule
-- (`reason`). `mode` is the way the probe chose: `direct` (a COG or a tiled GeoTIFF with overviews from a server that
-- answers ranges: nothing is written to the store) or `convert` (a lossless COG under `display/{dataset_id}/{version}/`).
-- `expired`: the copy ran out because the source was not confirmed within 30 days. `variable` and `time_index` name the
-- one step of a NetCDF/HDF5 file (A14c), together or not at all. The table is the seam between `discovery` and `jobs`,
-- as `earthx_display_import` (044), whose checks on `done` ask for vector fields: hence a table of its own.
--
-- `source` is the checked address of the file; it is never logged or handed to a browser (B8). `source_bytes` is its
-- size as the probe's `HEAD` named it (the worker writes the size it read): the worker takes the smallest first, those
-- without a size last (F13, Otto 03.12.2026). The data bounds (`west` … `north`, EPSG:4326) and zoom levels are what the
-- block takes over when the step accepts the job; `look` holds the values of its display that the step writes into
-- `earthx_display_raster` (050) with it: bands, data type, nodata, scale, unit, look, stretch, colour table, classes.
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/049_display_convert.sql`.
CREATE TABLE public.earthx_display_convert (
    dataset_id       text             COLLATE "C" PRIMARY KEY
                                      REFERENCES public.earthx_listed_entry (dataset_id) ON DELETE CASCADE,
    profile          text             NOT NULL CHECK (profile ~ '^[a-z][a-z0-9-]{1,31}$'),
    version          text             NOT NULL CHECK (version ~ '^[a-z0-9]{4,64}$'),
    source           text             NOT NULL CHECK (source ~ '^https://[^/?#\s@]+([/?#]|$)'),
    host             text             NOT NULL CHECK (host <> ''),
    mode             text             NOT NULL CHECK (mode IN ('direct', 'convert')),
    format           text             NOT NULL CHECK (format ~ '^[a-z0-9_]{2,32}$'),
    variable         text             CHECK (variable <> '' AND length(variable) <= 256),
    time_index       integer          CHECK (time_index >= 0),
    status           text             NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'expired')),
    attempts         smallint         NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim            uuid,
    worker           text,
    lease_until      timestamptz,
    reason           text             CHECK (reason ~ '^[a-z0-9_]{2,40}$'),
    detail           text[]           CHECK (cardinality(detail) <= 16),
    outcome          text             CHECK (outcome IN ('passed', 'failed')),
    check_reason     text             CHECK (check_reason ~ '^[a-z0-9_]{2,40}$'),
    deep_outcome     text             CHECK (deep_outcome IN ('passed', 'failed')),
    deep_reason      text             CHECK (deep_reason ~ '^[a-z0-9_]{2,40}$'),
    source_bytes     bigint           CHECK (source_bytes >= 0),
    seconds          real             CHECK (seconds >= 0),
    peak_mb          real             CHECK (peak_mb >= 0),
    west             double precision CHECK (west BETWEEN -180 AND 180),
    south            double precision CHECK (south BETWEEN -90 AND 90),
    east             double precision CHECK (east BETWEEN -180 AND 180),
    north            double precision CHECK (north BETWEEN -90 AND 90),
    min_zoom         smallint         CHECK (min_zoom BETWEEN 0 AND 24),
    max_zoom         smallint         CHECK (max_zoom BETWEEN 0 AND 24),
    look             jsonb            CHECK (jsonb_typeof(look) = 'object'),
    checked_at       timestamptz,
    confirmed_at     timestamptz,
    requested_at     timestamptz      NOT NULL DEFAULT now(),
    updated_at       timestamptz      NOT NULL DEFAULT now(),
    CHECK ((status = 'running') = (worker IS NOT NULL AND lease_until IS NOT NULL AND claim IS NOT NULL)),
    CHECK (status <> 'failed' OR reason IS NOT NULL),
    CHECK (status <> 'done' OR (outcome IS NOT NULL AND west IS NOT NULL AND south IS NOT NULL AND east IS NOT NULL
                                AND north IS NOT NULL AND min_zoom IS NOT NULL AND max_zoom IS NOT NULL
                                AND checked_at IS NOT NULL)),
    CHECK ((outcome IS NULL) = (check_reason IS NULL)),
    CHECK (outcome IS NULL OR (outcome = 'passed') = (check_reason = 'ok')),
    CHECK (outcome IS DISTINCT FROM 'passed' OR look IS NOT NULL),
    CHECK ((deep_outcome IS NULL) = (deep_reason IS NULL)),
    CHECK (deep_outcome IS NULL OR (deep_outcome = 'passed') = (deep_reason = 'ok')),
    CHECK ((variable IS NULL) = (time_index IS NULL)),
    CHECK (south <= north),
    CHECK (min_zoom <= max_zoom)
);

-- The worker claims the smallest file first and one without a size last (F13); the upkeep finds the copies to extend or
-- let expire.
CREATE INDEX earthx_display_convert_queued_idx ON public.earthx_display_convert (source_bytes NULLS LAST, requested_at)
    WHERE status = 'queued';
CREATE INDEX earthx_display_convert_done_idx ON public.earthx_display_convert (checked_at) WHERE status = 'done';
