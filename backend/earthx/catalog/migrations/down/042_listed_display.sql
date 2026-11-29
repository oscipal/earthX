-- The way back of `042_listed_display.sql` (docs/plans/anzeige/a1-stufe-anzeige.md §3, F3): the table and its row in the
-- bookkeeping go, so that the next `catalog-load` applies the migration again. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder. Every display block is lost; A2 builds them anew.
DROP TABLE public.earthx_listed_display;
DELETE FROM public.earthx_migrations WHERE version = '042';
