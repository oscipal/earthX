-- The search area of a display block cut to the entry's region (A12e; docs/plans/anzeige/a12-anzeige-in-der-suche.md §10d).
--
-- `search_area` is the area a search for map images meets exactly: the footprint of the entry where it has one, else
-- the extent `bounds` the source names, cut to the outlines of the entry's region (`earthx_region`, from `regions.json`).
-- Where the extent of the source does not fit the region (more than ten times its size, or beside it), the region alone
-- is the area and `search_note` says `region_only`; `catalog-load` counts those notes. An entry without a region keeps
-- its footprint or extent as before. `search_extent` (046) stays the box the index and the fit read, now the envelope of
-- `search_area`.
--
-- `catalog-load` writes both in its step `display blocks`, only where a value changes. Both are empty after this
-- migration, so the first run after it works out every block anew.
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/047_display_search_area.sql`.
ALTER TABLE public.earthx_listed_display ADD COLUMN search_area geometry(Geometry, 4326);
ALTER TABLE public.earthx_listed_display ADD COLUMN search_note text CHECK (search_note IN ('region_only'));
