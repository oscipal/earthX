-- The display block of a listed entry (adr/0039 §3, A1; docs/plans/anzeige/a1-stufe-anzeige.md §3).
--
-- One row per listed entry that the check of the display way (A2) gave a block: what it shows and from where, its
-- legend and attribution, the version of the source and when it was checked. No file per entry; the rules lie in Git
-- (`backend/catalog/display_rules.yaml`). A row goes with its entry (`ON DELETE CASCADE`); `catalog-load` removes the
-- block of a tombstone or of an entry a full entry took over.
--
-- `endpoint` is the checked address; a tile is only ever derived from it, never from a request, and it never goes out
-- to a browser. `tier` is the display tier of the entry's licences as `catalog-load` last worked it out from
-- `terms.yaml` and `paid_offer`; empty where they allow no display of this kind. `state`: only `display_visible` is
-- shown, and only with a tier and an approval; `display_hidden` names its reason (`licence`, `licence_switch` K4 while
-- there is a paid offer, `check_failed` the recheck of A2, `changed` licence, publisher or host of the entry).
--
-- Additive: no column or check of an earlier migration changes, so an image without it runs on the new schema. The way
-- back is `down/042_listed_display.sql`.
CREATE TABLE public.earthx_listed_display (
    dataset_id       text        COLLATE "C" PRIMARY KEY
                                 REFERENCES public.earthx_listed_entry (dataset_id) ON DELETE CASCADE,
    kind             text        NOT NULL CHECK (kind IN ('map_wms', 'map_wmts', 'map_ogcapi', 'vector', 'raster')),
    -- An address without user or password (no `@` before the path): nothing secret is ever stored here.
    endpoint         text        NOT NULL CHECK (endpoint ~ '^https://[^/?#\s@]+([/?#]|$)'),
    layer            text        CHECK (layer <> ''),
    style            text        CHECK (style <> ''),
    format           text        CHECK (format <> ''),
    tile_matrix_set  text        CHECK (tile_matrix_set <> ''),
    -- The address of the source's legend, or `style` for a legend made from the platform's own style.
    legend           text        CHECK (legend ~ '^https://[^/?#\s@]+([/?#]|$)' OR legend = 'style'),
    attribution      text        CHECK (attribution <> ''),
    version          text        NOT NULL CHECK (version <> ''),
    -- The prefix of the derived files in the platform's object store (adr/0039 §5.2, §6.2).
    artifact         text        CHECK (artifact ~ '^display/[a-z0-9][a-z0-9._-]{0,127}/[a-z0-9]{4,64}/$'),
    bounds           geometry(Polygon, 4326),
    min_zoom         smallint    CHECK (min_zoom BETWEEN 0 AND 24),
    max_zoom         smallint    CHECK (max_zoom BETWEEN 0 AND 24),
    checked_at       timestamptz NOT NULL,
    tier             text        CHECK (tier IN ('display', 'display_unmodified')),
    state            text        NOT NULL CHECK (state IN ('display_review', 'display_visible', 'display_hidden')),
    hidden_reason    text        CHECK (hidden_reason IN ('licence', 'licence_switch', 'check_failed', 'changed')),
    approved_on      date,
    CHECK (min_zoom <= max_zoom),
    -- A map image is the source's own: nothing of it lies in the object store, and it is PNG, JPEG or WebP.
    CHECK (kind NOT LIKE 'map\_%' OR (artifact IS NULL AND format IS NOT NULL
                                      AND format IN ('image/png', 'image/jpeg', 'image/webp'))),
    CHECK (kind NOT IN ('map_wms', 'map_wmts') OR layer IS NOT NULL),
    CHECK (kind <> 'map_wmts' OR tile_matrix_set IS NOT NULL),
    -- K5 (F9 = 1): only the unchanged map image of the source.
    CHECK (tier <> 'display_unmodified' OR kind LIKE 'map\_%'),
    CHECK ((state = 'display_hidden') = (hidden_reason IS NOT NULL)),
    CHECK (state <> 'display_visible' OR (tier IS NOT NULL AND approved_on IS NOT NULL))
);
