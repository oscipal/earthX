-- Jobs on the account (M6-17b PR 2; docs/plans/m6/m6-17b-konten-backend.md §4.1; adr/0043 §6.2). `owner` is the
-- internal ID of an account (identity.account.account_id, 22 characters); NULL for whatever came before the stage
-- `accounts` or while it is off. No foreign key into `identity`: another schema, another role, and `jobs` knows
-- nothing of it. The tables stay those of `jobs`, which touches them only with SQL.

-- The account that placed the job: only it reads, deletes and lists the job under `accounts`. `counted`: whether the
-- account has limits (false for an operator and without an owner), so its result links count against them.
ALTER TABLE public.earthx_job ADD COLUMN owner text;
ALTER TABLE public.earthx_job ADD COLUMN counted boolean NOT NULL DEFAULT false;
CREATE INDEX earthx_job_owner_idx ON public.earthx_job (owner) WHERE owner IS NOT NULL;

-- The account whose quota the run counts against, the one whose order created it (a job on a run of another account
-- costs nothing); NULL for an operator, who has none. `slot_seconds` is the wall clock of all attempts, added at the
-- end of each (§4.3).
ALTER TABLE public.earthx_run ADD COLUMN owner text;
ALTER TABLE public.earthx_run ADD COLUMN slot_seconds integer NOT NULL DEFAULT 0 CHECK (slot_seconds >= 0);
CREATE INDEX earthx_run_owner_idx ON public.earthx_run (owner, created_at) WHERE owner IS NOT NULL;

ALTER TABLE public.earthx_permalink ADD COLUMN owner text;
CREATE INDEX earthx_permalink_owner_idx ON public.earthx_permalink (owner) WHERE owner IS NOT NULL;
ALTER TABLE public.earthx_bundle ADD COLUMN owner text;
CREATE INDEX earthx_bundle_owner_idx ON public.earthx_bundle (owner) WHERE owner IS NOT NULL;

-- The limits of an account as one row, like earthx_job_limits (adr/0043 §6.2, I8 = 1). Change them with SQL
-- (docs/betrieb.md §4.3), never in the code; every process reads the row before it decides.
CREATE TABLE public.earthx_account_limits (
    only_row             boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    running              integer NOT NULL CHECK (running > 0),
    waiting              integer NOT NULL CHECK (waiting >= 0),
    daily_slot_seconds   integer NOT NULL CHECK (daily_slot_seconds > 0),
    window_slot_seconds  integer NOT NULL CHECK (window_slot_seconds > 0),
    window_days          integer NOT NULL CHECK (window_days > 0),
    result_bytes         bigint  NOT NULL CHECK (result_bytes > 0),
    egress_bytes         bigint  NOT NULL CHECK (egress_bytes > 0),
    permalinks           integer NOT NULL CHECK (permalinks > 0)
);

INSERT INTO public.earthx_account_limits VALUES (true, 1, 3, 3600, 36000, 30, 10000000000, 50000000000, 50);

-- One row per result link handed out, for the account that owns the job (§4.3); the hourly cleanup drops rows after
-- 30 days. Size and time only: no job, no result, no address.
CREATE TABLE public.earthx_egress (
    owner  text        NOT NULL,
    at     timestamptz NOT NULL DEFAULT now(),
    bytes  bigint      NOT NULL CHECK (bytes >= 0)
);

CREATE INDEX earthx_egress_owner_idx ON public.earthx_egress (owner, at);
CREATE INDEX earthx_egress_at_idx ON public.earthx_egress (at);
