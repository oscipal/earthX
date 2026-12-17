-- The guard against the pattern of a scan (M6-30; docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.8), next to the
-- turns per host of 022 and for every instance and step alike.
--
-- `earthx_source_event`: the events of a window under a key (`out:failed`: the failed connections over the one outgoing
-- address). `earthx_source_count` adds one, forgets those older than the window and, past the limit, pauses the key's
-- row in `earthx_source_host` as the breaker of 022 does, without doubling: `paused_at` and `paused_until` say when.
--
-- `earthx_source_run`: per run of the harvest the addresses it has reached (`seen`) and the pauses of the guard it met
-- (`pause`, as the entry `pause:<key>@<start in ms>`). `earthx_source_admit` lets a first attempt of the run at an
-- address through, holds it while the guard pauses, and closes the run to new addresses once it met as many pauses as
-- the caller allows. A run is a stamp of the harvest's cycle, never a person; rows older than three days go.
--
-- An address lives only here, as with `addr:` in 022: never in a log line, a report or an output.
CREATE TABLE public.earthx_source_event (
    key     text        NOT NULL,
    member  text,
    at      timestamptz NOT NULL
);
CREATE INDEX earthx_source_event_key_at_idx ON public.earthx_source_event (key, at);

CREATE TABLE public.earthx_source_run (
    run    text        NOT NULL,
    entry  text        NOT NULL,
    state  text        NOT NULL CHECK (state IN ('seen', 'pause')),
    at     timestamptz NOT NULL,
    PRIMARY KEY (run, entry)
);
CREATE INDEX earthx_source_run_at_idx ON public.earthx_source_run (at);

-- One event under `p_key` (of `p_member`, if given). Returns how many lie within `p_window` seconds (with a member:
-- how many members) and whether this one paused the key for `p_pause` seconds: more than `p_max`, and no pause running.
-- A pause starts the window afresh. The key's row is locked first, so two counts never miss each other.
CREATE OR REPLACE FUNCTION public.earthx_source_count(
    p_key text, p_member text, p_window float8, p_max integer, p_pause float8
)
RETURNS TABLE (counted integer, opened boolean) LANGUAGE plpgsql AS $$
DECLARE
    r       public.earthx_source_host%ROWTYPE;
    now_ts  timestamptz;
    n       integer;
BEGIN
    INSERT INTO public.earthx_source_host (host, next_start) VALUES (p_key, clock_timestamp())
    ON CONFLICT (host) DO NOTHING;
    SELECT * INTO r FROM public.earthx_source_host h WHERE h.host = p_key FOR UPDATE;
    now_ts := clock_timestamp();
    DELETE FROM public.earthx_source_event e
    WHERE e.key = p_key AND e.at <= now_ts - make_interval(secs => p_window);
    INSERT INTO public.earthx_source_event (key, member, at) VALUES (p_key, p_member, now_ts);
    IF p_member IS NULL THEN
        SELECT count(*) INTO n FROM public.earthx_source_event e WHERE e.key = p_key;
    ELSE
        SELECT count(DISTINCT e.member) INTO n FROM public.earthx_source_event e WHERE e.key = p_key;
    END IF;
    opened := n > p_max AND (r.paused_until IS NULL OR r.paused_until <= now_ts);
    IF opened THEN
        UPDATE public.earthx_source_host h
        SET paused_at = now_ts, paused_until = now_ts + make_interval(secs => p_pause), updated_at = now_ts
        WHERE h.host = p_key;
        DELETE FROM public.earthx_source_event e WHERE e.key = p_key;
    END IF;
    RETURN QUERY SELECT n, opened;
END
$$;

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
