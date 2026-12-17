-- The way back of `054_source_guard_run.sql` (docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.8): the admission of
-- 053 comes back, the marks and the state `resting` go (rows in that state go with it). Run by hand in one transaction,
-- e.g. `psql -1 -f`; the runner never reads this folder.
DROP FUNCTION public.earthx_source_mark(text, text, boolean);
DROP FUNCTION public.earthx_source_admit(text, text, text, integer);
DELETE FROM public.earthx_source_run WHERE state = 'resting';
ALTER TABLE public.earthx_source_run DROP CONSTRAINT earthx_source_run_state_check;
ALTER TABLE public.earthx_source_run
    ADD CONSTRAINT earthx_source_run_state_check CHECK (state IN ('seen', 'pause'));

-- Whether run `p_run` may make its first attempt at the address `p_key` now. Reached before: yes. Otherwise a pause of
-- the guard `p_guard` that runs is noted for the run; once the run met `p_pauses` of them it is `closed`, while one runs
-- it waits `wait_s`, else the address is marked as reached and admitted.
CREATE OR REPLACE FUNCTION public.earthx_source_admit(p_run text, p_key text, p_guard text, p_pauses integer)
RETURNS TABLE (admitted boolean, wait_s float8, closed boolean) LANGUAGE plpgsql AS $$
DECLARE
    now_ts  timestamptz;
    began   timestamptz;
    ends    timestamptz;
    met     integer;
BEGIN
    IF EXISTS (SELECT 1 FROM public.earthx_source_run u WHERE u.run = p_run AND u.entry = p_key) THEN
        RETURN QUERY SELECT true, 0::float8, false;
        RETURN;
    END IF;
    now_ts := clock_timestamp();
    SELECT h.paused_at, h.paused_until INTO began, ends FROM public.earthx_source_host h WHERE h.host = p_guard;
    IF ends > now_ts THEN
        INSERT INTO public.earthx_source_run (run, entry, state, at)
        VALUES (p_run, 'pause:' || p_guard || '@' || floor(extract(epoch FROM began) * 1000)::bigint, 'pause', now_ts)
        ON CONFLICT (run, entry) DO NOTHING;
    END IF;
    SELECT count(*) INTO met FROM public.earthx_source_run u
    WHERE u.run = p_run AND u.state = 'pause' AND starts_with(u.entry, 'pause:' || p_guard || '@');
    IF met >= p_pauses THEN
        RETURN QUERY SELECT false, 0::float8, true;
        RETURN;
    END IF;
    IF ends > now_ts THEN
        RETURN QUERY SELECT false, extract(epoch FROM ends - now_ts)::float8, false;
        RETURN;
    END IF;
    DELETE FROM public.earthx_source_run u WHERE u.at < now_ts - interval '3 days';
    INSERT INTO public.earthx_source_run (run, entry, state, at) VALUES (p_run, p_key, 'seen', now_ts)
    ON CONFLICT (run, entry) DO NOTHING;
    RETURN QUERY SELECT true, 0::float8, false;
END
$$;
DELETE FROM public.earthx_migrations WHERE version = '054';
