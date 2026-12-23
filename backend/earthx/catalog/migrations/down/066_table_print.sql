-- The way back of `066_table_print.sql` (docs/plans/anzeige/a28-leserezepte.md §6): the layout prints and the recipes
-- tried go; the imports themselves stay. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this
-- folder.
ALTER TABLE public.earthx_table_import
    DROP COLUMN recipe,
    DROP COLUMN layout_print;
DELETE FROM public.earthx_migrations WHERE version = '066';
