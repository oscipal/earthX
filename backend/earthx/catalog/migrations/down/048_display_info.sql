-- The way back of `048_display_info.sql` (A13a): the columns and the row in the bookkeeping go, so that the next
-- `catalog-load` applies the migration again and the step asks every block anew. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder.
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_info;
ALTER TABLE public.earthx_listed_display DROP COLUMN info_state;
ALTER TABLE public.earthx_listed_display DROP COLUMN info_checked_at;
ALTER TABLE public.earthx_listed_display DROP COLUMN info_format;
ALTER TABLE public.earthx_listed_display DROP COLUMN info_layers;
ALTER TABLE public.earthx_listed_display DROP COLUMN info_endpoint;
DELETE FROM public.earthx_migrations WHERE version = '048';
