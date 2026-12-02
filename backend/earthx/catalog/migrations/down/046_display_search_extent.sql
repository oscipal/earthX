-- The way back of `046_display_search_extent.sql` (A12a): the index, the column and the row in the bookkeeping go, so that
-- the next `catalog-load` applies the migration again and writes the column anew. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder.
DROP INDEX public.earthx_listed_display_search_extent_idx;
ALTER TABLE public.earthx_listed_display DROP COLUMN search_extent;
DELETE FROM public.earthx_migrations WHERE version = '046';
