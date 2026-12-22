-- The way back of `064_display_convert_newer.sql` (docs/plans/anzeige/qs6-kopf-direkter-cogs.md §4): the note of a newer
-- version goes, so a block read in place that was hidden for it shows again as long as its job names its version. Run by
-- hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
ALTER TABLE public.earthx_display_convert
    DROP CONSTRAINT earthx_display_convert_newer_pair,
    DROP COLUMN newer_seen_at,
    DROP COLUMN newer_version;
DELETE FROM public.earthx_migrations WHERE version = '064';
