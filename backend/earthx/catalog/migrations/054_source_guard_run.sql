-- The guard of the run, second part (M6-30 PR 2; docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.4-§2.6, §2.8).
-- 053 is applied wherever PR 1 ran, so it stays as it is (#183); this replaces its admission.
--
-- `earthx_source_run` learns the state `resting`: an address that gave no connection rests for the rest of the run
-- (V3). `earthx_source_ask` replaces `earthx_source_admit` of 053 and only answers, marking nothing: `known`, `resting`,
-- `closed`, `wait` (with the seconds left of the guard's pause) or `new`. It has a name of its own because its answer has
-- another shape: 053 run again after this one (a fresh schema next to the functions) must still create its function. A new address is marked by `earthx_source_mark` once the turns of its network
-- (V4) and of all new addresses (V5) came, so that one that waited in vain is not taken as reached. The turns themselves
-- are `earthx_source_reserve` of 022 under the keys `net:<network>` and `out:new`; the resting of a network is a pause
-- of its row, set by `earthx_source_count` of 053 with one member per address.
ALTER TABLE public.earthx_source_run DROP CONSTRAINT earthx_source_run_state_check;
ALTER TABLE public.earthx_source_run
    ADD CONSTRAINT earthx_source_run_state_check CHECK (state IN ('seen', 'resting', 'pause'));

DROP FUNCTION IF EXISTS public.earthx_source_admit(text, text, text, integer);

-- What run `p_run` says to an attempt at the address `p_key`. A pause of the guard `p_guard` that runs is noted for
-- the run; once the run met `p_pauses` of them it takes no new address (`closed`).
CREATE OR REPLACE FUNCTION public.earthx_source_ask(p_run text, p_key text, p_guard text, p_pauses integer)
RETURNS TABLE (state text, wait_s float8) LANGUAGE plpgsql AS $$
DECLARE
    known   text;
    now_ts  timestamptz;
    began   timestamptz;
    ends    timestamptz;
    met     integer;
BEGIN
    SELECT u.state INTO known FROM public.earthx_source_run u WHERE u.run = p_run AND u.entry = p_key;
    IF known = 'resting' THEN
        RETURN QUERY SELECT 'resting'::text, 0::float8;
        RETURN;
    ELSIF known IS NOT NULL THEN
        RETURN QUERY SELECT 'known'::text, 0::float8;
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
        RETURN QUERY SELECT 'closed'::text, 0::float8;
    ELSIF ends > now_ts THEN
        RETURN QUERY SELECT 'wait'::text, extract(epoch FROM ends - now_ts)::float8;
    ELSE
        RETURN QUERY SELECT 'new'::text, 0::float8;
    END IF;
END
$$;

-- Run `p_run` reached the address `p_key` (`seen`), or it rests for the run (`resting`, never undone in the run).
-- Rows of runs older than three days go.
CREATE OR REPLACE FUNCTION public.earthx_source_mark(p_run text, p_key text, p_resting boolean)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    now_ts  timestamptz := clock_timestamp();
BEGIN
    DELETE FROM public.earthx_source_run u WHERE u.at < now_ts - interval '3 days';
    INSERT INTO public.earthx_source_run AS u (run, entry, state, at)
    VALUES (p_run, p_key, CASE WHEN p_resting THEN 'resting' ELSE 'seen' END, now_ts)
    ON CONFLICT (run, entry) DO UPDATE SET state = 'resting', at = now_ts WHERE p_resting;
END
$$;
