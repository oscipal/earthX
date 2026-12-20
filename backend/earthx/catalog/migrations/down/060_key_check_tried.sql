-- The way back of `060_key_check_tried.sql` (docs/plans/m5/m5-46-gateway-nachweis.md §5): the time of the last try goes,
-- the keys stay. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
ALTER TABLE identity.user_key DROP COLUMN check_tried_at;
DELETE FROM public.earthx_migrations WHERE version = '060';
