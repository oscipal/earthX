-- GetFeatureInfo of a WMS display block (A13a; docs/plans/anzeige/a13-wms-klick.md §2.3, adr/0039 §4.3).
--
-- A click on a map image asks the source for the attributes at that place. The probe reads from the capabilities where
-- the source answers (`info_endpoint`, the address of `GetFeatureInfo` on the host of `GetMap`), which layers of the
-- block it may be asked about (`info_layers`, the `QUERY_LAYERS` in the order of the block) and in which format
-- (`info_format`, the `INFO_FORMAT`); the three come together, or none. A request of the check then proves that the
-- source answers in a form we read: only then `info_state` is `offered`; `failed` keeps the address, so that the step
-- asks again after `recheck_days`; before the first request `info_state` is empty. `info_checked_at` is the time of the
-- last request, also for a block whose source offers no query at all (all other columns empty), so that the step does
-- not ask it again every run.
--
-- None of these columns belongs to `version`: the version describes the image, and a new version asks for a new check of
-- the image (adr/0039 §8.4). The address, the layers and the format never go to a browser (B8); `earthx:display` only
-- says `info: true`.
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/048_display_info.sql`.
ALTER TABLE public.earthx_listed_display ADD COLUMN info_endpoint text
    CHECK (info_endpoint ~ '^https://[^/?#\s@]+([/?#]|$)');
ALTER TABLE public.earthx_listed_display ADD COLUMN info_layers text CHECK (info_layers <> '');
ALTER TABLE public.earthx_listed_display ADD COLUMN info_format text CHECK (info_format <> '');
ALTER TABLE public.earthx_listed_display ADD COLUMN info_checked_at timestamptz;
ALTER TABLE public.earthx_listed_display ADD COLUMN info_state text CHECK (info_state IN ('offered', 'failed'));
ALTER TABLE public.earthx_listed_display ADD CONSTRAINT earthx_listed_display_info CHECK (
    (info_endpoint IS NULL) = (info_layers IS NULL)
    AND (info_endpoint IS NULL) = (info_format IS NULL)
    AND (info_state IS NULL OR info_endpoint IS NOT NULL)
    AND (info_endpoint IS NULL OR kind = 'map_wms')
    AND (info_state IS NULL OR info_checked_at IS NOT NULL)
);
