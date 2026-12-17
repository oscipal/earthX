-- The way back of `058_display_keys_per_art.sql` (A23b, adr/0039 §19.5; rule of A1 F3; plan F3): the keys of `057` stand
-- again (primary key `dataset_id`, unique key `(dataset_id, art)`, the trigger that fills the art of a check) and the
-- row in the bookkeeping goes, so that the next `catalog-load` applies the migration again. An entry holds one block and
-- one check there, so an entry with two blocks keeps one and loses the other with its check:
--   * the block that stays is a visible one that is not a map service (WMS), else a visible one, else the first of
--     the arts `map`, `raster`, `table`, `vector`; of two visible blocks that are not a WMS the data stay before the
--     image (`vector`, `raster`, `table`, `map`, as A23 F2; Otto, 17.12.2026, F5);
--   * the check that stays is the one of that block, else (an entry without a block) the latest.
-- The next harvest builds the second block again; its files in the object store expire after 30 days. A look of the raster
-- block goes with its block. The images go back to the state of A23 first: the code of A23b has no branch for the single
-- key and would fail on a second block. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
DELETE FROM public.earthx_listed_display d USING (
    SELECT dataset_id, art, row_number() OVER (
        PARTITION BY dataset_id
        ORDER BY (state = 'display_visible' AND kind <> 'map_wms') DESC, (state = 'display_visible') DESC,
                 CASE WHEN state = 'display_visible' AND kind <> 'map_wms'
                      THEN array_position(ARRAY['vector', 'raster', 'table', 'map'], art)
                      ELSE array_position(ARRAY['map', 'raster', 'table', 'vector'], art) END) AS place
    FROM public.earthx_listed_display
) ranked
WHERE d.dataset_id = ranked.dataset_id AND d.art = ranked.art AND ranked.place > 1;

DELETE FROM public.earthx_display_check c USING (
    SELECT k.dataset_id, k.art, row_number() OVER (
        PARTITION BY k.dataset_id
        ORDER BY (d.dataset_id IS NOT NULL) DESC, k.checked_at DESC NULLS LAST,
                 array_position(ARRAY['map', 'raster', 'table', 'vector'], k.art)) AS place
    FROM public.earthx_display_check k
    LEFT JOIN public.earthx_listed_display d ON d.dataset_id = k.dataset_id AND d.art = k.art
) ranked
WHERE c.dataset_id = ranked.dataset_id AND c.art = ranked.art AND ranked.place > 1;

ALTER TABLE public.earthx_display_raster DROP CONSTRAINT earthx_display_raster_block_fkey;
ALTER TABLE public.earthx_display_raster DROP COLUMN art;

ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_pkey;
ALTER TABLE public.earthx_listed_display ADD PRIMARY KEY (dataset_id);
ALTER TABLE public.earthx_listed_display ALTER COLUMN art DROP NOT NULL;
ALTER TABLE public.earthx_listed_display
    ADD CONSTRAINT earthx_listed_display_dataset_art_key UNIQUE (dataset_id, art);

ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey;
ALTER TABLE public.earthx_display_check ADD PRIMARY KEY (dataset_id);
ALTER TABLE public.earthx_display_check
    ADD CONSTRAINT earthx_display_check_dataset_art_key UNIQUE (dataset_id, art);

ALTER TABLE public.earthx_display_raster
    ADD CONSTRAINT earthx_display_raster_dataset_id_fkey FOREIGN KEY (dataset_id)
    REFERENCES public.earthx_listed_display (dataset_id) ON DELETE CASCADE;

CREATE OR REPLACE FUNCTION public.earthx_display_check_art() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (TG_OP = 'INSERT' AND NEW.art IS NULL)
       OR (TG_OP = 'UPDATE' AND NEW.profile IS DISTINCT FROM OLD.profile AND NEW.art IS NOT DISTINCT FROM OLD.art) THEN
        -- As the backfill of 057: the art of the block of the entry (until A23b it has one), else the one of the profile.
        NEW.art := coalesce(
            (SELECT d.art FROM public.earthx_listed_display d WHERE d.dataset_id = NEW.dataset_id),
            CASE split_part(NEW.profile, '-', 1) WHEN 'vector' THEN 'vector' WHEN 'raster' THEN 'raster' ELSE 'map' END);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER earthx_display_check_art BEFORE INSERT OR UPDATE ON public.earthx_display_check
    FOR EACH ROW EXECUTE FUNCTION public.earthx_display_check_art();

DELETE FROM public.earthx_migrations WHERE version = '058';
