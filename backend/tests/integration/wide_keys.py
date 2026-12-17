"""The keys of the display tables as migration ``A23b`` will leave them (A23 F4, adr/0039 §19.5).

Migration ``057`` only adds the art next to the old keys, so an image of before A23 still runs. ``A23b``, a PR of its own
once every image is built again, takes the old keys away so that an entry may hold a block and a check per art. Until it
exists the tests of what the second block does apply the same statements to the connection of the test: the database of
the worker, rolled back with the test. ``A23b`` takes this over and the helper then goes.
"""

from __future__ import annotations

import psycopg

__all__ = ["WIDE_KEYS", "widen"]

WIDE_KEYS = """
DROP TRIGGER earthx_display_check_art ON public.earthx_display_check;
DROP FUNCTION public.earthx_display_check_art();

ALTER TABLE public.earthx_display_raster DROP CONSTRAINT earthx_display_raster_dataset_id_fkey;

ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_pkey;
ALTER TABLE public.earthx_listed_display DROP CONSTRAINT earthx_listed_display_dataset_art_key;
ALTER TABLE public.earthx_listed_display ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_pkey;
ALTER TABLE public.earthx_display_check DROP CONSTRAINT earthx_display_check_dataset_art_key;
ALTER TABLE public.earthx_display_check ADD PRIMARY KEY (dataset_id, art);

ALTER TABLE public.earthx_display_raster ADD COLUMN art text NOT NULL DEFAULT 'raster' CHECK (art = 'raster');
ALTER TABLE public.earthx_display_raster
    ADD CONSTRAINT earthx_display_raster_block_fkey FOREIGN KEY (dataset_id, art)
    REFERENCES public.earthx_listed_display (dataset_id, art) ON DELETE CASCADE NOT VALID;
"""


def widen(conn: psycopg.Connection) -> None:
    conn.execute(WIDE_KEYS)
