-- Consent to the terms of use (M6-18 PR 2; docs/plans/m6/m6-18-login-frontend.md §2.7; adr/0043 T4, §7.1).
--
-- Which version of the terms an account accepted last and when, set by `POST /account/terms` while the setting
-- `EARTHX_TERMS_VERSION` names a version; empty, nobody is asked and nothing is written. Only the newest consent is
-- kept: a new version asks again and replaces it. The audit learns the event `terms_accepted`.
-- Additive: an image without this migration runs on the new schema (new columns may be null, the old events still pass).
ALTER TABLE identity.account
    ADD COLUMN terms_version     text CHECK (terms_version ~ '^[A-Za-z0-9._-]{1,32}$'),
    ADD COLUMN terms_accepted_at timestamptz,
    ADD CONSTRAINT account_terms_both CHECK ((terms_version IS NULL) = (terms_accepted_at IS NULL));

ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted', 'terms_accepted'));
