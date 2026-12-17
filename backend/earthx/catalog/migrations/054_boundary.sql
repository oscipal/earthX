-- The boundary sets of the statistics map (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §4.2).
--
-- `earthx_boundary_set`: one row per set and stand, the derived copy of `backend/catalog/boundaries.yaml` that
-- `catalog-load` writes (country, level, file, hash, layer and fields, licence, attribution and the words it links)
-- together with the state of its build. The worker builds a `pending` row: it fetches the file through `gateway`,
-- checks its SHA-256, writes tiles and keys to `reference/boundaries/<set_id>/<stand>/` and closes the row as `built`
-- with its numbers, or as `failed` with a code (`reason`). `sha256` is the hash in Git, `built_sha256` the hash of the
-- file the build read; without a hash in Git (question F13 of the plan) the first build reports it (`pinned`). `source`
-- is read by the worker and never logged (B8). `written_at` is the generation of the row: set when `catalog-load`
-- inserts it, also when it writes a changed set anew; the build closes only the row of the generation it read, so a
-- build that ran while its set changed writes nothing.
-- `earthx_boundary_key`: per built set and stand its keys with name, area (EPSG:3035, km²), extent and a point for a
-- label (plan §4.2): the table check matches keys here without the object store, the search sets the area of a block
-- from them. No geometry lies in Postgres.
--
-- Additive: nothing of an earlier migration changes. The way back is `down/054_boundary.sql`.
CREATE TABLE public.earthx_boundary_set (
    set_id             text             COLLATE "C" NOT NULL CHECK (set_id ~ '^[a-z]{2}-[a-z_]{2,32}$'),
    stand              date             NOT NULL,
    source_id          text             NOT NULL CHECK (source_id ~ '^[a-z]{2}-[a-z0-9]{2,30}$'),
    country            text             NOT NULL CHECK (country IN ('DE', 'CH')),
    level              text             NOT NULL CHECK (level ~ '^[a-z_]{2,32}$'),
    source             text             NOT NULL CHECK (source ~ '^https://[^/?#\s@]+([/?#]|$)'),
    sha256             text             CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    member             text             CHECK (member ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.gpkg$'),
    layer              text             NOT NULL CHECK (layer ~ '^[A-Za-z_][A-Za-z0-9_]{0,63}$'),
    key_field          text             NOT NULL CHECK (key_field ~ '^[A-Za-z_][A-Za-z0-9_]{0,63}$'),
    name_field         text             NOT NULL CHECK (name_field ~ '^[A-Za-z_][A-Za-z0-9_]{0,63}$'),
    key_form           text             NOT NULL CHECK (key_form IN ('ars', 'bfs')),
    where_equal        jsonb            NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(where_equal) = 'object'),
    area_km2           double precision NOT NULL CHECK (area_km2 > 0),
    licence_ref        text             NOT NULL CHECK (licence_ref <> ''),
    attribution        text             NOT NULL CHECK (attribution <> ''),
    attribution_links  jsonb            NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(attribution_links) = 'object'),
    status             text             NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'built', 'failed')),
    reason             text             CHECK (reason ~ '^[a-z0-9_]{2,40}$'),
    built_sha256       text             CHECK (built_sha256 ~ '^[0-9a-f]{64}$'),
    pinned             boolean,
    areas              integer          CHECK (areas > 0),
    area_sum_km2       double precision CHECK (area_sum_km2 > 0),
    tiles              integer          CHECK (tiles > 0),
    tiles_bytes        bigint           CHECK (tiles_bytes > 0),
    largest_tile_bytes integer          CHECK (largest_tile_bytes > 0),
    west               double precision CHECK (west BETWEEN -180 AND 180),
    south              double precision CHECK (south BETWEEN -90 AND 90),
    east               double precision CHECK (east BETWEEN -180 AND 180),
    north              double precision CHECK (north BETWEEN -90 AND 90),
    min_zoom           smallint         CHECK (min_zoom BETWEEN 0 AND 24),
    max_zoom           smallint         CHECK (max_zoom BETWEEN 0 AND 24),
    built_at           timestamptz,
    written_at         timestamptz      NOT NULL DEFAULT clock_timestamp(),
    updated_at         timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (set_id, stand),
    CHECK (status <> 'failed' OR reason IS NOT NULL),
    CHECK (status <> 'built' OR (reason IS NULL AND built_sha256 IS NOT NULL AND pinned IS NOT NULL
                                 AND areas IS NOT NULL AND area_sum_km2 IS NOT NULL AND tiles IS NOT NULL
                                 AND tiles_bytes IS NOT NULL AND largest_tile_bytes IS NOT NULL
                                 AND west IS NOT NULL AND south IS NOT NULL AND east IS NOT NULL
                                 AND north IS NOT NULL AND min_zoom IS NOT NULL AND max_zoom IS NOT NULL
                                 AND built_at IS NOT NULL)),
    CHECK (status <> 'built' OR sha256 IS NULL OR sha256 = built_sha256),
    CHECK (south <= north),
    CHECK (west <= east),
    CHECK (min_zoom <= max_zoom),
    CHECK (set_id = lower(country) || '-' || level)
);

CREATE TABLE public.earthx_boundary_key (
    set_id     text             COLLATE "C" NOT NULL,
    stand      date             NOT NULL,
    key        text             COLLATE "C" NOT NULL CHECK (key ~ '^(\d{12}|CH-[1-9]\d{0,3})$'),
    name       text             NOT NULL,
    area_km2   double precision NOT NULL CHECK (area_km2 >= 0),
    west       double precision NOT NULL CHECK (west BETWEEN -180 AND 180),
    south      double precision NOT NULL CHECK (south BETWEEN -90 AND 90),
    east       double precision NOT NULL CHECK (east BETWEEN -180 AND 180),
    north      double precision NOT NULL CHECK (north BETWEEN -90 AND 90),
    label_lon  double precision NOT NULL CHECK (label_lon BETWEEN -180 AND 180),
    label_lat  double precision NOT NULL CHECK (label_lat BETWEEN -90 AND 90),
    PRIMARY KEY (set_id, stand, key),
    FOREIGN KEY (set_id, stand) REFERENCES public.earthx_boundary_set (set_id, stand) ON DELETE CASCADE,
    CHECK (south <= north),
    CHECK (west <= east)
);
