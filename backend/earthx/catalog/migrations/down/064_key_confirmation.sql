-- The way back of `064_key_confirmation.sql` (docs/plans/m5/m5-47-kacheln-mit-key.md §3.11): the counts and the codes
-- go, the keys and the audit stay. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder.
ALTER TABLE identity.audit DROP CONSTRAINT audit_code_of_rejections;
ALTER TABLE identity.audit DROP COLUMN code;
ALTER TABLE identity.user_key DROP CONSTRAINT user_key_rejections_since;
ALTER TABLE identity.user_key DROP COLUMN unknown_since;
ALTER TABLE identity.user_key DROP COLUMN rejected_since;
ALTER TABLE identity.user_key DROP COLUMN rejections;
DELETE FROM public.earthx_migrations WHERE version = '064';
