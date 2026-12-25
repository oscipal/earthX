-- The way back of `068_account_browser_tag.sql` (docs/plans/m6/m6-39-ebenen-nach-reload.md §9a): the tags go; a browser
-- that kept one finds no tag at its next load and keeps its list without it. Run by hand in one transaction, e.g.
-- `psql -1 -f`; the runner never reads this folder.
ALTER TABLE identity.account DROP COLUMN browser_tag;
DELETE FROM public.earthx_migrations WHERE version = '068';
