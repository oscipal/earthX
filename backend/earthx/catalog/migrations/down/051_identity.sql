-- The way back of `051_identity.sql` (docs/plans/m6/m6-17b-konten-backend.md §3.2; adr/0043 §7.4 "Konten ganz
-- zurücknehmen"; rule of A1 F3): the schema with every account, session and the deletion list, and its row in the
-- bookkeeping go. Run by hand in one transaction, e.g. `psql -1 -f`; the runner never reads this folder. The role
-- `earthx_identity` belongs to the whole cluster and stays, without login and without a right here; dropping it is a
-- step of its own once no database of the cluster names it.
DROP SCHEMA identity CASCADE;
DO $$
BEGIN
    EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM earthx_identity', current_database());
END
$$;
ALTER ROLE earthx_identity NOLOGIN;
DELETE FROM public.earthx_migrations WHERE version = '051';
