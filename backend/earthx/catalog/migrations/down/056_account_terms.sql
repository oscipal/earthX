-- The way back of `056_account_terms.sql` (docs/plans/m6/m6-18-login-frontend.md §2.7): the consents and their audit
-- rows go, the events of 051 hold again. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads
-- this folder.
DELETE FROM identity.audit WHERE event = 'terms_accepted';
ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted'));
ALTER TABLE identity.account
    DROP CONSTRAINT account_terms_both,
    DROP COLUMN terms_accepted_at,
    DROP COLUMN terms_version;
DELETE FROM public.earthx_migrations WHERE version = '056';
