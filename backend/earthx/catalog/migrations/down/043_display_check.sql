-- The way back of `043_display_check.sql` (docs/plans/anzeige/a2-pruefschritt.md §6.1; rule of A1 F3): the table and its
-- row in the bookkeeping go, so that the next `catalog-load` applies the migration again. Run by hand in one
-- transaction, e.g. `psql -1 -f`; the runner never reads this folder. Every result of the display check is lost; the
-- next run checks anew, and a visible block keeps its state.
DROP TABLE public.earthx_display_check;
DELETE FROM public.earthx_migrations WHERE version = '043';
