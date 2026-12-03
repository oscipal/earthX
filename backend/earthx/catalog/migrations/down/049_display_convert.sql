-- The way back of `049_display_convert.sql` (docs/plans/anzeige/a14-raster-dateien.md §5.3; rule of A1 F3): the table
-- and its row in the bookkeeping go, so that the next `catalog-load` applies the migration again. Run by hand in one
-- transaction, e.g. `psql -1 -f`; the runner never reads this folder. The raster jobs are lost; the copies under
-- `display/` stay until the bucket rule takes them, and the next run of the display step asks again.
DROP TABLE public.earthx_display_convert;
DELETE FROM public.earthx_migrations WHERE version = '049';
