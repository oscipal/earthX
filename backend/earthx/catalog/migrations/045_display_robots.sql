-- The robots.txt of a host that refused the display step (adr/0039 §8.6; A3b F17, docs/plans/anzeige/a3b-stichprobe-uebersicht.md
-- §12).
--
-- One row per host whose robots.txt refused a probe or the tiles of a block in a run: the SHA-256 of that robots.txt
-- and when it was read. As long as a later run reads the same robots.txt, it asks the host nothing for an entry or
-- block that robots.txt refused; a changed one lets them be asked again, and the row goes once nothing is refused.
-- Only a host name and a hash: no address, no rule text.
--
-- Additive: no column or check of an earlier migration changes. The way back is `down/045_display_robots.sql`.
CREATE TABLE public.earthx_display_robots (
    host         text        COLLATE "C" PRIMARY KEY CHECK (host ~ '^[a-z0-9.-]{1,253}$'),
    fingerprint  text        NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
    refused_at   timestamptz NOT NULL
);
