-- The way back of `052_job_owner.sql` (docs/plans/m6/m6-17b-konten-backend.md §4.1; rule of A1 F3): the owners, the
-- slot seconds, the limits of an account and the counted egress go; jobs, runs, permalinks and bundles stay as they
-- were before the stage `accounts`. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this
-- folder.
DROP TABLE public.earthx_egress;
DROP TABLE public.earthx_account_limits;
ALTER TABLE public.earthx_bundle DROP COLUMN owner;
ALTER TABLE public.earthx_permalink DROP COLUMN owner;
ALTER TABLE public.earthx_run DROP COLUMN slot_seconds;
ALTER TABLE public.earthx_run DROP COLUMN owner;
ALTER TABLE public.earthx_job DROP COLUMN counted;
ALTER TABLE public.earthx_job DROP COLUMN owner;
DELETE FROM public.earthx_migrations WHERE version = '052';
