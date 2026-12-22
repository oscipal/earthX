-- A newer version of a raster file read in place (QS-6 part 2, F-A14b-3, Otto 20.12.2026, F4 = 1 on 21.12.2026;
-- docs/plans/anzeige/qs6-kopf-direkter-cogs.md §4).
--
-- The run asks for the job of a new version at most once a week (`MIN_DAYS_BETWEEN_VERSIONS`). Until then the block of a
-- file read in place kept showing the old version while GDAL read the new file. `newer_version` is the version the run
-- found at the source meanwhile and `newer_seen_at` when it saw it last; while it is set the block is hidden
-- (`RASTER_READY`, `catalog.display_store`). The next job request of the entry (a week after the last one) clears both
-- and asks for the job of that version; the block stays hidden until it passed. Only a job that is read in place
-- (`mode = 'direct'`) takes it, a copy of ours is never hidden: `note_newer` sees to both, the table checks only that
-- the two columns come together, so that an image from before this migration (after a rollback of the image, the schema
-- stays) can still replace a job: it does not clear the columns, `RASTER_READY` ignores a note equal to the job's
-- version. Additive: run it before the image that reads the columns. The way back is
-- `down/064_display_convert_newer.sql`.
ALTER TABLE public.earthx_display_convert
    ADD COLUMN newer_version text CHECK (newer_version ~ '^[a-z0-9]{4,64}$'),
    ADD COLUMN newer_seen_at timestamptz,
    ADD CONSTRAINT earthx_display_convert_newer_pair CHECK ((newer_version IS NULL) = (newer_seen_at IS NULL));
