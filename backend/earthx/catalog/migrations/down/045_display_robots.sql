-- The way back of `045_display_robots.sql` (A3b F17; rule of A1 F3): the table and its row in the bookkeeping go, so
-- that the next `catalog-load` applies the migration again. Run by hand in one transaction, e.g. `psql -1 -f`; the
-- runner never reads this folder. What was remembered is lost; the next run reads each robots.txt anew.
DROP TABLE public.earthx_display_robots;
DELETE FROM public.earthx_migrations WHERE version = '045';
