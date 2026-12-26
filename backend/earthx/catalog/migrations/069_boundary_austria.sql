-- The boundary sets of Austria (A21f-AT PR 1; docs/plans/anzeige/a21f-statistik-at-eu.md §3.1, §7).
--
-- `earthx_boundary_set` takes the country `AT` with the key form `gkz`, and two columns:
-- * `variant`: the variant of a level (`wien_whole`, `wien_split`); the set is `<country>-<level>[_<variant>]`, so a
--   set of Vienna whole and one of Vienna in its 23 districts stand side by side (B6, F6);
-- * `selection`: how the build takes the areas of the layer, with normal keys (`omit` and `expect` ranges with the
--   number of areas each hits, `merge` into one area, `dissolve` by the first digits of the key). Empty for a set cut
--   as the layer gives it, as every set before this migration. A change rebuilds the set like a change of the cut.
-- `earthx_boundary_key` takes `AT-<GKZ>` with 1, 3 or 5 digits (state, district, municipality).
--
-- The other checks of migration 055 stay. The way back is `down/069_boundary_austria.sql`.
ALTER TABLE public.earthx_boundary_set
    ADD COLUMN variant   text  CHECK (variant ~ '^[a-z_]{2,16}$'),
    ADD COLUMN selection jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(selection) = 'object'),
    DROP CONSTRAINT earthx_boundary_set_country_check,
    DROP CONSTRAINT earthx_boundary_set_key_form_check,
    DROP CONSTRAINT earthx_boundary_set_check6;
ALTER TABLE public.earthx_boundary_set
    ADD CONSTRAINT earthx_boundary_set_country_check CHECK (country IN ('DE', 'CH', 'AT')),
    ADD CONSTRAINT earthx_boundary_set_key_form_check CHECK (key_form IN ('ars', 'bfs', 'gkz')),
    ADD CONSTRAINT earthx_boundary_set_set_id_parts_check
        CHECK (set_id = lower(country) || '-' || level || coalesce('_' || variant, ''));

ALTER TABLE public.earthx_boundary_key DROP CONSTRAINT earthx_boundary_key_key_check;
ALTER TABLE public.earthx_boundary_key ADD CONSTRAINT earthx_boundary_key_key_check
    CHECK (key ~ '^(\d{12}|CH-[1-9]\d{0,3}|AT-([1-9]|[1-9]\d{2}|[1-9]\d{4}))$');
