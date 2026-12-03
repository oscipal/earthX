-- The way back of `050_display_raster.sql` (docs/plans/anzeige/a14-raster-dateien.md §5.3; rule of A1 F3): the table and
-- its row in the bookkeeping go. Run by hand in one transaction, e.g. `psql -1 -f`, before the way back of 042; the
-- runner never reads this folder. The looks of the raster blocks are lost; the next passed job writes them again.
DROP TABLE public.earthx_display_raster;
DELETE FROM public.earthx_migrations WHERE version = '050';
