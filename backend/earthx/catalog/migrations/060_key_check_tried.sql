-- When a user's key was last checked, whatever came of it (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §5, G5 = 1;
-- adr/0034 §6.3).
--
-- `checked_at` says when a provider last accepted the key; `check_tried_at` when `api` last asked, also when the provider
-- could not be reached. A stored key is asked at most once in ten minutes: `api` claims the check with a conditional
-- UPDATE of this column, so of several instances only one asks. Additive: an image without this migration never reads
-- or writes the column.
ALTER TABLE identity.user_key ADD COLUMN check_tried_at timestamptz;
