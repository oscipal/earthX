-- The keys of the display tables per art (A23b, adr/0039 §19.5; the second step of A23, Otto, 17.12.2026, F4 = 1).
--
-- `057` added the art of a block and of its check next to the old key `dataset_id`, so that an image of before A23 still
-- ran. Every image, `harvest` included, is built again (Otto, 17.12.2026), so the old keys go: an entry may hold a block
-- and a check for each art, `map`, `vector` and `raster`; the run plans one of them each time (A23 F1).
--
-- * `earthx_listed_display` and `earthx_display_check`: the primary key is `(dataset_id, art)`; the unique key `057`
--   added for it and the old key `dataset_id` go.
-- * The trigger `earthx_display_check_art` and its function go: they filled `art` only where an old image wrote a check
--   without it.
-- * `earthx_display_raster` gets `art` (always `raster`) and refers to `(dataset_id, art)`: a look hangs on the raster
--   block, never on a map or vector block of the entry. The reference is `NOT VALID`, so that no old row holds it up;
--   new and changed rows are checked.
--
-- No row is removed or rewritten. An image of before A23 writes with `ON CONFLICT (dataset_id)` and finds no key any more:
-- the images must be built again before this runs. The way back is `down/058_display_keys_per_art.sql`; with a second
-- block on an entry it keeps one (A23 F3).
DROP TRIGGER earthx_display_check_art ON public.earthx_display_check;
DROP FUNCTION public.earthx_display_check_art();

ALTER TABLE public.earthx_display_raster DROP CONSTRAINT earthx_display_raster_dataset_id_fkey;

ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_pkey;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_dataset_art_key;
ALTER TABLE public.earthx_listed_display ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey;
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_dataset_art_key;
ALTER TABLE public.earthx_display_check ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_raster ADD COLUMN art text NOT NULL DEFAULT 'raster' CHECK (art = 'raster');
ALTER TABLE public.earthx_display_raster
    ADD CONSTRAINT earthx_display_raster_block_fkey FOREIGN KEY (dataset_id, art)
    REFERENCES public.earthx_listed_display (dataset_id, art) ON DELETE CASCADE NOT VALID;
