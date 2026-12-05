-- What a raster display block shows (A14; docs/plans/anzeige/a14-raster-dateien.md §5.3, §7.1, §8).
--
-- One row per raster block of `earthx_listed_display`, written when the step takes a passed job into the block, for the
-- `version` of the block it belongs to. `mode`: read where it lies (`direct`) or from the copy (`convert`). `format` is
-- the format by the file's first bytes (`cog`, `geotiff`, `jpeg2000`, `asciigrid`, `img`; `netcdf`, `hdf5` with A14c),
-- never the format field of the source; the badge of the search (F9) is made from it. The values of the standard look
-- (adr/0041): `look` (`colormap` of the file, `rgb` of three or four bands `uint8`, `classes` of at most 64 whole
-- values, `grey` stretched from `rescale_min` to `rescale_max`, the 2nd to 98th percentile), the bands, the data type,
-- nodata, `value_scale` and `value_offset` (applied before the stretch), the unit where the file names one; the table
-- of a `colormap` (index to RGBA) and the values of `classes`, so that a direct block, which has no `look.json`, keeps
-- them too (§5.3 `has_colormap`). A NetCDF block
-- names its `variable`, the `time_index` shown and the number of `time_steps` (F6, F7).
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/050_display_raster.sql`.
CREATE TABLE public.earthx_display_raster (
    dataset_id       text             COLLATE "C" PRIMARY KEY
                                      REFERENCES public.earthx_listed_display (dataset_id) ON DELETE CASCADE,
    version          text             NOT NULL CHECK (version ~ '^[a-z0-9]{4,64}$'),
    mode             text             NOT NULL CHECK (mode IN ('direct', 'convert')),
    format           text             NOT NULL CHECK (format ~ '^[a-z0-9_]{2,32}$'),
    bands            smallint         NOT NULL CHECK (bands BETWEEN 1 AND 16),
    data_type        text             NOT NULL CHECK (data_type ~ '^[a-z0-9]{2,16}$'),
    nodata           double precision,
    value_scale      double precision,
    value_offset     double precision,
    unit             text             CHECK (unit <> '' AND length(unit) <= 64),
    look             text             NOT NULL CHECK (look IN ('colormap', 'rgb', 'classes', 'grey')),
    rescale_min      double precision,
    rescale_max      double precision,
    colormap         jsonb            CHECK (jsonb_typeof(colormap) = 'object'),
    classes          integer[]        CHECK (cardinality(classes) BETWEEN 1 AND 64),
    variable         text             CHECK (variable <> '' AND length(variable) <= 256),
    time_index       integer          CHECK (time_index >= 0),
    time_steps       integer          CHECK (time_steps >= 1),
    CHECK ((rescale_min IS NULL) = (rescale_max IS NULL)),
    CHECK (rescale_min <= rescale_max),
    CHECK (look <> 'grey' OR rescale_min IS NOT NULL),
    CHECK ((look = 'colormap') = (colormap IS NOT NULL)),
    CHECK ((look = 'classes') = (classes IS NOT NULL)),
    CHECK ((variable IS NULL) = (time_index IS NULL)),
    CHECK (time_steps IS NULL OR time_index < time_steps)
);
