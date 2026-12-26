-- The way back of `069_boundary_austria.sql` (A21f-AT PR 1): the sets of Austria and the variants go with their keys,
-- then the checks of migration 055 come back. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads
-- this folder. The files under `reference/boundaries/at-*/` stay until the next build of the sets deletes them (F19).
DELETE FROM public.earthx_boundary_set WHERE country = 'AT' OR variant IS NOT NULL OR selection <> '{}';
ALTER TABLE public.earthx_boundary_key DROP CONSTRAINT earthx_boundary_key_key_check;
ALTER TABLE public.earthx_boundary_key ADD CONSTRAINT earthx_boundary_key_key_check
    CHECK (key ~ '^(\d{12}|CH-[1-9]\d{0,3})$');
ALTER TABLE public.earthx_boundary_set
    DROP CONSTRAINT earthx_boundary_set_set_id_parts_check,
    DROP CONSTRAINT earthx_boundary_set_country_check,
    DROP CONSTRAINT earthx_boundary_set_key_form_check,
    DROP COLUMN variant,
    DROP COLUMN selection;
ALTER TABLE public.earthx_boundary_set
    ADD CONSTRAINT earthx_boundary_set_country_check CHECK (country IN ('DE', 'CH')),
    ADD CONSTRAINT earthx_boundary_set_key_form_check CHECK (key_form IN ('ars', 'bfs')),
    ADD CONSTRAINT earthx_boundary_set_check6 CHECK (set_id = lower(country) || '-' || level);
DELETE FROM public.earthx_migrations WHERE version = '069';
