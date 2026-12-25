-- Runs that read with the key of a user (M5-48; docs/plans/m5/m5-48-jobs-mit-key.md §2.1, §2.6, §2.9, §9a; adr/0034
-- §5.4). Additive: an image without this migration never reads or writes the new columns.
--
-- `key_provider` names the provider whose key the run reads with, `key_owner` the account whose key it is (the one that
-- placed the order; not `owner`, which counts against the quota and stays NULL for an operator). `key_grant` is what
-- `api` signs with the instance key when it accepts the order: an HMAC over account, provider and `key_grant_until`.
-- `api` opens a key only for a row whose grant it can check, so a row nobody signed opens nothing, whoever wrote it.
-- `key_ticket_sha` and `report_ticket_sha` are the SHA-256 of the two tickets of the attempt that holds the run, bound
-- to run, attempt and account; the ticket to open lives until `key_ticket_until` and once. No key, no value of one,
-- no ticket in clear.
ALTER TABLE public.earthx_run ADD COLUMN key_provider text CHECK (key_provider ~ '^[a-z][a-z0-9_]{0,31}$');
ALTER TABLE public.earthx_run ADD COLUMN key_owner text;
ALTER TABLE public.earthx_run ADD COLUMN key_grant bytea CHECK (octet_length(key_grant) = 32);
ALTER TABLE public.earthx_run ADD COLUMN key_grant_until timestamptz;
ALTER TABLE public.earthx_run ADD COLUMN key_ticket_sha bytea CHECK (octet_length(key_ticket_sha) = 32);
ALTER TABLE public.earthx_run ADD COLUMN key_ticket_until timestamptz;
ALTER TABLE public.earthx_run ADD COLUMN report_ticket_sha bytea CHECK (octet_length(report_ticket_sha) = 32);
ALTER TABLE public.earthx_run ADD CONSTRAINT earthx_run_key_owner_of_provider
    CHECK (key_owner IS NULL OR key_provider IS NOT NULL);
ALTER TABLE public.earthx_run ADD CONSTRAINT earthx_run_key_grant_of_owner
    CHECK ((key_grant IS NULL) = (key_grant_until IS NULL) AND (key_grant IS NULL OR key_owner IS NOT NULL));
ALTER TABLE public.earthx_run ADD CONSTRAINT earthx_run_key_tickets_of_grant
    CHECK ((key_ticket_sha IS NULL AND report_ticket_sha IS NULL) OR key_grant IS NOT NULL);
-- One keyed run per account and provider at once (§2.8): the pick-up counts these.
CREATE INDEX earthx_run_keyed_running_idx ON public.earthx_run (key_owner, key_provider)
    WHERE status = 'running' AND key_owner IS NOT NULL;

-- `key_used`: a run opened the account's key (J15), with the provider and the time, nothing of the run.
ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted', 'terms_accepted',
                     'key_stored', 'key_removed', 'key_rejected', 'key_used'));
ALTER TABLE identity.audit DROP CONSTRAINT audit_provider_of_keys;
ALTER TABLE identity.audit ADD CONSTRAINT audit_provider_of_keys
    CHECK ((event IN ('key_stored', 'key_removed', 'key_rejected', 'key_used')) = (provider IS NOT NULL));
