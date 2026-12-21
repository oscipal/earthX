-- Points, lines and areas in one vector block (A24b PR 2; docs/plans/anzeige/a24-typwahl-wfs.md §10.12, F13 = 1).
--
-- An import whose source holds more than one kind of geometry (a block of all types of a WFS, or one service or file)
-- ends with the geometry `mixed`: one layer of tiles, which the frontend draws as circles, lines and fills, each for its
-- own kind. Additive: an image without this migration never writes `mixed`; run it before the image that does. The way
-- back is `down/063_display_import_mixed.sql`.
ALTER TABLE public.earthx_display_import DROP CONSTRAINT earthx_display_import_geometry_check;
ALTER TABLE public.earthx_display_import
    ADD CONSTRAINT earthx_display_import_geometry_check CHECK (geometry IN ('point', 'line', 'polygon', 'mixed'));
