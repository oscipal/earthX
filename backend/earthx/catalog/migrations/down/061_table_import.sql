-- The way back of `061_table_import.sql` (A21c; rule of A1 F3): the table of the imports, the columns of the block and
-- the row in the bookkeeping go, so that the next `catalog-load` applies the migration again. The table blocks go first,
-- because the old check of `kind` does not know them; the next harvest run probes their entries again. Their files under
-- `display/` run out by their term. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this
-- folder.
DROP TABLE public.earthx_table_import;
DELETE FROM public.earthx_display_check WHERE art = 'table';
DELETE FROM public.earthx_listed_display WHERE kind = 'table';
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_table_shown;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_boundary_kind;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_boundary;
ALTER TABLE public.earthx_listed_display DROP COLUMN boundary_stand;
ALTER TABLE public.earthx_listed_display DROP COLUMN boundary_set;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_kind_check;
ALTER TABLE public.earthx_listed_display ADD CONSTRAINT earthx_listed_display_kind_check
    CHECK (kind IN ('map_wms', 'map_wmts', 'map_ogcapi', 'vector', 'raster'));
DELETE FROM public.earthx_migrations WHERE version = '061';
