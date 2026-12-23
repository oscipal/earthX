-- The layout print of a table that failed for its layout, and the reading recipe tried on it (A28;
-- docs/plans/anzeige/a28-leserezepte.md §2, §6, F4 = 1, Otto 23.12.2026).
--
-- * `layout_print`: the readable print of the layout (`earthx.processing.table_print`, version `v1`), written by the
--   worker for an import that ended with a layout code (`no_region_key`, `layout_unknown`, `key_breakdown`,
--   `extra_dimension`, `key_duplicate`, `too_few_areas`, `keys_unmatched`), whether the reader (`failed`) or the match
--   (`done`, outcome `failed`) refused it. The export `a28-export` groups the failed imports by it and fetches one
--   example per group; `catalog-load` asks again for the imports of a print that has a recipe. It holds the normal form
--   of head cells and the kinds of the body's columns, no value of the body, no address and no key.
-- * `recipe`: the recipe tried or used, as `<name>@<revision>` of `backend/catalog/table_recipes.yaml` (A28 PR 2); empty
--   until then.
--
-- Additive: an image without this migration runs on the new schema (it never writes either column). The way back is
-- `down/066_table_print.sql`.
ALTER TABLE public.earthx_table_import
    ADD COLUMN layout_print text CHECK (length(layout_print) BETWEEN 1 AND 4096),
    ADD COLUMN recipe text CHECK (recipe ~ '^[a-z0-9-]{3,48}@[0-9]{1,4}$');
