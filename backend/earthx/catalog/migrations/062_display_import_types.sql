-- The types of a block of all feature types of a WFS (A24b; docs/plans/anzeige/a24-typwahl-wfs.md §10, §10.7, F12 = 1).
--
-- `types` maps the name of each type in the block's address to the label the worker writes into the column
-- `earthx_type` of each of its features: the title of the type from the capabilities, else its local name. The step
-- writes it with the request of the import, from the probe; the worker reads it with the claim and never logs it (B8).
-- NULL for every import of a file or of a single type. Additive: an image without this migration never reads or writes
-- the column. The way back is `down/062_display_import_types.sql`.
ALTER TABLE public.earthx_display_import
    ADD COLUMN types jsonb CHECK (jsonb_typeof(types) = 'object' AND octet_length(types::text) <= 32768);
