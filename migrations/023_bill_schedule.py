"""#023 — bills.start_period + bills.one_time (a bill can have an exact due date).

Motivation: a bill was only "a day of the month, every month, forever". Home's
Add bill asks for an exact due date and whether the bill is one-time or
recurring, and that needs two facts the table couldn't hold:

  start_period  TEXT NULL                    the YYYY-MM the bill is first due;
                                             NULL = every month (every existing row)
  one_time      INTEGER NOT NULL DEFAULT 0   1 = due once, in start_period;
                                             0 = repeats monthly from start_period

The exact date is start_period + due_day, so it is stored once, not twice. A
recurring bill needs the start too: one first due Jan 15 but added in December
must not read as overdue (or be counted as owed) for December.

Which months a bill is due in is one rule, derivations.BILL_DUE_IN_SQL.

Schema only for the gate, gated by enumeration: no new table, no new rows, and
every existing bill reads NULL / 0 = "every month", exactly as before, so the
balance and every monthly total are byte-identical; the sole gate diff is
schema_version 22 -> 23 (notes/023-gate-expectation.seed.json).

Guarded-idempotent like every migration: each add is gated by a PRAGMA
table_info check, so re-running apply() is a clean no-op.
"""


def columns(conn, table):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def apply(conn):
    have = columns(conn, "bills")
    if "start_period" not in have:
        conn.execute("ALTER TABLE bills ADD COLUMN start_period TEXT")
    if "one_time" not in have:
        # A one-time bill always has its month. The row-level CHECK may name
        # start_period because it was added first.
        conn.execute(
            "ALTER TABLE bills ADD COLUMN one_time INTEGER NOT NULL DEFAULT 0 "
            "CHECK (one_time IN (0, 1) AND (one_time = 0 OR start_period IS NOT NULL))")
