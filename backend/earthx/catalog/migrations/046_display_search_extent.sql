-- The search area of a display block (adr/0039 §10.2, A12a; docs/plans/anzeige/a12-anzeige-in-der-suche.md §2.5a, §2.6).
--
-- `search_extent` is the box a search for map images meets: the envelope of the entry's own footprint where it has one,
-- otherwise the extent `bounds` the source names for the block. `bounds` alone is not enough: it is always the extent of
-- the capabilities, and for an entry with a footprint it need not contain that footprint (the check only drops services
-- whose extent is ten times the footprint). `catalog-load` writes the column in its step `display blocks` and only
-- where the value changes; until its next run an entry whose footprint moved is found by the old box.
--
-- The partial index holds the visible blocks only, so that a search reads the blocks that show something and not every
-- published entry of the area (plan §2.5: 9 to 16 times faster at 10⁵ visible blocks of 10⁶ entries).
--
-- Additive: no column or check of an earlier migration changes, so an image without it runs on the new schema. The way
-- back is `down/046_display_search_extent.sql`.
ALTER TABLE public.earthx_listed_display ADD COLUMN search_extent geometry(Polygon, 4326);

CREATE INDEX earthx_listed_display_search_extent_idx ON public.earthx_listed_display USING gist (search_extent)
    WHERE state = 'display_visible';
