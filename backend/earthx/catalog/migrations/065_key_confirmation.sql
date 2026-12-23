-- The confirmation of a user's key and the rejections before it goes (M5-47; docs/plans/m5/m5-47-kacheln-mit-key.md
-- §3.11, H22-H27, Otto 21.12. and 22.12.2026; adr/0034 §6.3).
--
-- A key the provider did not know yet when it was stored is kept as `unchecked` (no `checked_at`): unconfirmed until the
-- first `206`, deleted after 24 h without one. A confirmed key goes only after three checks over at least 30 minutes
-- that each heard `SignatureDoesNotMatch` from every attempt: `rejections` counts them from `rejected_since`, a `206`
-- sets both back. `unknown_since` says since when every attempt heard `InvalidAccessKeyId` of a confirmed key, which
-- never deletes it. The audit learns the S3 code that led to `key_rejected`, one of the two, nothing else of an answer.
-- Additive: an image without this migration never reads or writes the new columns.
ALTER TABLE identity.user_key ADD COLUMN rejections smallint NOT NULL DEFAULT 0 CHECK (rejections BETWEEN 0 AND 1000);
ALTER TABLE identity.user_key ADD COLUMN rejected_since timestamptz;
ALTER TABLE identity.user_key ADD COLUMN unknown_since timestamptz;
ALTER TABLE identity.user_key ADD CONSTRAINT user_key_rejections_since CHECK ((rejections = 0) = (rejected_since IS NULL));

ALTER TABLE identity.audit ADD COLUMN code text CHECK (code IN ('InvalidAccessKeyId', 'SignatureDoesNotMatch'));
ALTER TABLE identity.audit ADD CONSTRAINT audit_code_of_rejections CHECK (code IS NULL OR event = 'key_rejected');
