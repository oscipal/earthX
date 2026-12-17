-- The way back of `054_display_block_per_art.sql` (A23, adr/0039 §19; rule of A1 F3): the keys are `dataset_id` again,
-- and the row in the bookkeeping goes, so that the next `catalog-load` applies the migration again. Run by hand in one
-- transaction, e.g. `psql -1 -f`, after the images of A23 are gone; the runner never reads this folder.
--
-- An entry with two blocks keeps one: a visible block that is no WMS first (the WMS is off the surface, adr/0039 §17),
-- then a visible one, then any; between equals the first of the arts in the order `map`, `raster`, `table`, `vector`.
-- The other block is lost; its row in `earthx_display_raster` goes with it, its vector
-- import row stays and its files run out with their 30 days. Of the checks only those of the kept block remain, and
-- of an entry without a block the latest. The next harvest run builds the lost blocks again, one for each art.
DELETE FROM public.earthx_listed_display d
USING public.earthx_listed_display o
WHERE d.dataset_id = o.dataset_id AND d.art <> o.art
  AND (CASE WHEN o.state = 'display_visible' AND o.kind <> 'map_wms' THEN 0 WHEN o.state = 'display_visible' THEN 1
            ELSE 2 END, o.art)
    < (CASE WHEN d.state = 'display_visible' AND d.kind <> 'map_wms' THEN 0 WHEN d.state = 'display_visible' THEN 1
            ELSE 2 END, d.art);

DELETE FROM public.earthx_display_check c
USING public.earthx_listed_display d
WHERE c.dataset_id = d.dataset_id AND c.art <> d.art;

DELETE FROM public.earthx_display_check c
USING public.earthx_display_check o
WHERE c.dataset_id = o.dataset_id AND c.art <> o.art AND (c.checked_at, c.art) < (o.checked_at, o.art);

ALTER TABLE public.earthx_display_raster DROP CONSTRAINT earthx_display_raster_block_fkey;
ALTER TABLE public.earthx_display_raster DROP COLUMN art;

ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey;
ALTER TABLE public.earthx_display_check ADD PRIMARY KEY (dataset_id);
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_art;
ALTER TABLE public.earthx_display_check DROP COLUMN art;

ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_pkey;
ALTER TABLE public.earthx_listed_display ADD PRIMARY KEY (dataset_id);
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_art;
ALTER TABLE public.earthx_listed_display DROP COLUMN art;

ALTER TABLE public.earthx_display_raster
    ADD CONSTRAINT earthx_display_raster_dataset_id_fkey FOREIGN KEY (dataset_id)
    REFERENCES public.earthx_listed_display (dataset_id) ON DELETE CASCADE;
DELETE FROM public.earthx_migrations WHERE version = '054';
