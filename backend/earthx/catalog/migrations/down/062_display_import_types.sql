-- The way back of `062_display_import_types.sql` (docs/plans/anzeige/a24-typwahl-wfs.md §10.7): the labels of the types
-- go, the imports stay. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
ALTER TABLE public.earthx_display_import DROP COLUMN types;
DELETE FROM public.earthx_migrations WHERE version = '062';
