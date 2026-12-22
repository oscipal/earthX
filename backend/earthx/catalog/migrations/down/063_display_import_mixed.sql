-- The way back of `063_display_import_mixed.sql` (docs/plans/anzeige/a24-typwahl-wfs.md §10.12): the imports of geometry
-- `mixed` go, since the old check does not know it; the step requests them again where an image can import them. Run by
-- hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
DELETE FROM public.earthx_display_import WHERE geometry = 'mixed';
ALTER TABLE public.earthx_display_import DROP CONSTRAINT earthx_display_import_geometry_check;
ALTER TABLE public.earthx_display_import
    ADD CONSTRAINT earthx_display_import_geometry_check CHECK (geometry IN ('point', 'line', 'polygon'));
DELETE FROM public.earthx_migrations WHERE version = '063';
