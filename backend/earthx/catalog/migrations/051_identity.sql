-- Accounts of the platform (M6-17b PR 1; docs/plans/m6/m6-17b-konten-backend.md §3.2; adr/0043 §7.1, §7.3).
--
-- A schema of its own for the module `identity`, under a role of its own that has no right outside it (A5). No email,
-- no name, no IP address: the IdP keeps those, `api` asks it when it shows them (adr/0043 §7.1, M6-14 K1).
--
-- `account`: the internal ID (random, 22 characters of `secrets.token_urlsafe(16)`), the issuer and `sub` of the IdP,
-- the role and whether the address is confirmed, both set again at every login. `deleting` while the way of §3.6 runs.
-- `session`: only the SHA-256 of the 256-bit session ID of the cookie `__Host-earthx-session`; 14 days without use,
-- at most 30 (`expires_at`); `auth_time` of the login and the session ID of the IdP (`sid`, A13) to end it there.
-- `login`: one sign-in under way, for 10 minutes; the cookie `__Host-earthx-login` names it by its hash, so the browser
-- holds nothing that exchanges a code. `audit`: event, time, account (adr/0043 §7.1), 90 days; the row of a deleted
-- account keeps only the hash of its ID. `deletion`: the deletion list (§7.3), hashes only; the `sub` in clear only
-- until the IdP has deleted the user. `notice`: which mail of I15 went out, against a second one.
--
-- The role is made here when it is missing (laptop, CI); on the server deploy/identity/db.sh makes it first and gives
-- it its login and password. Roles belong to the whole cluster, so the way back (`down/051_identity.sql`) keeps it.
-- Additive: nothing of an earlier migration changes.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'earthx_identity') THEN
        CREATE ROLE earthx_identity NOLOGIN;
    END IF;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;  -- made at the same moment by a second database of the same cluster (parallel test runs)
END
$$;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO earthx_identity', current_database());
END
$$;

CREATE SCHEMA IF NOT EXISTS identity;
REVOKE ALL ON SCHEMA identity FROM PUBLIC;
GRANT USAGE ON SCHEMA identity TO earthx_identity;

CREATE TABLE identity.account (
    account_id     text        COLLATE "C" PRIMARY KEY CHECK (account_id ~ '^[A-Za-z0-9_-]{22}$'),
    issuer         text        NOT NULL CHECK (issuer ~ '^https?://' AND length(issuer) <= 512),
    subject        text        NOT NULL CHECK (subject <> '' AND length(subject) <= 255),
    role           text        NOT NULL CHECK (role IN ('user', 'operator')),
    email_verified boolean     NOT NULL,
    state          text        NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'deleting')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_login_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (issuer, subject)
);

CREATE TABLE identity.session (
    session_hash bytea       PRIMARY KEY CHECK (length(session_hash) = 32),
    account_id   text        COLLATE "C" NOT NULL REFERENCES identity.account (account_id) ON DELETE CASCADE,
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    auth_time    timestamptz NOT NULL,
    idp_session  text        CHECK (idp_session <> '' AND length(idp_session) <= 255),
    CHECK (expires_at > created_at AND expires_at <= created_at + interval '30 days')
);
CREATE INDEX session_account ON identity.session (account_id);

CREATE TABLE identity.login (
    login_hash bytea       PRIMARY KEY CHECK (length(login_hash) = 32),
    state      text        NOT NULL CHECK (state ~ '^[A-Za-z0-9_-]{43}$'),
    nonce      text        NOT NULL CHECK (nonce ~ '^[A-Za-z0-9_-]{43}$'),
    verifier   text        NOT NULL CHECK (verifier ~ '^[A-Za-z0-9_-]{43,128}$'),
    return_to  text        NOT NULL CHECK (return_to ~ '^/' AND length(return_to) <= 512),
    action     text        CHECK (action ~ '^[A-Za-z_-]{1,64}(:[A-Za-z0-9-]{1,64})?$'),
    fresh      boolean     NOT NULL DEFAULT false,
    retried    boolean     NOT NULL DEFAULT false,
    expires_at timestamptz NOT NULL
);

CREATE TABLE identity.audit (
    audit_id     bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at           timestamptz NOT NULL DEFAULT now(),
    account_id   text        COLLATE "C",
    account_hash bytea       CHECK (length(account_hash) = 32),
    event        text        NOT NULL
                             CHECK (event IN ('account_created', 'login', 'logout', 'exported', 'account_deleted')),
    CHECK ((event = 'account_deleted') = (account_id IS NULL AND account_hash IS NOT NULL)),
    CHECK (event = 'account_deleted' OR account_id IS NOT NULL)
);
CREATE INDEX audit_account ON identity.audit (account_id);
CREATE INDEX audit_at ON identity.audit (at);

CREATE TABLE identity.deletion (
    subject_hash        bytea       PRIMARY KEY CHECK (length(subject_hash) = 32),
    account_hash        bytea       CHECK (length(account_hash) = 32),
    deleted_at          timestamptz NOT NULL DEFAULT now(),
    idp_subject_pending text        CHECK (idp_subject_pending <> '' AND length(idp_subject_pending) <= 255)
);

CREATE TABLE identity.notice (
    kind     text        NOT NULL CHECK (kind IN ('email_changed', 'dormant_warning')),
    key_hash bytea       NOT NULL CHECK (length(key_hash) = 32),
    sent_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (kind, key_hash)
);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA identity TO earthx_identity;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA identity TO earthx_identity;
