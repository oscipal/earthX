-- The way back of `059_user_keys.sql` (docs/plans/m5/m5-45-keys-am-konto.md §2.1): the stored keys, the counted inputs
-- and the audit rows of keys go, the events of 056 hold again. Run by hand in one transaction, e.g. `psql -1 -f`; the
-- runner never reads this folder.
DROP TABLE identity.key_attempt;
DROP TABLE identity.user_key;
DELETE FROM identity.audit WHERE event IN ('key_stored', 'key_removed', 'key_rejected');
ALTER TABLE identity.audit DROP CONSTRAINT audit_provider_of_keys;
ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted', 'terms_accepted'));
ALTER TABLE identity.audit DROP COLUMN provider;
DELETE FROM public.earthx_migrations WHERE version = '059';
