-- One display block per art of an entry (A23, adr/0039 §19; Otto, 17.12.2026, A4b F12 = 2).
--
-- Until now an entry had at most one block (`earthx_listed_display`, key `dataset_id`) and one result of the check
-- (`earthx_display_check`, key `dataset_id`), so an entry with a map service and a feature service never got its vector.
-- Now an entry may have one block per `art`: `map` (`map_wms`, `map_wmts`, `map_ogcapi`), `vector`, `raster` and,
-- later, `table`. The map kinds are the ways to one image of the source, so they share the art `map`: an entry has one
-- of them, never two. `art` of a block follows from its `kind` and cannot be written (a generated column); the check
-- names the art of its profile.
--
-- * `earthx_listed_display`: new generated column `art`; the key is `(dataset_id, art)`. Nothing in a row changes.
-- * `earthx_display_check`: new column `art`, worked out for every existing row (the art of its block where it has one,
--   else the first part of its profile, which is named `<art>-<form>`); the key is `(dataset_id, art)`.
-- * `earthx_display_raster`: its key stays `dataset_id`; the foreign key to the block now names the art, a column that is
--   always `raster`. It is added `NOT VALID`: rows already there are not read again (the migration must not fail on a
--   row of an older state), every new row is checked.
--
-- The vector imports (`earthx_display_import`, 044) and the raster jobs (`earthx_display_convert`, 049) stay as they
-- are: each lives in its own table, so an entry has at most one of each.
--
-- No row is removed or rewritten except `earthx_display_check.art`. The keys get wider, so an image without this
-- migration does not run on the new schema (its `ON CONFLICT (dataset_id)` finds no key): the images and the migration
-- go out together. The way back is `down/054_display_block_per_art.sql`.
ALTER TABLE public.earthx_display_raster DROP CONSTRAINT earthx_display_raster_dataset_id_fkey;

ALTER TABLE public.earthx_listed_display
    ADD COLUMN art text GENERATED ALWAYS AS (split_part(kind, '_', 1)) STORED;
ALTER TABLE public.earthx_listed_display
    ADD CONSTRAINT earthx_listed_display_art CHECK (art IN ('map', 'vector', 'raster', 'table'));
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_pkey;
ALTER TABLE public.earthx_listed_display ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_check ADD COLUMN art text;
UPDATE public.earthx_display_check c
SET art = coalesce(
    (SELECT d.art FROM public.earthx_listed_display d WHERE d.dataset_id = c.dataset_id),
    CASE split_part(c.profile, '-', 1) WHEN 'vector' THEN 'vector' WHEN 'raster' THEN 'raster' ELSE 'map' END);
ALTER TABLE public.earthx_display_check ALTER COLUMN art SET NOT NULL;
ALTER TABLE public.earthx_display_check
    ADD CONSTRAINT earthx_display_check_art CHECK (art IN ('map', 'vector', 'raster', 'table'));
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey;
ALTER TABLE public.earthx_display_check ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_raster ADD COLUMN art text NOT NULL DEFAULT 'raster' CHECK (art = 'raster');
ALTER TABLE public.earthx_display_raster
    ADD CONSTRAINT earthx_display_raster_block_fkey FOREIGN KEY (dataset_id, art)
    REFERENCES public.earthx_listed_display (dataset_id, art) ON DELETE CASCADE NOT VALID;
