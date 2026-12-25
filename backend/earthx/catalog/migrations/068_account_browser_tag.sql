-- The tag of an account for what its browsers keep (M6-39 PR 2; docs/plans/m6/m6-39-ebenen-nach-reload.md §9a, Nachtrag
-- 24.12.2026): a random value of its own, neither the address nor the `sub` of the IdP nor `account_id`. `GET /account`
-- gives it; the page writes it with the layers and the last search of the account (`earthx.layers.account`) and drops a
-- kept list whose tag is not that of the account signed in. It says nothing about the person and is made once per account.
-- Additive: an image without this migration runs on the new schema (the column fills itself for every new account).
ALTER TABLE identity.account
    ADD COLUMN browser_tag text NOT NULL DEFAULT replace(gen_random_uuid()::text, '-', '')
        CHECK (browser_tag ~ '^[0-9a-f]{32}$');
