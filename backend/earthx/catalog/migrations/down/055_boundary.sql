-- The way back of `055_boundary.sql` (A21a; rule of A1 F3): both tables and the row in the bookkeeping go, so that the
-- next `catalog-load` applies the migration again and writes the sets anew. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder. The files under `reference/boundaries/` stay; the next build of a
-- set writes them again.
DROP TABLE public.earthx_boundary_key;
DROP TABLE public.earthx_boundary_set;
DELETE FROM public.earthx_migrations WHERE version = '055';
