-- The way back of `047_display_search_area.sql` (A12e): the two columns and the row in the bookkeeping go, so that the next
-- `catalog-load` applies the migration again and works out every area anew. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder.
ALTER TABLE public.earthx_listed_display DROP COLUMN search_note;
ALTER TABLE public.earthx_listed_display DROP COLUMN search_area;
DELETE FROM public.earthx_migrations WHERE version = '047';
