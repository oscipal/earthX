-- The check of the display way per listed entry (adr/0039 §8.4, §8.5; A2, docs/plans/anzeige/a2-pruefschritt.md §6.1).
--
-- One row per entry, the latest result of the step `harvest-display`, like `earthx_link_check` for links. `noted`: an
-- abort rule of adr/0039 §8.5 stopped the entry before or at its probe, so there is no block (or none to check);
-- `unchecked`: the source did not answer (no answer, `429`, `5xx`, `robots.txt`). `attempts` counts the checks without a
-- new version of the source (abort rule 17); a new version starts again at 1. `guarded`: the host or the profile failed
-- for a large share in that run, so the result neither approves nor hides. `deep`: the block was in the run's sample;
-- `deep_outcome` is the result of the deeper check. `batch`: the stem of the approval file whose stack holds the block;
-- it stays while the version does, whatever a later check says, so that Otto's `revoked_on` always finds the block.
-- `license_ref` and `publisher` are those of the entry at the check: a change of either hides a visible block
-- (`changed`) until a new approval. `margin` is the smallest distance of a passed check to a threshold (the sample aims
-- at narrow passes). Only codes and numbers, never an address of the source or the content of a tile.
--
-- Additive: no column or check of an earlier migration changes, so an image without it runs on the new schema. The way
-- back is `down/043_display_check.sql`.
CREATE TABLE public.earthx_display_check (
    dataset_id    text        COLLATE "C" PRIMARY KEY
                              REFERENCES public.earthx_listed_entry (dataset_id) ON DELETE CASCADE,
    profile       text        NOT NULL CHECK (profile ~ '^[a-z][a-z0-9-]{1,31}$'),
    host          text        NOT NULL CHECK (host <> ''),
    version       text        CHECK (version <> ''),
    outcome       text        NOT NULL CHECK (outcome IN ('passed', 'failed', 'noted', 'unchecked')),
    reason        text        NOT NULL CHECK (reason ~ '^[a-z0-9_]{2,40}$'),
    attempts      smallint    NOT NULL DEFAULT 1 CHECK (attempts >= 1),
    deep          boolean     NOT NULL DEFAULT false,
    deep_outcome  text        CHECK (deep_outcome IN ('passed', 'failed', 'unchecked')),
    guarded       boolean     NOT NULL DEFAULT false,
    batch         text        CHECK (batch ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}-[1-9][0-9]*$'),
    license_ref   text,
    publisher     text,
    margin        real        CHECK (margin >= 0),
    checked_at    timestamptz NOT NULL,
    CHECK ((outcome = 'passed') = (reason = 'ok')),
    CHECK (deep = (deep_outcome IS NOT NULL)),
    CHECK (NOT deep OR outcome = 'passed')
);

-- The rotation takes the oldest checks first; the guard counts the results of one run.
CREATE INDEX earthx_display_check_checked_idx ON public.earthx_display_check (checked_at);
CREATE INDEX earthx_display_check_batch_idx ON public.earthx_display_check (batch) WHERE batch IS NOT NULL;
