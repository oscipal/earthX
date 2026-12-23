"""Make every stored key of the stack probe due for its next check (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §7, §11).

    python age.py

The steps ``revoke`` and ``outage`` of the overlay keys run it after they changed Silo: it moves ``checked_at`` and the
last try (``check_tried_at``) of every key 7 hours back, so the next ``GET /keys`` checks again at once, past the six
hours and the ten minutes of ``earthx.identity.keys``. Since M5-47 (steps ``renew`` and ``age``) it moves the first
rejection (``rejected_since``) back as well, so that the third rejected check lies past the 30 minutes of H23 = 1. The
periods in the code stay as they are; only the database of the probe changes, never a value of a key. Prints a count
only.
"""

from __future__ import annotations

import sys

import psycopg

AGE = "7 hours"


def main(argv: list[str]) -> int:
    if argv:
        print("usage: age.py", file=sys.stderr)
        return 2
    with psycopg.connect() as conn:
        aged = conn.execute(
            "UPDATE identity.user_key SET checked_at = now() - %s::interval, check_tried_at = now() - %s::interval,"
            " rejected_since = rejected_since - %s::interval"
            " WHERE checked_at IS NOT NULL OR check_tried_at IS NOT NULL",
            (AGE, AGE, AGE),
        ).rowcount
    print(f"ok age-keys: {aged} Key(s) um 7 h gealtert")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
