-- The art of a display block and of its check (A23, adr/0039 §19; Otto, 17.12.2026, A4b F12 = 2; F4 = 1: only additive).
--
-- An entry may have one block per `art` (`map` for `map_wms`, `map_wmts` and `map_ogcapi`, `vector`, `raster`, later
-- `table`): an entry with a map service and a feature service gets its vector as a second block. This migration only
-- adds what the images of A23 need to say so; the old keys stay, so an image without it runs on the new schema (rule
-- "runs backwards", `README.md`). Until `A23b` takes the old keys away (a PR of its own, once every image, `harvest`
-- included, is built again) an entry still has one block and one check, and the code knows it
-- (`display_checks.keys_are_wide`).
--
-- * `earthx_listed_display`: the generated column `art` (from `kind`; it cannot be written) and a unique key
--   `(dataset_id, art)` next to the primary key `dataset_id`.
-- * `earthx_display_check`: the column `art`, worked out for every row (the art of its block where it has one, else
--   the first part of its profile, which is named `<art>-<form>`), a unique key `(dataset_id, art)` next to the primary
--   key, and a trigger that fills `art` (as the backfill: the block's, else the profile's) where an old image writes
--   a row without it or changes the profile of a row. `A23b` takes the trigger away with the old keys.
--
-- No row is removed or rewritten except `earthx_display_check.art`. The way back is `down/057_display_block_per_art.sql`.
ALTER TABLE public.earthx_listed_display
    ADD COLUMN art text GENERATED ALWAYS AS (split_part(kind, '_', 1)) STORED;
ALTER TABLE public.earthx_listed_display
    ADD CONSTRAINT earthx_listed_display_art CHECK (art IN ('map', 'vector', 'raster', 'table'));
ALTER TABLE public.earthx_listed_display
    ADD CONSTRAINT earthx_listed_display_dataset_art_key UNIQUE (dataset_id, art);

ALTER TABLE public.earthx_display_check ADD COLUMN art text;
UPDATE public.earthx_display_check c
SET art = coalesce(
    (SELECT d.art FROM public.earthx_listed_display d WHERE d.dataset_id = c.dataset_id),
    CASE split_part(c.profile, '-', 1) WHEN 'vector' THEN 'vector' WHEN 'raster' THEN 'raster' ELSE 'map' END);
ALTER TABLE public.earthx_display_check ALTER COLUMN art SET NOT NULL;
ALTER TABLE public.earthx_display_check
    ADD CONSTRAINT earthx_display_check_art CHECK (art IN ('map', 'vector', 'raster', 'table'));
ALTER TABLE public.earthx_display_check
    ADD CONSTRAINT earthx_display_check_dataset_art_key UNIQUE (dataset_id, art);

CREATE OR REPLACE FUNCTION public.earthx_display_check_art() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (TG_OP = 'INSERT' AND NEW.art IS NULL)
       OR (TG_OP = 'UPDATE' AND NEW.profile IS DISTINCT FROM OLD.profile AND NEW.art IS NOT DISTINCT FROM OLD.art) THEN
        -- As the backfill above: the art of the block of the entry (until A23b it has one), else the one of the profile.
        NEW.art := coalesce(
            (SELECT d.art FROM public.earthx_listed_display d WHERE d.dataset_id = NEW.dataset_id),
            CASE split_part(NEW.profile, '-', 1) WHEN 'vector' THEN 'vector' WHEN 'raster' THEN 'raster' ELSE 'map' END);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER earthx_display_check_art BEFORE INSERT OR UPDATE ON public.earthx_display_check
    FOR EACH ROW EXECUTE FUNCTION public.earthx_display_check_art();
