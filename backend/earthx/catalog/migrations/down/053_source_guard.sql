-- The way back of `053_source_guard.sql` (docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.8): the guard's events,
-- runs and functions go; the rows of its keys in `earthx_source_host` (`out:…`) go with them, the turns per host stay.
-- Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
DROP FUNCTION public.earthx_source_admit(text, text, text, integer);
DROP FUNCTION public.earthx_source_count(text, text, float8, integer, float8);
DROP TABLE public.earthx_source_run;
DROP TABLE public.earthx_source_event;
DELETE FROM public.earthx_source_host WHERE starts_with(host, 'out:');
DELETE FROM public.earthx_migrations WHERE version = '053';
