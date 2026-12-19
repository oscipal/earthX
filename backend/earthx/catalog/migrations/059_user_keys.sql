-- The keys of the users at their account (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §2; adr/0034 §5.2; adr/0043 §7.2).
--
-- One row per account and provider (V1, I7 = 1: no row without an owner). The fields of a key are one JSON object,
-- sealed with AES-256-GCM under a key derived from the instance key (S29) and the device cookie; the table holds
-- neither the key nor a hash of it, no IP, no user agent and no area. `kind` names the art of the key (M6-28 §7): a new
-- art is one more word in its check, never a column per field. `key_attempt` counts the inputs per account for the
-- limits of §5; its rows live an hour. The audit learns the provider of the three key events, nothing of the key.
-- Additive: an image without this migration runs on the new schema (the new column may be null, the old events pass).
CREATE TABLE identity.user_key (
    account_id   text        COLLATE "C" NOT NULL REFERENCES identity.account (account_id) ON DELETE CASCADE,
    provider     text        NOT NULL CHECK (provider ~ '^[a-z][a-z0-9_]{0,31}$'),
    kind         text        NOT NULL CHECK (kind IN ('s3')),
    sealed       bytea       NOT NULL CHECK (length(sealed) BETWEEN 17 AND 2064),
    nonce        bytea       NOT NULL CHECK (length(nonce) = 12),
    salt         bytea       NOT NULL CHECK (length(salt) = 32),
    key_version  smallint    NOT NULL CHECK (key_version BETWEEN 1 AND 9999),
    status       text        NOT NULL CHECK (status IN ('valid', 'invalid', 'expired', 'unchecked')),
    checked_at   timestamptz,
    expires_at   timestamptz,
    stored_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, provider),
    CHECK ((status = 'unchecked') = (checked_at IS NULL))
);
CREATE INDEX user_key_last_used ON identity.user_key (last_used_at);
CREATE INDEX user_key_expires ON identity.user_key (expires_at) WHERE expires_at IS NOT NULL;

CREATE TABLE identity.key_attempt (
    account_id text        COLLATE "C" NOT NULL REFERENCES identity.account (account_id) ON DELETE CASCADE,
    at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX key_attempt_account ON identity.key_attempt (account_id, at);
CREATE INDEX key_attempt_at ON identity.key_attempt (at);

ALTER TABLE identity.audit ADD COLUMN provider text CHECK (provider ~ '^[a-z][a-z0-9_]{0,31}$');
ALTER TABLE identity.audit DROP CONSTRAINT audit_event_check;
ALTER TABLE identity.audit ADD CONSTRAINT audit_event_check
    CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted', 'terms_accepted',
                     'key_stored', 'key_removed', 'key_rejected'));
ALTER TABLE identity.audit ADD CONSTRAINT audit_provider_of_keys
    CHECK ((event IN ('key_stored', 'key_removed', 'key_rejected')) = (provider IS NOT NULL));

GRANT SELECT, INSERT, UPDATE, DELETE ON identity.user_key, identity.key_attempt TO earthx_identity;
