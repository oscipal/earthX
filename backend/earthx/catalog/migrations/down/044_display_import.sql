-- The way back of `044_display_import.sql` (docs/plans/anzeige/a4-vektor.md §3.2; rule of A1 F3): the table and its row in
-- the bookkeeping go, so that the next `catalog-load` applies the migration again. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder. The requests are lost; the files under `display/` stay until the
-- bucket rule takes them, and the next run of the display step asks again.
DROP TABLE public.earthx_display_import;
DELETE FROM public.earthx_migrations WHERE version = '044';
