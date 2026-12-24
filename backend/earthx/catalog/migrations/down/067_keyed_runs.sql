-- The way back of `067_keyed_runs.sql` (docs/plans/m5/m5-48-jobs-mit-key.md): the columns of keyed runs and the audit
-- event `key_used` go; rows of that event go with it. Run by hand in one transaction, e.g. `psql -1 -f`; the runner
-- never reads this folder.
DELETE FROM identity.audit WHERE event = 'key_used';
ALTER TABLE identity.audit DROP CONSTRAINT audit_provider_of_keys;
ALTER TABLE identity.audit ADD CONSTRAINT audit_provider_of_keys
    CHECK ((event IN ('key_stored', 'key_removed', 'key_rejected')) = (provider IS NOT NULL));
ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted', 'terms_accepted',
                     'key_stored', 'key_removed', 'key_rejected'));
DROP INDEX public.earthx_run_keyed_running_idx;
ALTER TABLE public.earthx_run
    DROP CONSTRAINT earthx_run_key_tickets_of_grant,
    DROP CONSTRAINT earthx_run_key_grant_of_owner,
    DROP CONSTRAINT earthx_run_key_owner_of_provider,
    DROP COLUMN report_ticket_sha,
    DROP COLUMN key_ticket_until,
    DROP COLUMN key_ticket_sha,
    DROP COLUMN key_grant_until,
    DROP COLUMN key_grant,
    DROP COLUMN key_owner,
    DROP COLUMN key_provider;
DELETE FROM public.earthx_migrations WHERE version = '067';
