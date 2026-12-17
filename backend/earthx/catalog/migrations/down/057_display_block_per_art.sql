-- The way back of `057_display_block_per_art.sql` (A23, adr/0039 §19; rule of A1 F3): the columns, keys and trigger it
-- adds go, and the row in the bookkeeping, so that the next `catalog-load` applies the migration again. Nothing else
-- changes and no block or check is lost. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads
-- this folder. Not possible after `A23b`, which gives an entry a block per art: its way back comes first.
DROP TRIGGER earthx_display_check_art ON public.earthx_display_check;
DROP FUNCTION public.earthx_display_check_art();
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_dataset_art_key;
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_art;
ALTER TABLE public.earthx_display_check DROP COLUMN art;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_dataset_art_key;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_art;
ALTER TABLE public.earthx_listed_display DROP COLUMN art;
DELETE FROM public.earthx_migrations WHERE version = '057';
