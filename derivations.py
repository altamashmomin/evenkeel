"""Canonical read-time financial derivations shared by every surface."""

import json
import re
from datetime import date, datetime, timedelta, timezone


def round_ratio(numerator, denominator):
    """Round a positive rational to nearest integer, ties to even, no floats."""
    quotient, remainder = divmod(numerator, denominator)
    doubled = remainder * 2
    if doubled < denominator:
        return quotient
    if doubled > denominator:
        return quotient + 1
    return quotient + (quotient % 2)


def compute_balance(db, as_of=None):
    """Return the two-member balance in integer cents from normalized splits.

    This preserves the deployed closed-form semantics. General pairwise N-member
    balances remain a separate design increment; this function does not pretend
    the current settlement presentation supports them. ``as_of`` is an optional
    inclusive ISO date used by settle_up so its amount and coverage window agree.

    The direction='out' filter is defense-in-depth, not the only guard:
    inflows never get split rows (INCOME-DESIGN invariant 1), so the join
    already excludes them structurally. INCOME-DESIGN states the rule in
    words too ("the balance computation ignores them entirely") — this
    is that sentence enforced explicitly rather than left as an emergent
    property of a separate table staying empty.
    """
    members = db.execute(
        "SELECT id, username, display_name FROM members WHERE active = 1 ORDER BY id"
    ).fetchall()
    if len(members) < 2:
        return {"state": "waiting", "amount_cents": 0, "members": members}
    first, second = members[0], members[1]
    net_cents = 0  # positive => second owes first
    date_clause = " AND t.txn_date <= ?" if as_of is not None else ""
    params = (as_of,) if as_of is not None else ()
    rows = db.execute(
        """SELECT t.amount_cents, t.paid_by, s.member_id, s.share_bp
           FROM transactions t
           JOIN splits s ON s.transaction_id = t.id
           WHERE s.member_id != t.paid_by AND t.direction = 'out'
               AND t.is_transfer = 0""" + date_clause,
        params).fetchall()
    for row in rows:
        owed_cents = round_ratio(row["amount_cents"] * row["share_bp"], 10000)
        if row["paid_by"] == first["id"] and row["member_id"] == second["id"]:
            net_cents += owed_cents
        elif row["paid_by"] == second["id"] and row["member_id"] == first["id"]:
            net_cents -= owed_cents
    if net_cents == 0:
        return {"state": "settled", "amount_cents": 0, "members": members}
    ower, owed = (second, first) if net_cents > 0 else (first, second)
    return {
        "state": "owing",
        "amount_cents": abs(net_cents),
        "ower": ower,
        "owed": owed,
        "members": members,
    }


def settle_breakdown(db, as_of=None):
    """Explain the who-owes-whom balance line by line — the settle-up screen's
    'why is it this amount' (transparency over compute_balance, so either
    member can audit the figure).

    The authoritative number comes straight from `compute_balance` — this
    function never recomputes it, so /api/balance and the breakdown can NEVER
    disagree by construction. What it adds is the itemization: the UNSETTLED
    shared expenses making up that number — shared outflows one member fronted
    a share of, not yet closed by a settlement (no incoming 'settles' link),
    excluding settlement rows themselves. Each is a signed line (+ => `second`
    owes `first`), using compute_balance's exact per-row rounding.

    The reconciliation guard is `carryover_cents`: signed_balance minus the sum
    of the open lines. On clean data — every settlement made through settle_up,
    which links the rows it closes — the open lines ARE the whole balance and
    carryover is exactly 0. It goes non-zero only when history the links don't
    cover exists (legacy settlements from before the links table, or rows
    settled outside the verb); there it honestly carries that residual so
    lines + carryover always equal the balance to the cent, instead of the
    itemization silently over-counting. `as_of` flows through to
    compute_balance so the window matches.

    Definition of 'unsettled' is date-proof: 'not covered by a settles link',
    exactly what settle_up records when it closes the books — a backdated
    expense or same-day tie can't confuse it. Reads transactions/splits/links
    only via the splits INNER JOIN, so an inflow can't reach it (tripwire-safe
    for the same structural reason as compute_balance; test_income_isolation
    carries the deliberately-mis-split guard). Integer cents throughout."""
    bal = compute_balance(db, as_of)
    members = bal["members"]
    if len(members) < 2:
        return {"state": "waiting", "amount_cents": 0, "members": members,
                "ower": None, "owed": None, "lines": [],
                "owed_to_first_cents": 0, "owed_to_second_cents": 0,
                "carryover_cents": 0}
    first, second = members[0], members[1]
    # signed_balance in compute_balance's convention: + => second owes first.
    signed_balance = 0
    if bal["state"] == "owing":
        signed_balance = (bal["amount_cents"]
                          if bal["ower"]["id"] == second["id"]
                          else -bal["amount_cents"])
    date_clause = " AND t.txn_date <= ?" if as_of is not None else ""
    params = (as_of,) if as_of is not None else ()
    rows = db.execute(
        """SELECT t.id, t.txn_date, t.description, t.amount_cents, t.category,
                  t.paid_by, s.member_id, s.share_bp
           FROM transactions t
           JOIN splits s ON s.transaction_id = t.id
           WHERE s.member_id != t.paid_by AND t.direction = 'out'
               AND t.source != 'settlement' AND t.is_transfer = 0
               AND NOT EXISTS (
                   SELECT 1 FROM links l
                   WHERE l.link_type = 'settles' AND l.to_id = t.id)"""
        + date_clause + " ORDER BY t.txn_date DESC, t.id DESC",
        params).fetchall()
    lines, owed_to_first, owed_to_second = [], 0, 0
    for row in rows:
        owed_cents = round_ratio(row["amount_cents"] * row["share_bp"], 10000)
        if row["paid_by"] == first["id"] and row["member_id"] == second["id"]:
            signed = owed_cents
            owed_to_first += owed_cents
        elif row["paid_by"] == second["id"] and row["member_id"] == first["id"]:
            signed = -owed_cents
            owed_to_second += owed_cents
        else:
            continue  # a share not between the two active members: not a debt
        lines.append({
            "transaction_id": row["id"], "date": row["txn_date"],
            "description": row["description"], "category": row["category"],
            "amount_cents": row["amount_cents"], "paid_by": row["paid_by"],
            "share_bp": row["share_bp"], "owed_cents": signed,
        })
    carryover_cents = signed_balance - (owed_to_first - owed_to_second)
    return {
        "state": bal["state"],
        "amount_cents": bal["amount_cents"],
        "members": members,
        "ower": bal.get("ower"),
        "owed": bal.get("owed"),
        "owed_to_first_cents": owed_to_first,
        "owed_to_second_cents": owed_to_second,
        "carryover_cents": carryover_cents,
        "lines": lines,
    }


def settlement_history(db, limit=5):
    """The household's most recent settle-ups, newest first: what the landing
    page's "last settled" line and the settle dialog's Undo read.

    One row per settlement transaction (source='settlement'), with how it
    happened: 'already_even' when settle_up's audit row says so (the "we
    were already square" record), else 'paid' (every settlement from before
    that option existed reads as paid, which is what they were). `owed` is
    the member the settlement credited: the active member who isn't the
    settlement's payer. `is_latest` marks the only one the UI offers to undo,
    since undoing an older one while a newer one stands is confusing (it is
    still possible from Activity: deleting any settlement reopens its rows).

    Settlement rows only, so no inflow can reach it (an inflow is never
    source='settlement'). Integer cents. Pure read."""
    limit = max(1, min(int(limit or 5), 50))
    members = db.execute(
        "SELECT id, display_name FROM members WHERE active = 1 ORDER BY id"
    ).fetchall()
    rows = db.execute(
        """SELECT t.id, t.txn_date, t.amount_cents, t.paid_by, t.description,
                  (SELECT a.detail_json FROM audit_log a
                    WHERE a.action = 'settle_up'
                      AND a.target = 'transaction:' || t.id
                    ORDER BY a.id DESC LIMIT 1) AS detail_json,
                  (SELECT COUNT(*) FROM links l
                    WHERE l.link_type = 'settles' AND l.from_id = t.id) AS covers
           FROM transactions t
           WHERE t.source = 'settlement' AND t.direction = 'out'
           ORDER BY t.txn_date DESC, t.id DESC
           LIMIT ?""", (limit,)).fetchall()
    out = []
    for i, r in enumerate(rows):
        method, note = "paid", None
        if r["detail_json"]:
            try:
                detail = json.loads(r["detail_json"])
            except ValueError:
                detail = {}
            if detail.get("method") == "already_even":
                method = "already_even"
            note = detail.get("note") or None
        owed = next((m for m in members if m["id"] != r["paid_by"]), None)
        out.append({
            "transaction_id": r["id"], "date": r["txn_date"],
            "amount_cents": r["amount_cents"], "paid_by": r["paid_by"],
            "owed": owed["id"] if owed else None,
            "method": method, "note": note, "covers": r["covers"],
            "is_latest": i == 0,
        })
    return out


def spending_summary(db, month=None):
    """Net spend by month/category: outflows minus the refunds that reverse
    them, excluding settlement transactions.

    Two legs, netted in SQL. Every non-settlement direction='out' row adds
    to its category's spend; every direction='in' income_type='refund' row
    subtracts from its category's spend in the month it lands. INCOME-DESIGN
    decided refunds are cost reversals, not income — a returned air fryer
    un-spends its category. The dip is deliberately NOT clamped: a refund
    landing a month after the purchase can push a category (or the month
    total) negative, which is true and occasionally surprising, and honest
    category analytics is the whole point.

    Only income_type='refund' nets. This is why spending_summary is EXEMPT
    in the derivation tripwire — it is the one *spend* derivation that reads
    inflows on purpose — but the exemption is bounded: a paycheck, gift,
    transfer, or unclassified inflow must never touch spend. The tripwire
    can no longer prove that for this function (it's exempt), so
    test_income_isolation carries the guard instead, with fixtures that put
    every non-refund inflow type in a spent category and assert the total
    doesn't move. Every other inflow still contributes nothing here.
    """
    month_clause = " AND substr(txn_date, 1, 7) = ?" if month is not None else ""
    params = []
    if month is not None:
        params.extend([month, month])  # one per leg of the UNION
    rows = db.execute(
        f"""SELECT month, category, SUM(signed_cents) AS total_cents FROM (
                SELECT substr(txn_date, 1, 7) AS month, category,
                       amount_cents AS signed_cents
                  FROM transactions
                 WHERE source != 'settlement' AND direction = 'out'
                       AND is_transfer = 0{month_clause}
                UNION ALL
                SELECT substr(txn_date, 1, 7) AS month, category,
                       -amount_cents AS signed_cents
                  FROM transactions
                 WHERE direction = 'in' AND income_type = 'refund'
                       AND is_transfer = 0{month_clause}
            )
            GROUP BY month, category
            ORDER BY month, total_cents DESC, category""",
        params,
    ).fetchall()
    summaries = {}
    if month is not None:
        summaries[month] = {"total_cents": 0, "by_category": []}
    for row in rows:
        entry = summaries.setdefault(
            row["month"], {"total_cents": 0, "by_category": []})
        entry["total_cents"] += row["total_cents"]
        entry["by_category"].append({
            "category": row["category"],
            "amount_cents": row["total_cents"],
        })
    return summaries


def income_summary(db, month=None):
    """Income and cash-flow aggregates — the ONE derivation that counts
    inflows (every other filters them out; this is where they belong).

    Each field declares which types it counts (INCOME-DESIGN invariant 3):
    gross_inflows is every 'in' row; true_income is paycheck rows only —
    refunds, transfers, gifts, and unclassified are money in but not income
    earned; net_cash_flow is true_income minus the same spend total
    spending_summary computes (one named function, every surface); the
    unclassified count is the tag-me nudge. All integer cents. savings_rate
    is the single intentional exception — a display ratio, not money, so a
    float is idiomatic here — guarded to None when there's no income to
    divide by.

    `month` None means all-time (no clock read, so this stays deterministic
    and callable as income_summary(db)); a YYYY-MM string scopes every
    field to that month, which is what the dashboard card passes. A
    trailing-window form (`months_back`, for the scenarios "measured
    income" average) is deferred to the increment that needs it.
    """
    clause = " AND substr(txn_date, 1, 7) = ?" if month is not None else ""
    params = (month,) if month is not None else ()
    row = db.execute(
        """SELECT
               COALESCE(SUM(amount_cents), 0) AS gross,
               COALESCE(SUM(CASE WHEN income_type = 'paycheck'
                                 THEN amount_cents ELSE 0 END), 0) AS true_income,
               COALESCE(SUM(CASE WHEN income_type = 'unclassified'
                                 THEN 1 ELSE 0 END), 0) AS unclassified
           FROM transactions
           WHERE direction = 'in' AND is_transfer = 0""" + clause, params).fetchone()
    gross_cents = row["gross"]
    true_income_cents = row["true_income"]

    if month is not None:
        spend_cents = spending_summary(db, month)[month]["total_cents"]
    else:
        spend_cents = sum(m["total_cents"] for m in spending_summary(db).values())
    net_cash_flow_cents = true_income_cents - spend_cents

    savings_rate = (None if true_income_cents == 0
                    else round(net_cash_flow_cents / true_income_cents, 4))
    return {
        "gross_inflows_cents": gross_cents,
        "true_income_cents": true_income_cents,
        "month_spend_cents": spend_cents,
        "net_cash_flow_cents": net_cash_flow_cents,
        "savings_rate": savings_rate,
        "unclassified_count": row["unclassified"],
    }


def _month_window(anchor, months_back):
    """The list of 'YYYY-MM' strings ending at `anchor` (inclusive), going
    back `months_back` months, in chronological order. Pure integer math on
    a months-since-year-zero index, so it crosses year boundaries correctly
    and reads no clock — the same window every run, which is what keeps the
    trend derivations deterministic and gate-stable."""
    year, month = (int(part) for part in anchor.split("-"))
    end = year * 12 + (month - 1)
    return [f"{i // 12:04d}-{i % 12 + 1:02d}"
            for i in range(end - months_back + 1, end + 1)]


def _latest_data_month(db):
    """The most recent 'YYYY-MM' present in transactions, or None when there
    are none. A plumbing helper (leading underscore) — deliberately not a
    tripwire-checked 'aggregate': its answer legitimately depends on data
    extent, inflows included."""
    row = db.execute(
        "SELECT MAX(substr(txn_date, 1, 7)) AS month FROM transactions").fetchone()
    return row["month"]


def _monthly_series(db, metric_fn, months_back=6, anchor=None):
    """Map a per-month derivation over a trailing window — the shared trend
    engine every *_trend derivation (income now, category/savings-rate/…
    later) is built on, so month bucketing lives and is tested in one place.

    `metric_fn(db, month)` is called for each of the `months_back` months
    ending at `anchor`, chronological order, its dict merged under a 'month'
    key. `anchor` defaults to the latest month with data (clock-free and
    deterministic; the endpoint passes the month the client is viewing).
    Empty months are included — metric_fn returns its own zero-state — so a
    chart gets a continuous monthly axis rather than gaps. Private (leading
    underscore) on purpose: it takes a callable, not just `db`, so it is not
    one of the tripwire's income-ignoring aggregates; the *_trend functions
    that wrap it declare their own tripwire status.
    """
    if anchor is None:
        anchor = _latest_data_month(db)
    if anchor is None:
        return []  # no data at all — an empty series, not a window of zeros
    return [{"month": month, **metric_fn(db, month)}
            for month in _month_window(anchor, months_back)]


def income_trend(db, months_back=6, anchor=None):
    """Per-month income vs. net spend over a trailing window — the analytics
    chart's data source (INCOME-DESIGN). Each entry is `income_summary` for
    that month, so every field means exactly what it does on the dashboard
    card and refund netting flows through `month_spend_cents`/
    `net_cash_flow_cents` identically. EXEMPT in the derivation tripwire for
    the same reason income_summary is — counting inflows is its whole job."""
    return _monthly_series(db, income_summary, months_back, anchor)


def category_trend(db, category, months_back=6, anchor=None):
    """Per-month NET spend for one category over a trailing window, with a
    trailing 3-month rolling average and month-over-month delta (increment
    8, the first deeper-analytics brick).

    Rides `_monthly_series` (increment 6's engine) over `spending_summary`
    — the "pass a different metric_fn" pattern — so refund netting applies
    to this category exactly as it does everywhere else: a refund tagged to
    this category dips this line in the month it lands, and the dip is not
    clamped. Rolling average uses `round_ratio` (integer cents, ties to
    even) over the trailing up-to-3 in-window months, so it warms up over
    the first two; MoM delta is the exact difference from the prior in-window
    month (None for the first, which has no in-window predecessor).

    EXEMPT in the tripwire for the same reason `spending_summary` is — it
    reads inflows on purpose (refund netting, via that function), bounded to
    refunds only; and it needs a `category` argument, so it is not a bare
    db-aggregate the tripwire could call with just `db`.
    """
    def month_metric(conn, month):
        by_cat = spending_summary(conn, month)[month]["by_category"]
        entry = next((c for c in by_cat if c["category"] == category), None)
        return {"spend_cents": entry["amount_cents"] if entry else 0}

    series = _monthly_series(db, month_metric, months_back, anchor)
    for i, entry in enumerate(series):
        window = [e["spend_cents"] for e in series[max(0, i - 2):i + 1]]
        entry["rolling_avg_cents"] = round_ratio(sum(window), len(window))
        entry["mom_delta_cents"] = (
            None if i == 0 else entry["spend_cents"] - series[i - 1]["spend_cents"])
    return series


def anomaly_flags(db, month=None, threshold_pct=50, min_delta_cents=2000):
    """Categories spending unusually high THIS month vs their recent norm
    (analytics Tier B #15): flag a category whose `month` spend is at least
    `threshold_pct`% above its trailing 3-month average (the 3 months BEFORE
    `month` — an EXCLUSIVE baseline, so it's 'vs recent norm', not a dampened
    self-average). A passive 'heads-up', not an authority.

    Two guards against noise: the baseline must be positive, and the absolute
    jump must clear `min_delta_cents` (default $20) — so a tiny category going
    $2→$8 (300%!) doesn't spam a flag. pct_over is integer, ties-even
    (`round_ratio`), float-free.

    Reads spending_summary, so category spend is refund-NETTED — EXEMPT in the
    tripwire for the same bounded reason category_trend/spending_summary are (it
    reads refund inflows on purpose; a refund can legitimately clear an anomaly).
    `month` defaults to the latest data month (deterministic, clock-free, so
    it's callable bare); the endpoint passes the viewed month. Integer cents;
    biggest overage first."""
    if month is None:
        month = _latest_data_month(db)
    if month is None:
        return []
    window = _month_window(month, 4)            # 3 baseline months + `month`
    baseline_months, current_month = window[:3], window[3]
    spend = {}                                  # category -> {ym: cents}
    for m in window:
        for c in spending_summary(db, m)[m]["by_category"]:
            spend.setdefault(c["category"], {})[m] = c["amount_cents"]
    out = []
    for category, by_month in spend.items():
        current = by_month.get(current_month, 0)
        baseline = round_ratio(
            sum(by_month.get(m, 0) for m in baseline_months), len(baseline_months))
        delta = current - baseline
        if baseline <= 0 or delta < min_delta_cents:
            continue
        pct_over = round_ratio(delta * 100, baseline)
        if pct_over < threshold_pct:
            continue
        out.append({
            "category": category, "month": current_month,
            "current_cents": current, "baseline_cents": baseline,
            "delta_cents": delta, "pct_over": pct_over,
        })
    out.sort(key=lambda a: a["pct_over"], reverse=True)
    return out


# Which months a bill is due in (migration #023), as one SQL condition with the
# period bound twice (bill_due_in is the same rule for a row in hand). No start
# month = every month, the meaning every pre-#023 bill keeps; a one-time bill is
# due only in its month; a recurring one from its start month on. Column names
# are unqualified: only `bills` has them.
BILL_DUE_IN_SQL = ("(start_period IS NULL OR start_period = ? "
                   "OR (one_time = 0 AND start_period < ?))")


def bill_due_in(bill, period):
    """BILL_DUE_IN_SQL for a bill row already in hand."""
    start = bill["start_period"]
    return (start is None or start == period
            or (not bill["one_time"] and start < period))


def bill_period(bill, period):
    """The month a payment of `bill` belongs to when a caller means `period`:
    a one-time bill only has its own month."""
    return bill["start_period"] if bill["one_time"] else period


def upcoming_bills(db, period=None):
    """Every active bill still to be paid, once each, seen from `period` (the
    viewer's current month) and sorted by its real due date — Home's "Coming
    up". For each bill the row is:
      - this month's occurrence, if it's due this month;
      - a one-time bill's own date, whenever that is: an unpaid one from an
        earlier month stays (still owed) until it's paid or deleted;
      - a recurring bill's first date, if it hasn't started yet.
    A bill already paid for that month is left out. A recurring bill's unpaid
    EARLIER months are not carried, as before.

    Reads bills and bill_payments, never transactions. `period` defaults to
    None (returns []) purely so the tripwire can call it bare. Integer cents;
    stores nothing."""
    if period is None:
        return []
    paid = {(r["bill_id"], r["period"]) for r in db.execute(
        "SELECT bill_id, period FROM bill_payments")}
    out = []
    for b in db.execute("SELECT * FROM bills WHERE active = 1"):
        p = period if bill_due_in(b, period) else b["start_period"]
        if (b["id"], p) in paid:
            continue
        out.append({
            "bill_id": b["id"], "name": b["name"], "category": b["category"],
            "amount_cents": b["amount_cents"], "due_day": b["due_day"],
            "period": p, "one_time": bool(b["one_time"]),
            "due_date": _clamped_due_date(p, b["due_day"]).isoformat(),
        })
    out.sort(key=lambda r: (r["due_date"], r["name"]))
    return out


def bill_variance(db, period=None):
    """Defined bill amount vs what was actually paid, per active bill, for a
    period (analytics #12): each bill's defined amount, the actual amount of
    the transaction that paid it this period (bill_payments → transactions),
    and the variance (actual − defined; positive = over budget). Unpaid bills
    report actual/variance = None. Surfaces 'Electric was $12 over its usual
    $90'.

    Bill payments are OUTFLOWS, so this never reads inflows — NOT
    tripwire-exempt. `period` defaults to None (which matches no payment, so
    every bill reads unpaid) purely so the tripwire can call it with just
    `db`; real callers always pass a period."""
    rows = db.execute(
        f"""SELECT b.id, b.name, b.amount_cents AS defined_cents, b.due_day,
                  b.category, t.amount_cents AS actual_cents
           FROM bills b
           LEFT JOIN bill_payments bp ON bp.bill_id = b.id AND bp.period = ?
           LEFT JOIN transactions t ON t.id = bp.txn_id
           WHERE b.active = 1 AND {BILL_DUE_IN_SQL}
           ORDER BY b.due_day, b.name""", (period, period, period)).fetchall()
    out = []
    for r in rows:
        actual = r["actual_cents"]
        out.append({
            "bill_id": r["id"], "name": r["name"], "due_day": r["due_day"],
            "category": r["category"],
            "defined_cents": r["defined_cents"],
            "actual_cents": actual,
            "variance_cents": None if actual is None else actual - r["defined_cents"],
            "paid": actual is not None,
        })
    return out


LINK_WINDOW_DAYS = 10


def _period_bounds(period):
    """First and last calendar date of a YYYY-MM period. Pure date math."""
    first = _clamped_due_date(period, 1)
    return first, _clamped_due_date(period, 31)


def bill_link_options(db, bill_id=None, period=None, limit=20):
    """The charges a person could link to a bill for a period (the Mark paid
    dialog's "Paid from the bank? Pick the charge" list): outflows dated from
    LINK_WINDOW_DAYS before the period's first day to LINK_WINDOW_DAYS after
    its last (rent for November is often paid in late October), that are not
    a settlement, not marked as a transfer, not a bill transaction Ledger
    logged itself, and not already linked to any bill.

    Ranked closest amount first (to the bill's usual amount), then closest to
    the bill's due date, then newest. Each row carries its distance on both
    axes so a caller can say "exact amount" without redoing the math.

    Reads OUTFLOWS only (direction = 'out'), so it is not tripwire-exempt.
    Both arguments default to None (which returns []) purely so the tripwire
    can call it with just `db`; real callers always pass them. Integer cents
    throughout; stores nothing."""
    if bill_id is None or period is None:
        return []
    bill = db.execute(
        "SELECT id, amount_cents, due_day FROM bills WHERE id = ? AND active = 1",
        (bill_id,)).fetchone()
    if bill is None:
        return []
    first, last = _period_bounds(period)
    start = first - timedelta(days=LINK_WINDOW_DAYS)
    end = last + timedelta(days=LINK_WINDOW_DAYS)
    due = _clamped_due_date(period, bill["due_day"])
    rows = db.execute(
        """SELECT t.id, t.txn_date, t.amount_cents, t.description, t.category,
                  t.source
           FROM transactions t
           WHERE t.direction = 'out' AND t.is_transfer = 0
             AND t.source NOT IN ('settlement', 'bill')
             AND t.txn_date BETWEEN ? AND ?
             AND NOT EXISTS (SELECT 1 FROM bill_payments bp
                             WHERE bp.txn_id = t.id)""",
        (start.isoformat(), end.isoformat())).fetchall()
    out = []
    for r in rows:
        days = (date.fromisoformat(r["txn_date"]) - due).days
        out.append({
            "txn_id": r["id"], "txn_date": r["txn_date"],
            "amount_cents": r["amount_cents"], "description": r["description"],
            "category": r["category"], "source": r["source"],
            "amount_diff_cents": r["amount_cents"] - bill["amount_cents"],
            "days_from_due": days,
        })
    out.sort(key=lambda o: (abs(o["amount_diff_cents"]), abs(o["days_from_due"]),
                            -o["txn_id"]))
    return out if limit is None else out[:limit]


LOOKS_PAID_DAYS = 10
LOOKS_PAID_TOLERANCE_BP = 5000   # ±50% of the usual amount, on a merchant/name match


def _name_overlap(bill_name, merchant_key):
    """True when the bill's normalized name and a charge's merchant key share
    a meaningful word (≥ 4 letters) — 'Electric & gas (Public Grid)' vs
    'PUBLIC GRID ENERGY'. Conservative: short words never match."""
    bill_words = {w for w in _normalize_merchant(bill_name).split() if len(w) >= 4}
    return bool(bill_words & {w for w in merchant_key.split() if len(w) >= 4})


def bill_payment_candidates(db, period=None):
    """For each active bill NOT yet paid for `period`, the one synced charge
    that most likely paid it — the Calendar's "Looks paid: Oct 30, $2,400.
    Link it?" chip. A SUGGESTION only: nothing here writes, and the chip's
    tap goes through link_bill_payment's own checks and a confirm.

    The pool is bill_link_options (unlinked outflows, never a settlement,
    transfer or Ledger-logged bill transaction) narrowed to within
    LOOKS_PAID_DAYS of the bill's due date. A charge qualifies when:
      - its amount equals the bill's usual amount to the cent ("exact
        amount"), or
      - its merchant matches the charge linked to this bill last time
        ("same as last time") or shares a word with the bill's name ("name
        match"), AND its amount is within ±50% of the usual (utilities vary).
    Ranked: same-as-last-time, then name match, then exact amount; ties by
    amount closeness, then distance from the due date. Each charge is offered
    to at most one bill (best pairs first), so two bills never claim the same
    debit.

    Reads OUTFLOWS only. `period` defaults to None (returns []) purely so the
    tripwire can call it bare; real callers pass a month. Stores nothing."""
    if period is None:
        return []
    bills = db.execute(
        f"""SELECT b.id, b.name, b.amount_cents, b.due_day FROM bills b
           WHERE b.active = 1 AND {BILL_DUE_IN_SQL} AND NOT EXISTS (
               SELECT 1 FROM bill_payments bp
               WHERE bp.bill_id = b.id AND bp.period = ?)
           ORDER BY b.due_day, b.name""", (period, period, period)).fetchall()
    pairs = []
    for bill in bills:
        last = db.execute(
            """SELECT t.description FROM bill_payments bp
               JOIN transactions t ON t.id = bp.txn_id
               WHERE bp.bill_id = ? AND bp.period < ? AND t.source != 'bill'
                 AND t.direction = 'out'
               ORDER BY bp.period DESC LIMIT 1""", (bill["id"], period)).fetchone()
        last_key = _normalize_merchant(last["description"]) if last else ""
        usual = bill["amount_cents"]
        for o in bill_link_options(db, bill["id"], period, limit=None):
            if abs(o["days_from_due"]) > LOOKS_PAID_DAYS:
                continue
            key = _normalize_merchant(o["description"])
            same = bool(last_key) and key == last_key
            named = bool(key) and _name_overlap(bill["name"], key)
            exact = o["amount_diff_cents"] == 0
            near = abs(o["amount_diff_cents"]) * 10000 <= usual * LOOKS_PAID_TOLERANCE_BP
            if not (exact or ((same or named) and near)):
                continue
            reason = ("same as last time" if same else
                      "name match" if named else "exact amount")
            rank = 0 if same else 1 if named else 2
            pairs.append(((rank, abs(o["amount_diff_cents"]), abs(o["days_from_due"]),
                           -o["txn_id"], bill["id"]), bill, o, reason))
    pairs.sort(key=lambda p: p[0])
    taken_bills, taken_txns, out = set(), set(), []
    for _, bill, o, reason in pairs:
        if bill["id"] in taken_bills or o["txn_id"] in taken_txns:
            continue
        taken_bills.add(bill["id"])
        taken_txns.add(o["txn_id"])
        out.append({
            "bill_id": bill["id"], "name": bill["name"],
            "txn_id": o["txn_id"], "txn_date": o["txn_date"],
            "amount_cents": o["amount_cents"], "description": o["description"],
            "amount_diff_cents": o["amount_diff_cents"], "reason": reason,
        })
    out.sort(key=lambda c: (c["bill_id"]))
    return out


def cash_flow_forecast(db, period=None, current=None):
    """Projected month-end NET CASH FLOW for `period` — a conservative floor
    (analytics Tier B #14): where this month lands if the only thing left to
    happen is the bills still unpaid.

    net_so_far = income_summary(period).net_cash_flow (true income − spend,
    month-to-date, refund-netted). bills_remaining = this period's active bills
    NOT yet paid (from bill_variance) — the known upcoming OUTFLOWS. When
    `period` is the `current` month, one-time bills from an earlier month that
    are still unpaid (from upcoming_bills) count too: they are owed now. Any
    other month leaves them out, so browsing ahead never counts one twice.
    projected_net = net_so_far − bills_remaining.

    Deliberately a FLOOR, and honest about its limits:
    - It does NOT assume any not-yet-landed paycheck (income cadence isn't
      modelled — income_rules don't encode it), so real month-end is usually
      BETTER than this. Bills-only was the design call.
    - It is NET FLOW (in − out), NOT an account balance — the app tracks no cash
      balance.
    - Goals are excluded: contributions aren't scheduled, so nothing to project.

    EXEMPT in the derivation tripwire like income_summary — net cash flow counts
    income by construction; the bills half is separately guarded (bill_variance
    is itself tripwire-checked). Integer cents; the endpoint renders
    {cents, display}. `period` defaults to None (all-time, matching
    income_summary) purely so it's callable bare; real callers pass a month."""
    inc = income_summary(db, period)
    net_so_far = inc["net_cash_flow_cents"]
    carried = ([b for b in upcoming_bills(db, period) if b["period"] < period]
               if period == current else [])
    remaining = [{"bill_id": b["bill_id"], "name": b["name"], "due_day": b["due_day"],
                  "due_date": b["due_date"], "amount_cents": b["amount_cents"]}
                 for b in carried]
    remaining += [{"bill_id": b["bill_id"], "name": b["name"], "due_day": b["due_day"],
                   "due_date": (_clamped_due_date(period, b["due_day"]).isoformat()
                                if period else None),
                   "amount_cents": b["defined_cents"]}
                  for b in sorted((b for b in bill_variance(db, period) if not b["paid"]),
                                  key=lambda b: (b["due_day"], b["name"]))]
    bills_remaining_cents = sum(b["amount_cents"] for b in remaining)
    return {
        "period": period,
        "income_so_far_cents": inc["true_income_cents"],
        "spend_so_far_cents": inc["month_spend_cents"],
        "net_so_far_cents": net_so_far,
        "bills_remaining": remaining,
        "bills_remaining_cents": bills_remaining_cents,
        "projected_net_cents": net_so_far - bills_remaining_cents,
    }


def goal_pace(db, as_of=None):
    """Per-goal completion-date projection at the LIFETIME-AVERAGE contribution
    rate (analytics Tier B #16): net saved ÷ days since the first contribution
    (measured to `as_of`) → a daily rate → the date the remaining amount is
    covered, compared against the goal's target_date.

    `amount_cents` is signed, so `saved` is NET of withdrawals and the rate
    reflects real progress. Float-free: days-to-go and the monthly rate use
    `round_ratio`. Status per goal:
      - complete   — saved ≥ target already
      - on_track   — has a target_date and projected ≤ it
      - behind     — has a target_date and projected is later
      - projected  — no target_date, just a projected date
      - no_pace    — can't project (no net progress, no contributions, or the
                     contribution span is under a day) — projected_date null
    `as_of` defaults to the latest contribution date (deterministic, clock-free,
    so it's callable bare and the tripwire can run it); the endpoint passes
    today. Reads goals + goal_contributions only — never transactions — so an
    inflow can't touch it (NOT tripwire-exempt; it passes trivially). Money is
    integer cents; the endpoint renders {cents, display}."""
    if as_of is None:
        row = db.execute("SELECT MAX(c_date) AS d FROM goal_contributions").fetchone()
        as_of = (row["d"] or "")[:10] or None
    ref = date.fromisoformat(as_of) if as_of else None
    goals = db.execute(
        "SELECT id, name, target_cents, target_date FROM goals "
        "ORDER BY created_at, id").fetchall()
    out = []
    for g in goals:
        contribs = db.execute(
            "SELECT amount_cents, c_date FROM goal_contributions "
            "WHERE goal_id = ? ORDER BY c_date", (g["id"],)).fetchall()
        saved = sum(c["amount_cents"] for c in contribs)
        target = g["target_cents"]
        remaining = target - saved
        entry = {
            "goal_id": g["id"], "name": g["name"], "target_cents": target,
            "saved_cents": saved, "remaining_cents": max(0, remaining),
            "target_date": g["target_date"], "monthly_rate_cents": None,
            "projected_date": None, "status": None,
        }
        if remaining <= 0:
            entry["status"] = "complete"
        elif saved <= 0 or not contribs or ref is None:
            entry["status"] = "no_pace"          # no net progress to extrapolate
        else:
            span_days = (ref - date.fromisoformat(contribs[0]["c_date"][:10])).days
            if span_days < 1:
                entry["status"] = "no_pace"       # not a measurable period yet
            else:
                days_to_go = round_ratio(remaining * span_days, saved)
                entry["monthly_rate_cents"] = round_ratio(saved * 30, span_days)
                entry["projected_date"] = (ref + timedelta(days=days_to_go)).isoformat()
                entry["status"] = (
                    "projected" if not g["target_date"]
                    else "on_track" if entry["projected_date"] <= g["target_date"][:10]
                    else "behind")
        out.append(entry)
    return out


def member_breakdown(db, month=None):
    """Per-member shared-expense breakdown for a month (analytics #11): how
    much each person PAID for shared expenses (fronted the money) versus
    their OWED fair share (from basis-point splits), and the net
    (paid − owed; positive = they're owed). Complements `compute_balance`,
    which gives only the single net pair, with the per-person composition —
    and the nets sum to zero, same conservation the balance rests on.

    Shared OUTFLOWS only: inflows never carry split rows and the query
    filters `direction='out'`, so income can't touch this — NOT
    tripwire-exempt, and the tripwire proves an added inflow leaves it
    unchanged (`month` defaults so it's callable with just `db`).
    Active members only, like the balance.

    Rounding matches `compute_balance` exactly so the two surfaces never
    disagree on the pairwise figure: within each transaction only the
    non-payer shares are rounded (`round_ratio`), and the PAYER absorbs the
    residual (`amount − Σ others`). Rounding every share independently would
    leak up to a cent into the payer's net, breaking the conservation
    (per-member nets sum to zero) this derivation and the balance both rest on."""
    members = db.execute(
        "SELECT id, username, display_name FROM members WHERE active = 1 ORDER BY id"
    ).fetchall()
    paid = {m["id"]: 0 for m in members}
    owed = {m["id"]: 0 for m in members}
    clause = " AND substr(t.txn_date, 1, 7) = ?" if month is not None else ""
    params = (month,) if month is not None else ()
    rows = db.execute(
        """SELECT t.id AS tid, t.amount_cents, t.paid_by, s.member_id, s.share_bp
           FROM transactions t JOIN splits s ON s.transaction_id = t.id
           WHERE t.direction = 'out' AND t.is_transfer = 0""" + clause,
        params).fetchall()
    # Group splits per transaction so the payer can take the rounding residual.
    txns = {}
    for r in rows:
        t = txns.setdefault(
            r["tid"], {"amount": r["amount_cents"], "payer": r["paid_by"], "splits": []})
        t["splits"].append((r["member_id"], r["share_bp"]))
    for t in txns.values():
        payer = t["payer"]
        if payer in paid:
            paid[payer] += t["amount"]
        others_owed = 0  # Σ of the rounded non-payer shares this transaction
        payer_is_split = False
        for member_id, share_bp in t["splits"]:
            if member_id == payer:
                payer_is_split = True
                continue
            share = round_ratio(t["amount"] * share_bp, 10000)
            others_owed += share
            if member_id in owed:
                owed[member_id] += share
        # The payer's fair share is the residual, so per-txn shares sum to the
        # whole — the exact complement compute_balance leaves implicit.
        if payer_is_split and payer in owed:
            owed[payer] += t["amount"] - others_owed
    return [{
        "member_id": m["id"], "username": m["username"], "name": m["display_name"],
        "paid_cents": paid[m["id"]], "owed_cents": owed[m["id"]],
        "net_cents": paid[m["id"]] - owed[m["id"]],
    } for m in members]


def top_merchants(db, month=None, limit=10):
    """Top spending destinations by description (merchant), largest first —
    the axis category totals don't give you ('who did we pay the most?').
    Outflows only, settlements excluded; `month` None means all-time.

    Deliberately NOT netted against refunds: merchant grouping is a
    different axis than category, and a refund's bank description ('Amazon
    refund') rarely matches its purchase ('AMZN Mktp'), so netting here
    would mislead. Because it reads outflows ONLY — no inflow of any type
    touches it — it is NOT tripwire-exempt: adding an inflow must leave it
    unchanged, and the tripwire proves it (which is why `month`/`limit` have
    defaults — the tripwire calls it with just `db`)."""
    clause = " AND substr(txn_date, 1, 7) = ?" if month is not None else ""
    params = ([month] if month is not None else []) + [limit]
    rows = db.execute(
        f"""SELECT description, SUM(amount_cents) AS total, COUNT(*) AS n
            FROM transactions
            WHERE direction = 'out' AND is_transfer = 0
                  AND source != 'settlement'{clause}
            GROUP BY description
            ORDER BY total DESC, description
            LIMIT ?""", params).fetchall()
    return [{"description": r["description"], "amount_cents": r["total"],
             "count": r["n"]} for r in rows]


# ---- recurring-charge / subscription detection (analytics Tier B #13) -------
# Bank descriptions wrap the real merchant in noise that VARIES between two
# charges from the same place — auth codes, store numbers, card masks, ACH
# metadata, a trailing city/state. These strip that so the same merchant lands
# on one key. Order matters (masks/urls before the generic digit/punct sweep).
_MERCHANT_ACH_TAIL = re.compile(r"\b(?:DES|INDN)\b.*$")          # "DES:.. INDN:.." ACH metadata (+ payer name)
_MERCHANT_MASK = re.compile(r"X{3,}[\dX#]*")                     # XXXXX3462XXXX card masks
_MERCHANT_URL = re.compile(r"\b(?:WWW\.|HTTPS?://)\S+")          # WWW.* / http* (NOT bare NETFLIX.COM — that's the merchant)
_MERCHANT_STARID = re.compile(r"\*\s*[A-Z0-9]{5,}")             # "* O21CE1G63" txn ids
_MERCHANT_AUTH = re.compile(r"\bAP\s+\d+\b")                     # "AP 405524" auth codes
_MERCHANT_LEAD = re.compile(
    r"^(?:VISA\s+DDA\s+PUR|DDA\s+PURCHASE|CHECKCARD|CHECK\s?CARD|"
    r"PURCHASE|POS\s+DEBIT|DEBIT|VISA|DD)\b")                    # leading transaction-type prefix
_MERCHANT_STATE_TAIL = re.compile(r"\s\*?\s*[A-Z]{2}\s*$")       # trailing "* NJ" / " NY"
_MERCHANT_FILLER = {"AP", "PUR", "DDA", "POS", "DEBIT", "CO", "COM", "NET", "ORG"}


def _normalize_merchant(description):
    """Reduce a noisy bank description to a stable merchant key for clustering.

    Conservative by design: it errs toward UNDER-merging (two same-merchant
    descriptions may fail to collapse if they differ a lot) rather than
    OVER-merging (fabricating a shared merchant), because a false merge is what
    would invent a phantom 'subscription'. Clean recurring descriptors
    (NETFLIX.COM, SPOTIFY) normalize reliably; very noisy retail may not — fine,
    retail isn't a subscription. Returns '' when nothing meaningful survives."""
    s = (description or "").upper()
    s = _MERCHANT_ACH_TAIL.sub(" ", s)
    s = _MERCHANT_MASK.sub(" ", s)
    s = _MERCHANT_URL.sub(" ", s)
    s = _MERCHANT_STARID.sub(" ", s)
    s = _MERCHANT_AUTH.sub(" ", s)
    s = _MERCHANT_LEAD.sub(" ", s)
    s = _MERCHANT_STATE_TAIL.sub(" ", s)
    s = re.sub(r"[^A-Z ]+", " ", s)   # drop digits & punctuation
    tokens = [t for t in s.split() if len(t) > 1 and t not in _MERCHANT_FILLER]
    return " ".join(tokens)


def _gaps_regular(gaps, median):
    """True when every consecutive gap is within ±40% of the median — i.e. the
    charge recurs on a genuine rhythm, not three coincidental hits. Integer /
    float-free: 0.6·median ≤ g ≤ 1.4·median ⇔ 3·median ≤ 5·g ≤ 7·median."""
    if median < 3:                     # sub-3-day "cadence" is a flurry, not a subscription
        return False
    return all(3 * median <= 5 * g <= 7 * median for g in gaps)


def _cadence_label(days):
    """A human name for a repeat interval, or 'every ~N days' when it fits no
    common band. Bands are generous so real-world jitter still reads naturally."""
    for lo, hi, name in ((5, 9, "weekly"), (12, 16, "biweekly"), (26, 35, "monthly"),
                         (58, 66, "bimonthly"), (84, 96, "quarterly"),
                         (170, 195, "semiannually"), (350, 385, "yearly")):
        if lo <= days <= hi:
            return name
    return f"every ~{days} days"


def recurring_charges(db, min_occurrences=3):
    """Likely recurring charges / subscriptions (analytics Tier B #13): outflows
    that repeat at a stable AMOUNT on a regular CADENCE. A *suggestion* surface,
    never an authority — a coincidence must not silently become a "subscription"
    (the same honesty as INCOME-DESIGN's refused transfer auto-pairing), so the
    bar is deliberately high: same normalized merchant + identical amount + ≥
    min_occurrences (default 3) charges on distinct days + gaps regular to ±40%.

    Clustering by (merchant, EXACT amount) is the conservative choice — a
    merchant with variable amounts (retail) never forms a same-amount cluster,
    and a price change simply splits into two clusters rather than smearing one.
    Reports the detected interval and a cadence label (any rhythm, not just
    monthly) plus the next expected date. Clock-free like restock_forecast — no
    "today"; days-until framing is the view layer's job.

    OUTFLOWS ONLY, settlements excluded (like top_merchants) — so it's NOT
    tripwire-exempt: an inflow must leave it unchanged, and the tripwire proves
    it. Reads transactions only; never touches money. Most-recent activity
    first."""
    rows = db.execute(
        "SELECT txn_date, amount_cents, description FROM transactions "
        "WHERE direction = 'out' AND is_transfer = 0 AND source != 'settlement'").fetchall()
    buckets = {}
    for r in rows:
        key = _normalize_merchant(r["description"])
        if not key:
            continue
        buckets.setdefault((key, r["amount_cents"]), []).append(r)
    out = []
    for (key, amount_cents), occ in buckets.items():
        days = sorted({o["txn_date"][:10] for o in occ})   # distinct days
        if len(days) < min_occurrences:
            continue
        dates = [date.fromisoformat(d) for d in days]
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        interval = _median_int(gaps)
        if not _gaps_regular(gaps, interval):
            continue
        out.append({
            "merchant": key.title(),
            "example_description": occ[-1]["description"],
            "amount_cents": amount_cents,
            "occurrences": len(days),
            "interval_days": interval,
            "cadence": _cadence_label(interval),
            "first_charge": dates[0].isoformat(),
            "last_charge": dates[-1].isoformat(),
            "predicted_next": (dates[-1] + timedelta(days=interval)).isoformat(),
        })
    out.sort(key=lambda c: (c["last_charge"], c["amount_cents"]), reverse=True)
    return out


def savings_rate_trend(db, months_back=6, anchor=None):
    """Savings rate over a trailing window (analytics #9). Two rates per
    month: the raw single-month `savings_rate` (net_cash_flow / true_income,
    straight from `income_summary`) and a trailing 3-month
    `rolling_savings_rate` that smooths the noise — one big purchase tanks a
    single month but shouldn't read as "we stopped saving." The rolling rate
    is cumulative, not an average of ratios: Σ net_cash_flow ÷ Σ true_income
    over the up-to-3 in-window months, which weights months by income the
    way a household actually experiences it.

    Reuses `income_trend` (which rides `_monthly_series` over
    `income_summary`), so no aggregate is recomputed — the per-month rate is
    byte-identical to the dashboard card's. Both rates are display ratios
    (the documented float exception), None when the relevant income is 0.
    EXEMPT in the tripwire, like `income_trend`."""
    series = income_trend(db, months_back, anchor)
    out = []
    for i, entry in enumerate(series):
        window = series[max(0, i - 2):i + 1]
        income_sum = sum(x["true_income_cents"] for x in window)
        netflow_sum = sum(x["net_cash_flow_cents"] for x in window)
        out.append({
            "month": entry["month"],
            "savings_rate": entry["savings_rate"],
            "rolling_savings_rate": (None if income_sum == 0
                                     else round(netflow_sum / income_sum, 4)),
        })
    return out


# ─────────────────────── inventory (INVENTORY-DESIGN, the pantry) ─────────
# Read-time views over the items table. They never read transactions, so they
# are trivially inflow-invariant (the derivation tripwire covers them for free)
# and never touch money.

_ITEM_STATUS_ORDER = "CASE status WHEN 'out' THEN 0 WHEN 'low' THEN 1 ELSE 2 END"


def shopping_list(db):
    """Everything that needs buying: active staples at 'low'/'out', plus every
    active one-off need. The "what do we need?" read the SPA and the assistant
    both call. Ordered by deadline first (a need_by item is urgent by
    declaration, soonest first — #014), then most-urgent status (out), then
    name. Rows carry store/need_by/snoozed_until (SELECT *); grouping by store
    and hiding currently-snoozed rows are VIEW-layer concerns against the
    client's date — this stays clock-free."""
    rows = db.execute(
        "SELECT * FROM items WHERE active = 1 AND status != 'ordered' AND ("
        "  (kind = 'staple' AND status IN ('low', 'out')) OR kind = 'oneoff'"
        f") ORDER BY (need_by IS NULL), need_by, {_ITEM_STATUS_ORDER}, "
        "name COLLATE NOCASE").fetchall()
    return [dict(r) for r in rows]


def on_the_way(db):
    """Items bought but not yet arrived — status 'ordered' (#015, Pantry v2
    inc 7): off the shopping list (handled), not yet stocked (don't count on
    it). The view shows them in an "On the way" drawer with Arrived (→
    stocked) / Didn't come (→ out), and frames "ordered N days ago — still
    waiting?" against the client's date using updated_at as the ordered-at
    (set_item_status stamps it). Clock-free; never touches money. Oldest
    order first (the one most likely forgotten)."""
    rows = db.execute(
        "SELECT * FROM items WHERE active = 1 AND status = 'ordered' "
        "ORDER BY updated_at, name COLLATE NOCASE").fetchall()
    return [dict(r) for r in rows]


def low_stock(db):
    """Active staples running low or out — the nudge / badge source (distinct
    from shopping_list, which also includes one-off needs)."""
    rows = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple' "
        f"AND status IN ('low', 'out') ORDER BY {_ITEM_STATUS_ORDER}, name COLLATE NOCASE"
    ).fetchall()
    return [dict(r) for r in rows]


def _item_match_phrase(item):
    """The phrase a staple's purchases are matched against: its explicit
    restock_match override, else its own name (the auto-guess). '' if neither —
    the caller skips those (nothing to match on)."""
    return (item["restock_match"] or item["name"] or "").strip()


def _purchase_index(db):
    """Every OUTFLOW purchase, pre-sorted most-recent-first, fetched in ONE query
    so a derivation looping staples can hand it to _matching_purchases and match
    phrases in Python instead of running one instr() table scan per staple (#16:
    /api/inventory calls ~5 such derivations, each previously scanning once per
    staple). Same columns and DESC order as _matching_purchases' own query, so
    the filtered results are byte-identical. direction='out' — an inflow never
    enters the index (the mandatory filter the restock derivations share)."""
    return db.execute(
        "SELECT txn_date, description, amount_cents FROM transactions "
        "WHERE direction = 'out' AND is_transfer = 0 "
        "ORDER BY txn_date DESC, id DESC").fetchall()


def _matching_purchases(db, item, since=None, index=None):
    """Every OUTFLOW purchase whose description contains the item's match phrase
    (restock_match, or the name when unset), most-recent first. `since` (a
    'YYYY-MM-DD') limits to purchases dated on/after it. Empty when the item has
    no match phrase. OUTFLOWS ONLY (direction='out') — the mandatory filter both
    restock derivations share, so an inflow that happens to name the item never
    counts. A plumbing helper (leading underscore): it takes an `item`, not just
    `db`, so it is not one of the tripwire's income-ignoring aggregates.

    `index` (optional): a prefetched _purchase_index(db) list. When given, the
    match runs in Python against that single scan — same substring filter, same
    `since` bound, same DESC order — so a staple loop avoids one query per item
    (#16). Byte-identical to the per-item SQL path (which stays for lone calls)."""
    phrase = _item_match_phrase(item)
    if not phrase:
        return []
    if index is not None:
        p = phrase.lower()
        return [r for r in index
                if p in (r["description"] or "").lower()
                and (since is None or r["txn_date"] >= since)]
    sql = ("SELECT txn_date, description, amount_cents FROM transactions "
           "WHERE direction = 'out' AND is_transfer = 0 "
           "AND instr(lower(description), lower(?)) > 0")
    params = [phrase]
    if since:
        sql += " AND txn_date >= ?"
        params.append(since)
    sql += " ORDER BY txn_date DESC, id DESC"
    return db.execute(sql, params).fetchall()


def _median_int(values):
    """Median of a non-empty list of non-negative ints, as an int. Even count:
    the two middle averaged, ties-to-even, float-free (round_ratio) — same
    rounding discipline as the money derivations."""
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return round_ratio(ordered[mid - 1] + ordered[mid], 2)


def restock_suggestions(db):
    """Purchase-feed restock hints (INVENTORY-DESIGN step 5): each staple that
    is low or out AND has a matching purchase since it ran low — a strong hint
    you restocked, offered to CONFIRM (never auto-applied: buying it after it
    ran low is evidence, not proof — "suggest, don't assert").

    A staple matches a purchase when the purchase's description contains the
    staple's restock_match phrase, or — when that's unset — the staple's own
    name (the auto-guess), case-insensitive. "Since it ran low" = the purchase
    dated on/after the day the item last changed (its updated_at), so a purchase
    that predates the item going low doesn't count (you bought it, used it, THEN
    it ran low). One suggestion per staple, carrying the most recent matching
    purchase as evidence, most-urgent (out before low) first.

    OUTFLOWS ONLY (via _matching_purchases), so an inflow whose description
    happens to contain an item name never fabricates a suggestion — a mandatory
    filter the derivation tripwire covers. Reads items + transactions; never
    touches money.
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple' "
        "AND status IN ('low', 'out')").fetchall()
    index = _purchase_index(db)  # one scan, shared across the staple loop (#16)
    out = []
    for it in staples:
        since = (it["updated_at"] or "")[:10]  # the day it last changed
        rows = _matching_purchases(db, it, since=since, index=index)
        if not rows:
            continue
        row = rows[0]  # most recent matching purchase (helper orders DESC)
        out.append({
            "item_id": it["id"], "name": it["name"], "status": it["status"],
            "snoozed_until": it["snoozed_until"],
            "matched_by": "phrase" if it["restock_match"] else "name",
            "purchase": {"date": row["txn_date"], "description": row["description"],
                         "amount_cents": row["amount_cents"]},
        })
    out.sort(key=lambda s: s["purchase"]["date"], reverse=True)  # recent first
    out.sort(key=lambda s: 0 if s["status"] == "out" else 1)     # out before low
    return out


# The verbs whose audit rows change (or set) an item's status — the sources of
# the status timeline. Metadata setters (store/need_by/snooze/match/interval)
# audit before/after too, but of OTHER columns, so they are excluded here.
_ITEM_STATUS_ACTIONS = ("add_item", "set_item_status", "restock_items")
# The status vocabulary the timeline accepts — mirrors actions.ITEM_STATUS_ORDER
# (kept literal here so derivations stays import-free of actions; the ontology
# test pins the two in step).
_ITEM_STATUS_VOCAB = ("stocked", "low", "out", "ordered")


def _parse_status_event(action, detail_json):
    """(before, after) statuses from one item audit row, or None when the row
    isn't a status change. add_item's detail carries the created row; the
    status verbs carry before/after directly. Defensive vocab check so a
    future action reusing the before/after keys for non-status values can
    never sneak into the timeline."""
    detail = json.loads(detail_json)
    if action == "add_item":
        created = detail.get("item") or {}
        after = created.get("status")
        return (None, after) if after in _ITEM_STATUS_VOCAB else None
    before, after = detail.get("before"), detail.get("after")
    return (before, after) if after in _ITEM_STATUS_VOCAB else None


def item_history(db, item_id=None):
    """An item's status timeline, read from the audit log — nothing new is
    stored (invariant: the log IS the history; this just gives it a name).
    Each event: {at, actor, action, before, after}. With `item_id`, one item's
    chronological timeline; without, the whole map {item_id: [events]} (also
    the tripwire-probeable form). The raw material of the forecast's
    status-derived cadence rung (Pantry v2 inc 3) and the "predicted from
    your last N cycles" explainability. Reads audit_log only — no
    transactions, so inflow-insensitive by construction; never touches money.
    Clock-free: timestamps come from the log, never a "today"."""
    clause = " AND target = ?" if item_id is not None else ""
    params = ([f"item:{item_id}"] if item_id is not None else [])
    rows = db.execute(
        "SELECT at, actor, action, target, detail_json FROM audit_log "
        f"WHERE action IN ({','.join('?' * len(_ITEM_STATUS_ACTIONS))}) "
        f"AND target LIKE 'item:%'{clause} ORDER BY id",
        list(_ITEM_STATUS_ACTIONS) + params).fetchall()
    index = {}
    for r in rows:
        parsed = _parse_status_event(r["action"], r["detail_json"])
        if parsed is None:
            continue
        events = index.setdefault(int(r["target"][5:]), [])
        events.append({"at": r["at"], "actor": r["actor"],
                       "action": r["action"],
                       "before": parsed[0], "after": parsed[1]})
    if item_id is not None:
        return index.get(int(item_id), [])
    return index


def _status_cycle_days(events):
    """Completed consumption cycles from a status timeline: the whole days
    from each 'stocked' event to its FIRST departure (low, out — or ordered,
    #015: re-ordering IS the household saying "running down") — the
    household's own hands saying how long the item actually lasted. Later
    departures in the same cycle (low → out) don't count again; a same-day
    flip (gap 0) is a correction tap, not a cycle, and is dropped — mirroring
    how the purchase rung collapses same-day buys."""
    cycles, stocked_on = [], None
    for e in events:
        if e["after"] == "stocked":
            stocked_on = e["at"][:10]
        elif stocked_on is not None:
            gap = (date.fromisoformat(e["at"][:10])
                   - date.fromisoformat(stocked_on)).days
            if gap >= 1:
                cycles.append(gap)
            stocked_on = None
    return cycles


def restock_forecast(db, min_purchases=3):
    """Cadence-based restock prediction (INVENTORY-DESIGN step 5, second half):
    for each tracked staple with a repeat purchase history, project WHEN it will
    next be needed from the typical gap between its purchases — a forward
    heads-up beyond the reactive low/out hint restock_suggestions gives.

    Three rungs, most-trusted first (Pantry v2 inc 3 widened the ladder):
      - MANUAL (interval_source='manual'): the person set restock_interval_days
        ("remind me every N days"). predicted_date = last_stocked_at + N (the
        cadence counts from the last time it was full); no purchase history
        needed — they opted in.
      - STATUS (interval_source='status'): no manual interval, but the item's
        OWN status history holds >= 2 completed stocked→low/out cycles (from
        the audit log via item_history) — human-confirmed consumption, immune
        to the merchant-not-product limit, so it works even for items bought
        inside supermarket runs the purchase matcher can't see. The interval
        is the MEDIAN cycle length in days; predicted_date = last_stocked_at
        + that interval. Recomputed on every read (invariant: nothing derived
        is stored), so each completed cycle tightens the next prediction.
      - CADENCE (interval_source='cadence'): neither of the above, so the
        interval is INFERRED from the feed — a staple qualifies only with
        >= min_purchases (default 3) matching purchases on DISTINCT days
        (i.e. 2+ intervals), so a single coincidental gap can't drive a
        forecast (the conservative "suggest, don't assert" bar). The interval
        is the MEDIAN gap between consecutive purchase dates;
        predicted_date = the last purchase + that interval.

    Deliberately CLOCK-FREE: it returns only facts derived from the purchase
    history (interval, last_purchase, predicted_date) and never reads a "today".
    The days-until / overdue framing is a presentation concern computed at the
    view layer against the client's real date — which also keeps this an inflow-
    INSENSITIVE aggregate (its answer can't move when an inflow lands), so the
    derivation tripwire covers it with no exemption. (This is why it doesn't ride
    _monthly_series as the design doc's rough sketch guessed: cadence is about
    intervals between individual purchases, not monthly buckets.)

    OUTFLOWS ONLY via _matching_purchases. Includes staples of any status (the
    UI decides what to surface — low/out ones already appear in the shopping
    list); soonest-due first. Reads items + transactions; never touches money.
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple'").fetchall()
    index = _purchase_index(db)  # one scan, shared across the staple loop (#16)
    histories = item_history(db)  # one audit scan, shared the same way
    out = []
    for it in staples:
        rows = _matching_purchases(db, it, index=index)
        # distinct purchase DAYS, chronological — two buys on one day are one
        # restock event, not a zero-length interval.
        days = sorted({r["txn_date"][:10] for r in rows})
        last_purchase = days[-1] if days else None

        manual = it["restock_interval_days"]
        if manual:
            # The person SET a cadence — count `manual` days from the last time
            # the staple was full (last_stocked_at), falling back to the last
            # matching purchase and then updated_at when no stock event is
            # recorded. Always yields a forecast (they opted in), no purchase
            # history required. Clock-free: anchor + interval, both from stored
            # data — the days-until framing stays a view-layer concern.
            anchor = (it["last_stocked_at"] or "")[:10] or last_purchase \
                or it["updated_at"][:10]
            interval = manual
            predicted = date.fromisoformat(anchor) + timedelta(days=interval)
            out.append({
                "item_id": it["id"], "name": it["name"], "status": it["status"],
                "snoozed_until": it["snoozed_until"], "store": it["store"],
                "purchases_seen": len(days),
                "interval_days": interval,
                "interval_source": "manual",
                "last_purchase": last_purchase,
                "predicted_date": predicted.isoformat(),
            })
            continue

        # No manual cadence — the item's own status history speaks next: the
        # median completed stocked→low/out cycle, needing >= 2 cycles (2 gaps,
        # the same 2-interval bar the purchase rung's 3-purchase minimum sets).
        cycles = _status_cycle_days(histories.get(it["id"], []))
        if len(cycles) >= 2:
            interval = _median_int(cycles)
            anchor = (it["last_stocked_at"] or "")[:10] or last_purchase \
                or it["updated_at"][:10]
            predicted = date.fromisoformat(anchor) + timedelta(days=interval)
            out.append({
                "item_id": it["id"], "name": it["name"], "status": it["status"],
                "snoozed_until": it["snoozed_until"], "store": it["store"],
                "purchases_seen": len(days),
                "cycles_seen": len(cycles),
                "interval_days": interval,
                "interval_source": "status",
                "last_purchase": last_purchase,
                "predicted_date": predicted.isoformat(),
            })
            continue

        # Last rung — infer the median gap from purchase history (the
        # prior behavior): needs >= min_purchases matched buys on distinct days.
        if len(days) < min_purchases:
            continue
        dates = [date.fromisoformat(d) for d in days]
        interval = _median_int([(b - a).days for a, b in zip(dates, dates[1:])])
        predicted = dates[-1] + timedelta(days=interval)
        out.append({
            "item_id": it["id"], "name": it["name"], "status": it["status"],
            "snoozed_until": it["snoozed_until"], "store": it["store"],
            "purchases_seen": len(days),
            "interval_days": interval,
            "interval_source": "cadence",
            "last_purchase": dates[-1].isoformat(),
            "predicted_date": predicted.isoformat(),
        })
    out.sort(key=lambda f: f["predicted_date"])  # soonest-due first
    return out


def new_staple_suggestions(db, min_purchases=3):
    """New-staple suggestions (INVENTORY-DESIGN step 5 sibling): frequently-bought
    merchants you don't yet track — an offer to START tracking one as a staple,
    the discovery counterpart to restock_suggestions/restock_forecast (which act
    on staples you ALREADY track).

    Clusters outflows by normalized merchant (the same _normalize_merchant the
    subscription detector uses) and surfaces a cluster bought on >= min_purchases
    (default 3) DISTINCT days — the conservative "suggest, don't assert" bar, so
    a one-off spending spree never becomes a suggestion. Two exclusions keep the
    list honest and short:
      * merchants already represented by an active tracked item (staple OR
        one-off) — matched on the item's restock_match phrase, or its name when
        unset, normalized the same way — so nothing you already track is
        re-offered; and
      * merchants recurring_charges already flags as fixed-amount recurring
        subscriptions (a streaming service, a gym) — those are surfaced as
        subscriptions and aren't pantry staples.

    Clock-free like restock_forecast: it reports only history-derived facts
    (first/last purchase, count, total spent) and never reads a "today", so it
    stays an inflow-insensitive aggregate the derivation tripwire covers with no
    exemption. OUTFLOWS ONLY, settlements excluded (like recurring_charges /
    top_merchants) — an inflow that happens to name a merchant never fabricates a
    suggestion. Reads transactions + items; never touches money. Most-bought
    first, then most-recent.

    Pantry categories only (Nov 20): a purchase counts only when its category
    is one of PANTRY_CATEGORIES (Groceries / Household / Pets, case-insensitive,
    singular accepted — categories are free-form tags). Before, every merchant
    qualified, so the card offered gas stations, restaurants and transit. A
    merchant's purchases in other categories don't count toward its 3 days.

    Honest caveat inherited from step 5: SimpleFIN gives the MERCHANT, not the
    product, so this finds merchant-identifiable habits (a pet store, a coffee
    shop) and can't isolate one grocery item inside a supermarket run.
    """
    placeholders = ",".join("?" for _ in PANTRY_CATEGORIES)
    rows = db.execute(
        "SELECT txn_date, amount_cents, description FROM transactions "
        "WHERE direction = 'out' AND is_transfer = 0 AND source != 'settlement' "
        f"AND lower(trim(category)) IN ({placeholders})",
        PANTRY_CATEGORIES).fetchall()
    buckets = {}
    for r in rows:
        key = _normalize_merchant(r["description"])
        if not key:
            continue
        buckets.setdefault(key, []).append(r)

    # Merchants already tracked (any active item) or already known to be a
    # fixed-amount subscription — excluded so we only ever offer genuinely-new
    # pantry staples.
    tracked = {
        _normalize_merchant(_item_match_phrase(it))
        for it in db.execute(
            "SELECT name, restock_match FROM items WHERE active = 1").fetchall()
    }
    tracked.discard("")
    subscriptions = {c["merchant"] for c in recurring_charges(db)}

    out = []
    for key, occ in buckets.items():
        if key in tracked or key.title() in subscriptions:
            continue
        days = sorted({o["txn_date"][:10] for o in occ})
        if len(days) < min_purchases:
            continue
        # most-recent purchase as the example (deterministic tiebreak on desc)
        example = sorted(occ, key=lambda o: (o["txn_date"], o["description"]))[-1]
        out.append({
            "merchant": key.title(),
            "example_description": example["description"],
            "purchases_seen": len(days),
            "first_purchase": days[0],
            "last_purchase": days[-1],
            "total_spent_cents": sum(o["amount_cents"] for o in occ),
            "suggested_match": key.lower(),
        })
    out.sort(key=lambda s: (s["purchases_seen"], s["last_purchase"]), reverse=True)
    return out


def unmatched_staples(db):
    """Broken-match detector (INVENTORY-DESIGN step 5 sibling): tracked staples
    whose match phrase has NEVER matched a single purchase in the feed.

    The match phrase (restock_match, or the item name when unset) is the linchpin
    of every purchase inference — restock_suggestions, restock_forecast, and the
    predicted-low nudge all bottom out in _matching_purchases — so a staple with a
    wrong or too-specific phrase silently gets no hints, forever, and nobody would
    know to look. This surfaces those staples so the human can fix (or clear) the
    phrase, making the whole matching layer self-correcting.

    A prompt to REVIEW, not an assertion the phrase is wrong: a staple can
    legitimately have zero matches because it's bought inside grocery runs where
    SimpleFIN sees the supermarket, not the product (the step-5 merchant-not-
    product limit). The UI copy invites a look; the fix is optional.

    Clock-free like restock_forecast: it reports each zero-match staple with the
    date tracking began (created_at) and never reads a "today"; the "tracked long
    enough to expect a match" grace period is a view-layer concern applied against
    the client's date. Counting matching OUTFLOWS via _matching_purchases, it is
    inflow-insensitive — an inflow whose description happens to contain the phrase
    never counts as a match, so a broken staple stays surfaced — a property the
    derivation tripwire covers with no exemption. Reads items + transactions;
    never touches money. Oldest-tracked first (longest unmatched needs it most).
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple'").fetchall()
    index = _purchase_index(db)  # one scan, shared across the staple loop (#16)
    out = []
    for it in staples:
        if _matching_purchases(db, it, index=index):  # any match ever → it works
            continue
        out.append({
            "item_id": it["id"], "name": it["name"],
            "restock_match": it["restock_match"],   # None → matching on the name
            "matched_by": "phrase" if it["restock_match"] else "name",
            "tracked_since": (it["created_at"] or "")[:10],
        })
    out.sort(key=lambda s: s["tracked_since"])
    return out


def stale_shopping_items(db):
    """List-rot detector (INVENTORY-DESIGN step 5 sibling): staples that have been
    low or out for a while with NO matching purchase since they ran low — sitting
    on the shopping list, forgotten. The exact inverse of restock_suggestions,
    which surfaces low/out staples WITH such a purchase (a probable restock); here
    there is none, so either you still need it or you bought it somewhere the feed
    can't see. A gentle "still need this?" prompt to keep the list honest.

    Each carries name, status, and low_since (the day it last changed = went
    low/out, its updated_at). Clock-free: "for a while" is a view-layer grace
    against the client's date (so a staple that just went low isn't nagged), the
    same split restock_forecast/unmatched_staples use. OUTFLOWS ONLY via
    _matching_purchases — an inflow that happens to name the item never counts as
    the missing restock, so a genuinely-neglected item stays surfaced (tripwire-
    covered, no exemption). Reads items + transactions; never touches money.
    Oldest (longest-neglected) first.
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple' "
        "AND status IN ('low', 'out')").fetchall()
    index = _purchase_index(db)  # one scan, shared across the staple loop (#16)
    out = []
    for it in staples:
        since = (it["updated_at"] or "")[:10]   # the day it went low/out
        if _matching_purchases(db, it, since=since, index=index):  # bought since
            continue                                   # (restock_suggestions owns it)
        out.append({
            "item_id": it["id"], "name": it["name"], "status": it["status"],
            "low_since": since,
        })
    out.sort(key=lambda s: (s["low_since"], s["name"]))   # oldest-neglected first
    return out


def staple_spend(db, min_purchases=3):
    """Money tie-in (INVENTORY-DESIGN step 5's named deferred future): what each
    tracked staple costs, from its matching purchases — "~$42/mo on coffee". The
    read-only cost view over the same _matching_purchases every restock inference
    uses, so "coffee" here means exactly what it means everywhere else in the
    pantry.

    A staple qualifies with >= min_purchases (default 3) matching purchases on
    DISTINCT days — the conservative bar the forecast/new-staple derivations
    share, so a single buy never fabricates a "monthly rate". monthly_cents =
    total / months_spanned (inclusive calendar months first→last), float-free via
    round_ratio. Clock-free: total and span come from the purchase history, never
    a "today".

    OUTFLOWS ONLY via _matching_purchases — an inflow never inflates a staple's
    cost — so it stays an inflow-insensitive aggregate the tripwire covers with no
    exemption. Reads items + transactions; it REPORTS money but never MOVES it
    (integer cents, computed on read — the money invariants hold). Most-expensive
    (by monthly rate) first.

    Honest caveat inherited from step 5: SimpleFIN gives the MERCHANT, not the
    product — a staple bought inside grocery runs shows nothing, and a merchant-
    named staple's cost is the whole merchant, not one item.
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple'").fetchall()
    index = _purchase_index(db)  # one scan, shared across the staple loop (#16)
    out = []
    for it in staples:
        rows = _matching_purchases(db, it, index=index)
        days = sorted({r["txn_date"][:10] for r in rows})
        if len(days) < min_purchases:
            continue
        total = sum(r["amount_cents"] for r in rows)
        first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
        months = (last.year - first.year) * 12 + (last.month - first.month) + 1
        out.append({
            "item_id": it["id"], "name": it["name"],
            "purchases_seen": len(days),
            "total_cents": total,
            "monthly_cents": round_ratio(total, months),
            "months_spanned": months,
            "first_purchase": days[0], "last_purchase": days[-1],
            **_price_trend(rows),
        })
    out.sort(key=lambda s: s["monthly_cents"], reverse=True)   # priciest first
    return out


def _restock_costs(rows):
    """Per-restock cost from matched purchase rows: the rows summed per
    DISTINCT day, chronological — two buys on one day are one restock (the
    same collapse the forecast applies to its gaps). Returns [cents, ...]."""
    by_day = {}
    for r in rows:
        by_day[r["txn_date"][:10]] = by_day.get(r["txn_date"][:10], 0) + r["amount_cents"]
    return [by_day[d] for d in sorted(by_day)]


def _price_trend(rows, recent_n=3):
    """Price-per-restock drift (Pantry v2 inc 4): the median of the last
    `recent_n` restock costs vs the median of every earlier one, as signed
    basis points (+1500 = recent restocks cost 15% more). Needs at least one
    earlier restock beyond the recent window (so >= recent_n + 1 distinct
    days), else change_bp is None — one window can't drift against nothing.
    Medians, not means, so a single bulk buy doesn't read as inflation.
    Float-free via round_ratio; clock-free (history only)."""
    costs = _restock_costs(rows)
    if len(costs) < recent_n + 1:
        return {"recent_cents": None, "earlier_cents": None, "change_bp": None}
    recent = _median_int(costs[-recent_n:])
    earlier = _median_int(costs[:-recent_n])
    if earlier == 0:
        change = None
    else:
        diff = recent - earlier
        change = (1 if diff >= 0 else -1) * round_ratio(abs(diff) * 10000, earlier)
    return {"recent_cents": recent, "earlier_cents": earlier, "change_bp": change}


def _typical_cost(rows):
    """An item's typical restock cost: the MEDIAN per-day cost of its matched
    purchases (None with no history). Shared by list_estimate and trip_plan
    so a price means the same thing on every surface."""
    costs = _restock_costs(rows)
    return _median_int(costs) if costs else None


def list_estimate(db):
    """The shopping list, priced (Pantry v2 inc 4): what this trip will
    probably cost, from each listed item's typical restock — the MEDIAN
    per-day cost of its matching purchases (robust to one bulk buy; the same
    _matching_purchases every pantry inference uses, so "coffee" costs what
    "coffee" means everywhere else). Items with no matching purchase (most
    one-offs, anything bought inside supermarket runs the feed can't see) are
    listed UNPRICED rather than guessed — the total is honest about its
    coverage (priced_count of the list). Snoozed rows are included with their
    snoozed_until so the view can frame "right now" against the client's
    date; the total here is the whole list's.

    OUTFLOWS ONLY via _matching_purchases (inflows and transfers excluded),
    so inflow-insensitive — tripwire-covered through the shared helper, with
    the fixture's low/out probe staples reaching it. REPORTS money, never
    moves it (integer cents, computed on read). Same order as shopping_list.
    Honest caveat: a merchant-level match prices the whole merchant visit,
    not one item — the per-line detail is there so a human can judge."""
    index = _purchase_index(db)
    lines, total, priced = [], 0, 0
    for it in shopping_list(db):
        rows = _matching_purchases(db, it, index=index)
        costs = _restock_costs(rows)
        typical = _typical_cost(rows)
        if typical is not None:
            total += typical
            priced += 1
        lines.append({
            "item_id": it["id"], "name": it["name"], "kind": it["kind"],
            "status": it["status"], "store": it["store"],
            "snoozed_until": it["snoozed_until"],
            "priced": typical is not None,
            "typical_cents": typical,
            "purchases_seen": len(costs),
            "last_purchase": (sorted({r["txn_date"][:10] for r in rows})[-1]
                              if rows else None),
        })
    return {"lines": lines, "total_cents": total,
            "priced_count": priced, "unpriced_count": len(lines) - priced}


def trip_plan(db):
    """The shopping trip, composed (Pantry v2 inc 5): the priced list PLUS the
    stocked staples the forecast says are coming due — "going anyway? also
    grab coffee, due Tuesday" — so one trip covers what's needed now and what
    will be needed before the next one. Each due item carries its store and
    typical cost (same _typical_cost as the list), so the view can slot it
    into the right store group and price the trip two ways: the list alone,
    and the list plus what's due.

    Deliberately CLOCK-FREE like the forecast it composes: `due_soon` is every
    stocked, forecast-able staple with its predicted_date; "within this week"
    and "not currently snoozed" are the VIEW's calls against the client's
    today (the same split restock_forecast uses). Never reads a "today"; reads
    items + transactions (outflows only, via the helpers) + audit_log (via the
    forecast's status rung); never touches money.
    Returns {"list": list_estimate lines, "list_total_cents", "due_soon": [...]}.
    """
    est = list_estimate(db)
    on_list = {line["item_id"] for line in est["lines"]}
    index = _purchase_index(db)
    items = {r["id"]: r for r in db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple'").fetchall()}
    due = []
    for f in restock_forecast(db):
        if f["status"] != "stocked" or f["item_id"] in on_list:
            continue        # low/out staples are already on the list
        it = items.get(f["item_id"])
        if it is None:
            continue
        due.append({
            "item_id": f["item_id"], "name": f["name"], "store": it["store"],
            "snoozed_until": it["snoozed_until"],
            "predicted_date": f["predicted_date"],
            "interval_source": f["interval_source"],
            "typical_cents": _typical_cost(
                _matching_purchases(db, it, index=index)),
        })
    due.sort(key=lambda d: d["predicted_date"])
    return {"list": est["lines"], "list_total_cents": est["total_cents"],
            "priced_count": est["priced_count"],
            "unpriced_count": est["unpriced_count"], "due_soon": due}


def trip_closure(db):
    """Restock hints grouped by the TRIP that produced them (Pantry v2 inc 5):
    when one purchase is the evidence behind several low/out staples — a
    supermarket run that plausibly restocked coffee, milk, AND eggs — offer
    them as one decision ("Costco, Aug 19: restock these 3?") feeding the
    restock_items batch verb, instead of three separate confirms. Groups
    restock_suggestions by purchase (date + description + amount — the feed's
    identity for a visit; rows carry no id); only groups of 2+ qualify, a lone
    hint stays a per-item suggestion. Still suggest-don't-assert: buying at the
    merchant is evidence, not proof, which is exactly why this asks.

    Inherits restock_suggestions' filters (outflows only, since-it-ran-low),
    so it's inflow-insensitive by construction. Clock-free; most recent trip
    first. Never touches money.
    """
    groups = {}
    for s in restock_suggestions(db):
        p = s["purchase"]
        key = (p["date"], p["description"], p["amount_cents"])
        g = groups.setdefault(key, {"purchase": dict(p), "items": []})
        g["items"].append({"item_id": s["item_id"], "name": s["name"],
                           "status": s["status"],
                           "snoozed_until": s["snoozed_until"]})
    out = [g for g in groups.values() if len(g["items"]) >= 2]
    for g in out:
        g["item_ids"] = [i["item_id"] for i in g["items"]]
    out.sort(key=lambda g: g["purchase"]["date"], reverse=True)
    return out


def stale_staples(db):
    """The curation guard (Pantry v2 inc 6): STOCKED staples showing no sign of
    life — no status change, no matching purchase — for a long time, offered
    for archive so the tracked set stays the ~20–30 things you'd hate to run
    out of instead of silently growing into the exhaustive inventory nobody
    maintains (INVENTORY-DESIGN's core refusal). The mirror of
    stale_shopping_items (low/out rot) and unmatched_staples (broken matches):
    this one watches the quietly-stocked-forever.

    Per stocked staple: tracked_since (created_at), last_status_change (the
    latest non-add event in item_history), last_purchase (latest matched
    outflow), and last_activity = the max of the three. Clock-free: "a long
    time" (~6 months) is the VIEW's grace against the client's date, the same
    split every pantry derivation uses. A prompt to REVIEW, not an assertion
    — salt is stocked forever and perfectly fine. Oldest activity first.
    Reads items + audit_log + transactions (outflows only via the shared
    helper); never touches money.
    """
    staples = db.execute(
        "SELECT * FROM items WHERE active = 1 AND kind = 'staple' "
        "AND status = 'stocked'").fetchall()
    index = _purchase_index(db)
    histories = item_history(db)
    out = []
    for it in staples:
        rows = _matching_purchases(db, it, index=index)
        last_purchase = max(r["txn_date"][:10] for r in rows) if rows else None
        events = [e for e in histories.get(it["id"], []) if e["action"] != "add_item"]
        last_status_change = events[-1]["at"][:10] if events else None
        tracked_since = it["created_at"][:10]
        last_activity = max(d for d in (tracked_since, last_status_change,
                                        last_purchase) if d)
        out.append({
            "item_id": it["id"], "name": it["name"], "store": it["store"],
            "tracked_since": tracked_since,
            "last_status_change": last_status_change,
            "last_purchase": last_purchase,
            "last_activity": last_activity,
        })
    out.sort(key=lambda s: (s["last_activity"], s["name"].lower()))
    return out


def pantry_pulse(db):
    """The weekly pantry digest, named (Pantry v2 inc 6): ONE read composing
    what a periodic nudge should say — what's on the list (and what it costs),
    what's coming due, what's gone quiet (stale staples, list rot), one
    new-staple suggestion, and how many staples have never matched a purchase
    — so the Ask/MCP tool and any future surface say the
    same thing. Purely a composition of the named derivations (nothing new is
    computed here); clock-free like all of them — the consumer applies its
    own "today" for horizons and graces. Never touches money.
    """
    plan = trip_plan(db)
    suggestions = new_staple_suggestions(db)
    return {
        "list_count": len(plan["list"]),
        "list_total_cents": plan["list_total_cents"],
        "priced_count": plan["priced_count"],
        "unpriced_count": plan["unpriced_count"],
        "list": plan["list"],
        "due_soon": plan["due_soon"],
        "on_the_way": on_the_way(db),
        "stale_staples": stale_staples(db),
        "stale_shopping_items": stale_shopping_items(db),
        "new_staple_suggestion": suggestions[0] if suggestions else None,
        "unmatched_count": len(unmatched_staples(db)),
    }


# The transaction categories that count as a "shopping trip" for the pantry —
# the pantry-supply subset of app.DEFAULT_CATEGORIES. Kept here (not imported
# from app) so the derivation layer has no route dependency.
SHOPPING_CATEGORIES = ("Groceries", "Household")

# The categories whose merchants can become pantry staples
# (new_staple_suggestions), lower-cased: the shopping categories plus pets,
# with singular spellings, since categories are free-form transaction tags.
PANTRY_CATEGORIES = ("groceries", "grocery", "household", "pets", "pet")


def last_shopping_trip(db):
    """The most recent grocery/household outflow — the trigger for the post-
    shopping review nudge (INVENTORY-DESIGN step 5 sibling). A deliberate lean
    INTO the merchant-not-product limit: the feed can't say WHAT you bought inside
    a supermarket run, so instead of guessing which staples you restocked, the UI
    uses this to prompt "you shopped — check your list". Returns
    {date, merchant, category} or None.

    Clock-free: it returns only the trip's date; "recent enough to prompt" and "is
    there anything on the list to check off" are view-layer concerns — the
    frontend shows the nudge only for a recent trip when the shopping list is
    non-empty, so it clears itself once the list is emptied or the trip ages out.
    OUTFLOWS ONLY, settlements excluded (like top_merchants / new_staple_
    suggestions), so an inflow never counts as a shopping trip — tripwire-covered,
    no exemption. Reads transactions; never touches money.
    """
    placeholders = ",".join("?" for _ in SHOPPING_CATEGORIES)
    trip = db.execute(
        f"SELECT txn_date, description, category FROM transactions "
        f"WHERE direction = 'out' AND is_transfer = 0 AND source != 'settlement' "
        f"AND category IN ({placeholders}) "
        f"ORDER BY txn_date DESC, id DESC LIMIT 1", SHOPPING_CATEGORIES).fetchone()
    if trip is None:
        return None
    return {"date": trip["txn_date"][:10], "merchant": trip["description"],
            "category": trip["category"]}


def budget_status(db, period):
    """Category budgets vs actual net spend for a period — Analytics Tier C
    (BUDGETS-DESIGN). For each ACTIVE budget: the monthly limit, the actual net
    spend in that category this period (from spending_summary — refund-netted, so
    a return lowers the actual), remaining (limit − actual), whether it's over,
    and the percent used. Plus `unbudgeted_spend_cents`: the total net spend in
    categories that have NO budget, so nothing hides.

    Reads spending_summary (which nets income_type='refund' inflows), so it is
    EXEMPT in the derivation tripwire exactly like category_trend — the exemption
    is bounded to that refund netting; it computes no other inflow-sensitive
    number. Nothing derived is stored; money stays integer cents (dollars at the
    JSON edge). Over-budget first, then alphabetical. `period` (YYYY-MM) is
    required — every real caller passes the viewed analytics month.
    """
    month_summary = spending_summary(db, month=period).get(period, {"by_category": []})
    spend = {c["category"]: c["amount_cents"] for c in month_summary["by_category"]}
    budgeted = db.execute(
        "SELECT category, amount_cents FROM budgets WHERE active = 1").fetchall()
    out = []
    for b in budgeted:
        limit, actual = b["amount_cents"], spend.get(b["category"], 0)
        out.append({
            "category": b["category"],
            "budgeted_cents": limit,
            "actual_cents": actual,
            "remaining_cents": limit - actual,
            "over": actual > limit,
            "pct": round_ratio(actual * 100, limit) if limit else None,
        })
    out.sort(key=lambda s: (0 if s["over"] else 1, s["category"]))
    budgeted_cats = {b["category"] for b in budgeted}
    unbudgeted = sum(t for c, t in spend.items() if c not in budgeted_cats)
    return {"period": period, "budgets": out,
            "unbudgeted_spend_cents": unbudgeted}


def _clamped_due_date(period, day):
    """The real calendar date for a bill's due_day inside `period` (YYYY-MM),
    clamped to the month's last day — due_day 31 lands on Feb 28/29, Apr 30,
    etc. Pure date math, no clock."""
    year, month = (int(part) for part in period.split("-"))
    first_of_next = date(year + (month == 12), month % 12 + 1, 1)
    last = (first_of_next - timedelta(days=1)).day
    return date(year, month, min(day, last))


def calendar_events(db, as_of=None, months_ahead=3):
    """The household's dated obligations as calendar events — the data behind
    the .ics subscription feed (bills on their due dates, goal target dates,
    shopping deadlines). Nothing here is stored; the feed is re-derived on
    every fetch, so it can never drift from the app (hard rule 4).

    Three kinds, each traced to the derivation the SPA already trusts:
    - bill: every ACTIVE bill expanded to one occurrence per month it is due in
      (bill_due_in) for the `months_ahead` months starting at as_of's month (current month included
      even when the due day has passed — a paid bill shows its ✓). `paid` is
      the existence of the (bill, period) row in bill_payments; amounts are
      the bill's DEFINED cents (no transactions read). `autopay` (#017) lets
      the feed skip the reminder for a bill that pays itself.
    - goal: each goal with a target_date on/after as_of.
    - item: every shopping_list / on_the_way row carrying a need_by, kept
      while need_by is no more than 14 days past as_of (recent misses still
      matter; ancient ones are list rot, not appointments).

    Clock-free: callers pass as_of (ISO date); as_of=None returns [] purely so
    the derivation tripwire can call it bare. Tripwire-uncontaminatable by
    construction — reads bills/bill_payments/goals/items, never transactions
    (bill amounts are defined_cents, deliberately, for exactly this reason).
    Integer cents throughout; rendering to ICS text is the route's job."""
    if as_of is None:
        return []
    anchor = date.fromisoformat(as_of)
    start = anchor.year * 12 + anchor.month - 1
    periods = [f"{i // 12:04d}-{i % 12 + 1:02d}"
               for i in range(start, start + months_ahead)]

    events = []
    marks = ",".join("?" * len(periods))
    paid = {(r["bill_id"], r["period"]) for r in db.execute(
        f"SELECT bill_id, period FROM bill_payments WHERE period IN ({marks})",
        periods)}
    for b in db.execute("SELECT * FROM bills WHERE active = 1 ORDER BY due_day, name"):
        for period in periods:
            if not bill_due_in(b, period):
                continue
            events.append({
                "kind": "bill", "uid": f"ledger-bill-{b['id']}-{period}",
                "date": _clamped_due_date(period, b["due_day"]).isoformat(),
                "name": b["name"], "amount_cents": b["amount_cents"],
                "paid": (b["id"], period) in paid,
                "autopay": bool(b["autopay"]),
            })

    for g in db.execute("SELECT id, name, target_cents, target_date FROM goals "
                        "WHERE target_date IS NOT NULL AND target_date >= ? "
                        "ORDER BY target_date, name", (as_of,)):
        events.append({
            "kind": "goal", "uid": f"ledger-goal-{g['id']}",
            "date": g["target_date"], "name": g["name"],
            "target_cents": g["target_cents"],
        })

    floor = (anchor - timedelta(days=14)).isoformat()
    for item in shopping_list(db) + on_the_way(db):
        # C-4: an item snoozed to a future date is hidden in the app's shopping
        # view, so it must not surface on the subscribed calendar either — the
        # two would otherwise disagree. shopping_list keeps snoozed rows (snooze
        # is a view concern); here, being clock-aware via as_of, we drop them.
        snoozed = item["snoozed_until"] and item["snoozed_until"] > as_of
        if item["need_by"] and item["need_by"] >= floor and not snoozed:
            events.append({
                "kind": "item", "uid": f"ledger-item-{item['id']}",
                "date": item["need_by"], "name": item["name"],
                "status": item["status"], "store": item["store"],
            })

    events.sort(key=lambda e: (e["date"], e["kind"], e["name"]))
    return events


def activity_digest(db, since=None, now=None):
    """What changed — every executed write in [since, now) from audit_log,
    grouped, plus the count of proposals awaiting human approval right now. The
    data behind the activity digest read (the Pi issue jobs that once consumed
    it were retired Nov 5, 2026; approvals are now an Ask check-in)
    (NOTIFICATIONS-DESIGN). Reads audit_log + pending_actions, NEVER
    transactions, so it can't contaminate a money read (tripwire-safe) and moves
    no number. Clock-free: the caller passes `since`/`now` (ISO-8601); both
    default to None and return an empty digest purely so the derivation tripwire
    can call it bare, the same convention as calendar_events. 'sync' rows (the
    routine bank feed) are counted only in `sync_writes`; `by_actor` and
    `by_action` group the human/assistant writes the digest is really for, so a
    manual UI entry (a `ui:` record_transaction) is itemized while the routine
    feed, whose verb is always record_transaction, stays a single aggregate.
    `total` still counts every row. The caller phrases the names — the
    presentation stays at the edge, integer counts here."""
    if since is None or now is None:
        return {"since": since, "until": now, "total": 0,
                "assistant_and_human_writes": 0, "sync_writes": 0,
                "by_actor": [], "by_action": [], "pending_approvals": 0}
    rows = db.execute(
        "SELECT actor, action FROM audit_log WHERE at >= ? AND at < ? ORDER BY at",
        (since, now)).fetchall()
    by_actor, by_action = {}, {}
    sync_n = human_n = 0
    for r in rows:
        if r["actor"] == "sync":
            sync_n += 1
            continue   # counted only in sync_writes; kept out of the breakdowns
        human_n += 1
        by_actor[r["actor"]] = by_actor.get(r["actor"], 0) + 1
        by_action[r["action"]] = by_action.get(r["action"], 0) + 1
    pending = db.execute(
        "SELECT COUNT(*) FROM pending_actions WHERE status = 'pending' "
        "AND expires_at > ?", (now,)).fetchone()[0]
    return {
        "since": since, "until": now, "total": len(rows),
        "assistant_and_human_writes": human_n, "sync_writes": sync_n,
        "by_actor": [{"actor": a, "count": n} for a, n
                     in sorted(by_actor.items(), key=lambda kv: (-kv[1], kv[0]))],
        "by_action": [{"action": act, "count": n} for act, n
                      in sorted(by_action.items(), key=lambda kv: (-kv[1], kv[0]))],
        "pending_approvals": pending,
    }


# ─────────────── receipts (INVENTORY-DESIGN, receipt-scan amendment) ───────
# Read-time helpers for the receipt review sheet. Nothing here is stored: the
# "memory" of how a printed line maps to a pantry item is just the newest
# confirmed receipt_lines row with the same printed text, found on read.

RECEIPT_CHARGE_WINDOW_DAYS = 3


def receipt_text_key(text):
    """A printed receipt line reduced to what identifies it: case-folded,
    punctuation to spaces, whitespace collapsed ("GV 2% MLK  GAL." →
    "gv 2% mlk gal"). Digits and % are kept — "2%" vs "1%" milk, a SKU."""
    return " ".join(re.sub(r"[^0-9a-z%]+", " ", (text or "").casefold()).split())


def receipt_store_key(store):
    """A store name reduced for comparison: letters and digits only
    ("Trader Joe's" and "TRADER JOES" → "traderjoes")."""
    return re.sub(r"[^0-9a-z]+", "", (store or "").casefold())


def _name_words(text):
    return set(re.findall(r"[0-9a-z]+", (text or "").casefold()))


def receipt_store_names(db):
    """Every store name the household already uses — on pantry items (#014)
    and on saved receipts — one spelling per store (the most common, then the
    newest), A→Z. Feeds the review sheet's store suggestions so "SHOPRITE #312"
    becomes the "ShopRite" the shopping list already groups by."""
    counts = {}
    for r in db.execute(
            "SELECT store FROM items WHERE active = 1 AND store IS NOT NULL "
            "UNION ALL SELECT store FROM receipts WHERE active = 1"):
        counts[r[0]] = counts.get(r[0], 0) + 1
    best = {}
    for name, n in counts.items():
        key = receipt_store_key(name)
        if not key:
            continue
        if key not in best or n > counts[best[key]]:
            best[key] = name
    return sorted(best.values(), key=str.casefold)


def receipt_canonical_store(db, store=None):
    """The household's own spelling of a store, when the receipt's name is
    the same store (equal keys, or one key starting the other — "shoprite"
    vs "shopriteofpiscataway"); otherwise the name as read."""
    key = receipt_store_key(store)
    if not key:
        return store
    for name in receipt_store_names(db):
        other = receipt_store_key(name)
        if other == key or (len(other) >= 4 and key.startswith(other)) \
                or (len(key) >= 4 and other.startswith(key)):
            return name
    return store


def receipt_line_suggestions(db, store=None, lines=None):
    """What the review sheet should pre-select for each receipt line.

    lines — [{raw_text, name, kind, item_hint}] as the reader returned them
    (name = a cleaned-up product name, kind ∈ product|fee|discount|other,
    item_hint = the reader's guess at an existing item id, or None).

    For each line, in order, the first rule that fires:
      1. remembered — the newest saved line with the same printed text at this
         store says what it was: that item (if still active), or skip;
      2. remembered — the same, at any store;
      3. guess — the reader's item_hint, if it names an active item;
      4. name — an active item whose name is the cleaned name, or whose every
         word appears in it ("Milk" in "2% milk, gallon");
      5. new — a product line becomes a new staple under its cleaned name;
         anything else (a fee, tax, a discount) is skipped.
    Returns one {action, item_id, name, source} per line, same order. Reads
    items and receipt tables only — no transaction is read, so no inflow can
    reach it. Bare call (no lines) → []."""
    if not lines:
        return []
    items = {r["id"]: r for r in db.execute(
        "SELECT id, name, kind FROM items WHERE active = 1")}
    store_key = receipt_store_key(store)
    at_store, anywhere = {}, {}
    for r in db.execute(
            "SELECT l.raw_text, l.item_id, rc.store FROM receipt_lines l "
            "JOIN receipts rc ON rc.id = l.receipt_id WHERE rc.active = 1 "
            "ORDER BY rc.id DESC, l.position"):
        key = receipt_text_key(r["raw_text"])
        if not key:
            continue
        anywhere.setdefault(key, r["item_id"])
        if receipt_store_key(r["store"]) == store_key:
            at_store.setdefault(key, r["item_id"])

    by_name = {}
    for r in sorted(items.values(), key=lambda r: r["id"]):
        by_name.setdefault(r["name"].casefold(), r)

    def remembered(memory, key):
        if key not in memory:
            return None
        item_id = memory[key]
        if item_id is None:
            return {"action": "skip", "item_id": None, "name": None,
                    "source": "remembered"}
        if item_id in items:
            return {"action": "item", "item_id": item_id,
                    "name": items[item_id]["name"], "source": "remembered"}
        return None   # the remembered item is gone — decide afresh

    out = []
    for line in lines:
        key = receipt_text_key(line.get("raw_text"))
        clean = (line.get("name") or "").strip()
        pick = remembered(at_store, key) or remembered(anywhere, key)
        hint = line.get("item_hint")
        if pick is None and isinstance(hint, int) and hint in items:
            pick = {"action": "item", "item_id": hint,
                    "name": items[hint]["name"], "source": "guess"}
        if pick is None and clean:
            row = by_name.get(clean.casefold())
            if row is None:
                words = _name_words(clean) | _name_words(line.get("raw_text"))
                fits = [r for r in items.values()
                        if _name_words(r["name"]) and _name_words(r["name"]) <= words]
                # The most specific fit wins ("Oat milk" over "Milk"); ties → oldest.
                fits.sort(key=lambda r: (-len(_name_words(r["name"])), r["id"]))
                row = fits[0] if fits else None
            if row is not None:
                pick = {"action": "item", "item_id": row["id"],
                        "name": row["name"], "source": "name"}
        if pick is None:
            if line.get("kind") == "product" and clean:
                pick = {"action": "new", "item_id": None, "name": clean,
                        "source": "new"}
            else:
                pick = {"action": "skip", "item_id": None, "name": clean or None,
                        "source": "not an item"}
        out.append(pick)
    return out


def receipt_charge_candidates(db, store=None, purchased_on=None,
                              total_cents=None, limit=5):
    """The bank charges a receipt most likely IS: outflows dated within 3 days
    of the receipt that are not a settlement, not marked as a transfer, not a
    bill Ledger logged itself, and not already on another saved receipt —
    qualifying on the exact printed total, or on a store word (≥ 4 letters)
    in the charge's description.

    Ranked exact total AND store name first, then exact total, then store
    name; then closest date, then newest. Reads OUTFLOWS only (direction =
    'out'), so it is not tripwire-exempt. Bare call (no date) → [], so the
    tripwire can call it with just `db`. Integer cents; stores nothing."""
    if purchased_on is None:
        return []
    try:
        day = date.fromisoformat(purchased_on)
    except (TypeError, ValueError):
        return []
    start = (day - timedelta(days=RECEIPT_CHARGE_WINDOW_DAYS)).isoformat()
    end = (day + timedelta(days=RECEIPT_CHARGE_WINDOW_DAYS)).isoformat()
    store_words = {w for w in _name_words(store) if len(w) >= 4}
    rows = db.execute(
        """SELECT t.id, t.txn_date, t.amount_cents, t.description
           FROM transactions t
           WHERE t.direction = 'out' AND t.is_transfer = 0
             AND t.source NOT IN ('settlement', 'bill')
             AND t.txn_date BETWEEN ? AND ?
             AND NOT EXISTS (SELECT 1 FROM receipts r
                             WHERE r.txn_id = t.id AND r.active = 1)""",
        (start, end)).fetchall()
    out = []
    for r in rows:
        desc_words = _name_words(r["description"])
        squashed = receipt_store_key(r["description"])
        name_match = bool(store_words and (
            store_words & desc_words
            or any(w in squashed for w in store_words)))
        exact = total_cents is not None and r["amount_cents"] == total_cents
        if not (exact or name_match):
            continue
        out.append({
            "txn_id": r["id"], "txn_date": r["txn_date"],
            "amount_cents": r["amount_cents"], "description": r["description"],
            "exact_total": exact, "store_match": name_match,
            "days_from_receipt": (date.fromisoformat(r["txn_date"]) - day).days,
        })
    out.sort(key=lambda c: (not (c["exact_total"] and c["store_match"]),
                            not c["exact_total"], not c["store_match"],
                            abs(c["days_from_receipt"]), -c["txn_id"]))
    return out[:limit]


def receipt_totals_check(lines, tax_cents=None, total_cents=None):
    """Do the read lines add up to the printed total? A pure check on the
    reader's draft (no db): the sum of every line price (discounts negative,
    fees included) plus tax, against the total. Returns
    {lines_total_cents, missing_prices, expected_cents, difference_cents,
    adds_up} — adds_up is None when it can't be judged (no total, or a line
    whose price couldn't be read). Integer cents throughout."""
    prices = [l.get("price_cents") for l in lines or []]
    missing = sum(1 for p in prices if p is None)
    lines_total = sum(p for p in prices if p is not None)
    computed = lines_total + (tax_cents or 0)
    adds_up = difference = None
    if total_cents is not None and not missing:
        difference = total_cents - computed
        adds_up = difference == 0
    return {"lines_total_cents": lines_total, "missing_prices": missing,
            "expected_cents": computed, "difference_cents": difference,
            "adds_up": adds_up}


# ─────────────── check-ins (Ask starts the conversation, #019) ─────────────
#
# The assistant opens a conversation on its own ("Coffee is usually restocked
# every 12 days. Running low?"). WHICH check-ins exist is decided here, by
# plain rules over the derivations the app already trusts, so it costs nothing
# to compute and no model runs until a person taps to chat. The wording lives
# in render.js (presentation), the per-person "stop asking" rows in
# check_in_mutes (#019). Nothing here writes or stores anything.

# Every kind, in the order a settings list shows them. actions.py imports this
# so a mute key can only name a real kind.
CHECK_IN_KINDS = ("bill_due", "bill_looks_paid", "budget", "spend_spike",
                  "unusual_charge", "restock_due", "order_waiting",
                  "approval_waiting", "ops_health")

# Lower = more pressing. A missed bill outranks a coffee restock.
_CHECK_IN_PRIORITY = {
    ("ops_health", "red"): 5, ("approval_waiting", None): 12,
    ("ops_health", "stale"): 18, ("ops_health", "amber"): 35,
    ("bill_due", "overdue"): 10, ("bill_looks_paid", None): 15,
    ("bill_due", "soon"): 20, ("budget", "over"): 25,
    ("unusual_charge", None): 30, ("restock_due", None): 40,
    ("order_waiting", None): 45, ("budget", "near"): 50,
    ("spend_spike", None): 55,
}

CHECK_IN_BILL_SOON_DAYS = 3      # "rent is due in 3 days"
CHECK_IN_RESTOCK_AHEAD_DAYS = 2  # ask a little before the forecast date
CHECK_IN_RESTOCK_MAX_LATE = 45   # past this it's list rot (stale_staples' job)
CHECK_IN_ORDER_WAIT_DAYS = 7     # matches the Pantry's "still waiting?" nudge
CHECK_IN_BUDGET_NEAR_PCT = 90
CHECK_IN_OPS_STALE_HOURS = 26    # the guardian runs daily at 07:00; 2h slack
CHECK_IN_OPS_MAX_PROBLEMS = 5    # lines carried on a health check-in

UNUSUAL_WINDOW_DAYS = 7          # how recent a charge must be to ask about it
UNUSUAL_HISTORY_DAYS = 365       # how far back "the usual" looks
UNUSUAL_MIN_PRIOR = 3            # need a real history at that merchant
UNUSUAL_RATIO = 2                # at least double the usual...
UNUSUAL_MIN_OVER_CENTS = 2500    # ...and at least $25 more, so $3 → $7 is quiet


def unusual_charges(db, as_of=None):
    """Recent charges that are much bigger than usual for their merchant — "the
    Verizon bill was $212, it's usually $85". For each outflow in the
    UNUSUAL_WINDOW_DAYS up to `as_of`: the merchant key (_normalize_merchant)
    must have >= UNUSUAL_MIN_PRIOR earlier charges in the last year, and this
    one must be >= UNUSUAL_RATIO x their median AND >= UNUSUAL_MIN_OVER_CENTS
    above it. A heads-up, never an authority.

    OUTFLOWS ONLY (direction='out'), never a transfer, settlement or a bill
    transaction Ledger logged itself. Clock-free: `as_of` (ISO date) is
    required; None returns [] so the tripwire can call it bare. Integer cents;
    biggest jump first."""
    if as_of is None:
        return []
    anchor = date.fromisoformat(as_of)
    window_start = anchor - timedelta(days=UNUSUAL_WINDOW_DAYS - 1)
    history_start = anchor - timedelta(days=UNUSUAL_HISTORY_DAYS)
    rows = db.execute(
        """SELECT id, txn_date, amount_cents, description, category
           FROM transactions
           WHERE direction = 'out' AND is_transfer = 0
             AND source NOT IN ('settlement', 'bill')
             AND txn_date BETWEEN ? AND ?
           ORDER BY txn_date, id""",
        (history_start.isoformat(), as_of + "￿")).fetchall()
    by_merchant = {}
    for r in rows:
        key = _normalize_merchant(r["description"])
        if key:
            by_merchant.setdefault(key, []).append(r)
    out = []
    for key, charges in by_merchant.items():
        for i, r in enumerate(charges):
            if r["txn_date"][:10] < window_start.isoformat():
                continue
            prior = [p["amount_cents"] for p in charges[:i]
                     if p["txn_date"][:10] < r["txn_date"][:10]]
            if len(prior) < UNUSUAL_MIN_PRIOR:
                continue
            usual = _median_int(prior)
            over = r["amount_cents"] - usual
            if usual <= 0 or r["amount_cents"] < UNUSUAL_RATIO * usual \
                    or over < UNUSUAL_MIN_OVER_CENTS:
                continue
            out.append({
                "txn_id": r["id"], "txn_date": r["txn_date"][:10],
                "description": r["description"], "merchant": key,
                "category": r["category"], "amount_cents": r["amount_cents"],
                "usual_cents": usual, "over_cents": over,
                "prior_count": len(prior),
            })
    out.sort(key=lambda u: (-u["over_cents"], u["txn_id"]))
    return out


def _iso_to_epoch(ts):
    """Seconds since the epoch for an ISO-8601 timestamp with an offset, or
    None when it can't be read. A naive timestamp is taken as UTC."""
    try:
        dt = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def approvals_waiting(db, now=None, member_id=None):
    """Two-phase proposals still waiting on a person's yes (pending_actions,
    #007/#016) — the check-in that replaces the old Pi approval-alert job.
    TERSE by the same rule that job kept (NOTIFICATIONS-DESIGN privacy): the
    kind, who proposed it and when it expires, never the payload, the match
    phrase, an amount or the confirmation token. Only rows `member_id` could
    actually confirm (#016: a proposal bound to another member is theirs); a
    bare member_id lists them all. Clock-free: `now` (ISO-8601) is required;
    None returns []. Reads no money table."""
    if now is None:
        return []
    now_epoch = _iso_to_epoch(now)
    rows = db.execute(
        "SELECT p.id, p.action_type, p.created_at, p.expires_at, "
        "p.proposed_by_user, t.label AS proposer_label "
        "FROM pending_actions p LEFT JOIN api_tokens t ON t.id = p.created_by "
        "WHERE p.status = 'pending' ORDER BY p.created_at, p.id").fetchall()
    out = []
    for r in rows:
        exp = _iso_to_epoch(r["expires_at"])
        if exp is None or now_epoch is None or exp <= now_epoch:
            continue
        if member_id is not None and r["proposed_by_user"] is not None \
                and r["proposed_by_user"] != member_id:
            continue
        out.append({"pending_id": r["id"], "action_type": r["action_type"],
                    "proposed_by": r["proposer_label"] or "in the app",
                    "proposed_at": r["created_at"], "expires_at": r["expires_at"],
                    "expires_in_hours": max(0, (exp - now_epoch) // 3600)})
    return out


def ops_health_check_in(status, now=None):
    """The Pi guardian's latest verdict as at most one check-in fact dict
    (or None when there's nothing to say). `status` is what the app read from
    the guardian's ops-status.json (deploy/ops-health-check.sh):
      None                 — health isn't being checked here (no check-in)
      {"missing": True}    — no status file (never ran, or not refreshed)
      {"unreadable": True} — the file is there but isn't valid status JSON
      otherwise the parsed file: {level: green|amber|red, checked_at,
      checked_epoch, problems: [{severity, text}], ok_count}.
    A green verdict says nothing. Amber/red carry the problem lines. A
    missing, unreadable or older-than-CHECK_IN_OPS_STALE_HOURS file is
    itself a check-in ('stale'), because a guardian that stopped reporting
    is exactly the failure nobody would otherwise notice. Clock-free: `now`
    (ISO-8601) is required for the age; None returns None. Pure: no db."""
    if status is None or now is None:
        return None
    now_epoch = _iso_to_epoch(now)
    if now_epoch is None:
        return None
    if status.get("missing") or status.get("unreadable"):
        return {"level": "stale",
                "reason": "missing" if status.get("missing") else "unreadable",
                "checked_at": None, "age_hours": None, "problems": []}
    checked_epoch = status.get("checked_epoch")
    if not isinstance(checked_epoch, int):
        checked_epoch = _iso_to_epoch(status.get("checked_at"))
    if checked_epoch is None:
        return {"level": "stale", "reason": "unreadable", "checked_at": None,
                "age_hours": None, "problems": []}
    age_h = max(0, (now_epoch - checked_epoch) // 3600)
    if age_h > CHECK_IN_OPS_STALE_HOURS:
        return {"level": "stale", "reason": "old",
                "checked_at": status.get("checked_at"), "age_hours": age_h,
                "problems": []}
    level = status.get("level")
    if level not in ("amber", "red"):
        return None
    problems = [{"severity": p.get("severity"), "text": p.get("text", "")}
                for p in status.get("problems") or ()
                if isinstance(p, dict) and p.get("text")]
    # Critical lines first, then warnings, in the guardian's own order.
    problems.sort(key=lambda p: p["severity"] != "crit")
    return {"level": level, "reason": None,
            "checked_at": status.get("checked_at"), "age_hours": age_h,
            "problems": problems[:CHECK_IN_OPS_MAX_PROBLEMS],
            "problem_count": len(problems)}


def check_in_is_muted(key, kind, mutes, as_of):
    """True when this person's mutes silence the check-in: a whole-kind mute
    ('kind:<kind>') or this exact key, either with no end date or ending
    after `as_of`. A snooze that has run out no longer counts."""
    for m in mutes or ():
        if m["key"] not in (key, f"kind:{kind}"):
            continue
        if m["until"] is None or m["until"] > as_of:
            return True
    return False


def _period_of(day):
    return day.strftime("%Y-%m")


def _next_period(period):
    year, month = (int(p) for p in period.split("-"))
    return f"{year + (month == 12):04d}-{month % 12 + 1:02d}"


def check_ins(db, as_of=None, mutes=None, now=None, member_id=None,
              ops_status=None):
    """The things worth asking a person about today, most pressing first —
    the data behind the Ask tab's check-in pop-up. Each is
    {key, kind, level, priority, ...facts}; `key` names the INSTANCE (a bill
    and its month, an item and its forecast date) so dismissing one doesn't
    silence the next. `mutes` are that person's check_in_mutes rows; muted
    check-ins are dropped here (check_in_is_muted).

    The rules, each over a derivation another screen already shows:
      bill_due        active, not-autopay bill unpaid for its month, due within
                      CHECK_IN_BILL_SOON_DAYS or already past due this month
                      (the Calendar's own months: this one, plus next month's
                      first days), or an unpaid one-time bill from any
                      earlier month. Not raised when a charge looks like it paid it.
      bill_looks_paid bill_payment_candidates — "a charge looks like it paid
                      rent; link it?" (any bill, autopay included).
      budget          budget_status for this month at >= 90% (near) or over.
      spend_spike     anomaly_flags for this month, when no budget check-in
                      already covers that category.
      unusual_charge  unusual_charges — a recent charge way above its usual.
      restock_due     restock_forecast for a STOCKED staple whose predicted
                      date is within CHECK_IN_RESTOCK_AHEAD_DAYS (or past, up
                      to CHECK_IN_RESTOCK_MAX_LATE), not snoozed on the item.
      order_waiting   on_the_way rows ordered >= CHECK_IN_ORDER_WAIT_DAYS ago.
      approval_waiting approvals_waiting — a proposal this person can confirm
                      (needs `now`; `member_id` scopes it to their own).
      ops_health      ops_health_check_in — the Pi guardian found amber/red
                      problems, or stopped reporting (needs `now` and the
                      `ops_status` the caller read; None skips it).

    Clock-free: `as_of` (ISO date, the viewer's today) is required; None
    returns [] so the tripwire can call it bare. Reads only; never touches
    money, never writes. Budget and spike read spending_summary (refund-
    netted, the same bounded reason budget_status/anomaly_flags are
    tripwire-exempt); every other rule reads outflows only."""
    if as_of is None:
        return []
    today = date.fromisoformat(as_of)
    period = _period_of(today)
    out = []

    def add(kind, level, key, **facts):
        out.append({"key": key, "kind": kind, "level": level,
                    "priority": _CHECK_IN_PRIORITY[(kind, level)], **facts})

    # Bills: this month and next (rent due on the 1st, asked on the 30th).
    periods = (period, _next_period(period))
    looks_paid = {}
    for p in periods:
        for c in bill_payment_candidates(db, p):
            looks_paid[(c["bill_id"], p)] = c
    paid = {(r["bill_id"], r["period"]) for r in db.execute(
        "SELECT bill_id, period FROM bill_payments")}
    for b in db.execute("SELECT * FROM bills WHERE active = 1 ORDER BY due_day, name"):
        if b["one_time"] and b["start_period"] < period:
            due_in = (b["start_period"],)          # still owed from before
        else:
            due_in = tuple(p for p in periods if bill_due_in(b, p))
        for p in due_in:
            if (b["id"], p) in paid:
                continue
            due = _clamped_due_date(p, b["due_day"])
            days = (due - today).days
            cand = looks_paid.get((b["id"], p))
            if cand is not None and days <= LOOKS_PAID_DAYS:
                add("bill_looks_paid", None, f"bill_looks_paid:{b['id']}:{p}",
                    bill_id=b["id"], name=b["name"], period=p,
                    due_date=due.isoformat(), amount_cents=b["amount_cents"],
                    txn_id=cand["txn_id"], txn_date=cand["txn_date"],
                    txn_amount_cents=cand["amount_cents"],
                    txn_description=cand["description"], reason=cand["reason"])
                continue
            if b["autopay"]:
                continue
            if days < 0:
                level = "overdue"
            elif 0 <= days <= CHECK_IN_BILL_SOON_DAYS:
                level = "soon"
            else:
                continue
            add("bill_due", level, f"bill_due:{b['id']}:{p}",
                bill_id=b["id"], name=b["name"], period=p,
                due_date=due.isoformat(), days=days,
                amount_cents=b["amount_cents"])

    # Budgets, then spikes in categories no budget check-in already covers.
    budgeted = set()
    for s in budget_status(db, period)["budgets"]:
        if s["pct"] is None or s["pct"] < CHECK_IN_BUDGET_NEAR_PCT:
            continue
        level = "over" if s["over"] else "near"
        budgeted.add(s["category"])
        add("budget", level, f"budget:{s['category']}:{period}:{level}",
            category=s["category"], period=period, pct=s["pct"],
            budgeted_cents=s["budgeted_cents"], actual_cents=s["actual_cents"],
            remaining_cents=s["remaining_cents"])
    for a in anomaly_flags(db, month=period):
        if a["category"] in budgeted:
            continue
        add("spend_spike", None, f"spend_spike:{a['category']}:{period}",
            category=a["category"], period=period, pct_over=a["pct_over"],
            current_cents=a["current_cents"], baseline_cents=a["baseline_cents"])

    for u in unusual_charges(db, as_of):
        add("unusual_charge", None, f"unusual_charge:{u['txn_id']}", **u)

    # Pantry.
    ahead = (today + timedelta(days=CHECK_IN_RESTOCK_AHEAD_DAYS)).isoformat()
    for f in restock_forecast(db):
        if f["status"] != "stocked" or f["predicted_date"] > ahead:
            continue
        if f["snoozed_until"] and f["snoozed_until"] > as_of:
            continue
        late = (today - date.fromisoformat(f["predicted_date"])).days
        if late > CHECK_IN_RESTOCK_MAX_LATE:
            continue
        add("restock_due", None,
            f"restock_due:{f['item_id']}:{f['predicted_date']}",
            item_id=f["item_id"], name=f["name"], store=f["store"],
            interval_days=f["interval_days"],
            interval_source=f["interval_source"],
            last_purchase=f["last_purchase"],
            predicted_date=f["predicted_date"], days_late=late)
    wait_floor = (today - timedelta(days=CHECK_IN_ORDER_WAIT_DAYS)).isoformat()
    for it in on_the_way(db):
        ordered_on = (it["updated_at"] or "")[:10]
        if not ordered_on or ordered_on > wait_floor:
            continue
        if it["snoozed_until"] and it["snoozed_until"] > as_of:
            continue
        add("order_waiting", None, f"order_waiting:{it['id']}:{ordered_on}",
            item_id=it["id"], name=it["name"], store=it["store"],
            ordered_on=ordered_on,
            days_waiting=(today - date.fromisoformat(ordered_on)).days)

    # Upkeep: the approvals queue and the Pi's own health (both replace Pi
    # jobs that filed GitHub issues nobody read).
    for a in approvals_waiting(db, now, member_id):
        add("approval_waiting", None, f"approval_waiting:{a['pending_id']}", **a)
    h = ops_health_check_in(ops_status, now)
    if h is not None:
        # Keyed by the verdict's day, so dismissing today's report doesn't
        # silence tomorrow's if it's still broken; a stale guardian asks again
        # each day until it reports.
        day = (h["checked_at"] or "")[:10] if h["level"] != "stale" else as_of
        facts = {k: v for k, v in h.items() if k != "level"}
        add("ops_health", h["level"], f"ops_health:{h['level']}:{day or as_of}",
            **facts)

    out = [c for c in out
           if not check_in_is_muted(c["key"], c["kind"], mutes, as_of)]
    out.sort(key=lambda c: (c["priority"], c["key"]))
    return out


# ─────────────── bank accounts: whose synced account is whose (migration #020) ──

def _sync_account(external_id):
    """The SimpleFIN account id inside 'simplefin:<account>:<txn>', or None."""
    if not external_id or not external_id.startswith("simplefin:"):
        return None
    parts = external_id.split(":", 2)
    return parts[1] if len(parts) == 3 and parts[1] else None


def account_owner(db, account_id=None):
    """Whose bank account this is (a member id), or None when nobody set it.
    The sync asks this for every row it imports."""
    if not account_id:
        return None
    row = db.execute("SELECT member_id FROM bank_accounts WHERE account_id = ?",
                     (account_id,)).fetchone()
    return row["member_id"] if row else None


def joint_accounts(db):
    """The synced bank accounts marked joint (migration #021): a sorted list
    of account ids. A charge from one is household money, imported as shared
    with the payer's share at 100% so it moves nobody's balance."""
    return [r["account_id"] for r in db.execute(
        "SELECT account_id FROM bank_accounts WHERE joint = 1 ORDER BY account_id")]


def _is_joint_charge(row, payer_bp, joint_ids):
    """True when a transaction is a charge from a joint account recorded the
    joint way (shared, payer's share 100%): what the UI labels "Joint".
    Derived from the row's shape plus its account, never stored. `row` needs
    source, direction, is_shared and external_id."""
    if row["source"] != "simplefin" or row["direction"] != "out":
        return False
    if _sync_account(row["external_id"]) not in joint_ids:
        return False
    return bool(row["is_shared"]) and payer_bp == 10000


# Charges that move money rather than buy something the two of you share: a
# credit card bill payment (the purchases on that card already count, or are
# that person's own debt), a person-to-person payment, a bank fee or interest,
# a transfer between accounts. Imported as the owner's own spending even on a
# card that starts charges shared, so they can never drift the balance. Upper
# case, matched against the raw bank description.
_MONEY_MOVEMENT = re.compile(
    r"CC PYMT|CREDIT ?CARD|CREDIT CRD|CRCARDPMT|APPLECARD|CARD (?:PAYMENT|PMT)"
    r"|E-?PAYMENT|MOBILE PMT|PAYMENT THANK YOU"
    r"|VENMO|ZELLE|CASH ?APP|PMNT SENT"
    r"|INTEREST CHARGE|MAINTENANCE FEE|LATE FEE|OVERDRAFT|FOREIGN TRANSACTION FEE"
    r"|ONLINE (?:BANKING )?TRANSFER|TRANSFER TO")
_BILL_NEAR_BP = 5000   # within ±50% of the bill's usual amount, as bill matching
_MEMORY_LOOKBACK = 500  # most recent person edits searched for a merchant


def _payer_pct(db, txn_id, paid_by):
    row = db.execute("SELECT share_bp FROM splits WHERE transaction_id = ? "
                     "AND member_id = ?", (txn_id, paid_by)).fetchone()
    return 50 if row is None else row["share_bp"] // 100


def import_share(db, account_id=None, description="", amount_cents=0):
    """How the sync should record a NEW charge from a bank account: shared
    (and the payer's share) or as the owner's own spending, with why. The
    signals, strongest first:

      1. "joint": a joint account (#021): shared, payer's share 100%, so it
         is household spending that moves nobody's balance.
      2. "bill": same merchant as the bank charge linked to an active bill
         last time, at an amount within ±50% of the bill's usual: recorded
         the way that charge is now (rent stays split however you split it).
      3. "you decided before": the most recent synced charge from the same
         merchant whose Shared setting a person saved (an edit_transaction
         by a person, never the sync or a script): recorded that way.
      4. "money movement": a card bill payment, Venmo/Zelle, bank fee or
         interest, or a transfer: the owner's own (not shared).
      5. "card default": the account's shared_default (#022). Off unless a
         person turns it on, so an unknown charge starts as the owner's own
         spending and only a person makes it shared.

    Returns {"is_shared", "payer_share_pct", "why"}. Pure read; the sync
    passes the result to record_transaction. Called bare (the tripwire) it
    answers the default for an unknown account."""
    if account_id and db.execute(
            "SELECT 1 FROM bank_accounts WHERE account_id = ? AND joint = 1",
            (account_id,)).fetchone():
        return {"is_shared": True, "payer_share_pct": 100, "why": "joint"}
    key = _normalize_merchant(description)
    if key:
        seen_bills = set()
        for r in db.execute(
                """SELECT bp.bill_id, b.amount_cents AS usual, t.id, t.description,
                          t.is_shared, t.paid_by
                   FROM bill_payments bp
                   JOIN bills b ON b.id = bp.bill_id AND b.active = 1
                   JOIN transactions t ON t.id = bp.txn_id
                   WHERE t.source = 'simplefin' AND t.direction = 'out'
                   ORDER BY bp.period DESC, bp.id DESC""").fetchall():
            if r["bill_id"] in seen_bills:
                continue
            seen_bills.add(r["bill_id"])   # only the latest link per bill
            near = (abs(abs(amount_cents) - r["usual"]) * 10000
                    <= r["usual"] * _BILL_NEAR_BP)
            if near and _normalize_merchant(r["description"]) == key:
                shared = bool(r["is_shared"])
                return {"is_shared": shared,
                        "payer_share_pct": _payer_pct(db, r["id"], r["paid_by"])
                        if shared else 50, "why": "bill"}
        seen = set()
        for r in db.execute(
                """SELECT t.id, t.description, t.is_shared, t.paid_by
                   FROM audit_log a
                   JOIN transactions t ON a.target = 'transaction:' || t.id
                   WHERE a.action = 'edit_transaction'
                     AND (a.actor LIKE 'ui:%' OR a.actor LIKE 'mcp:%')
                     AND json_extract(a.detail_json, '$.changed.is_shared') IS NOT NULL
                     AND t.source = 'simplefin' AND t.direction = 'out'
                     AND t.is_transfer = 0
                   ORDER BY a.id DESC LIMIT ?""", (_MEMORY_LOOKBACK,)).fetchall():
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            if _normalize_merchant(r["description"]) == key:
                shared = bool(r["is_shared"])
                return {"is_shared": shared,
                        "payer_share_pct": _payer_pct(db, r["id"], r["paid_by"])
                        if shared else 50, "why": "you decided before"}
    if _MONEY_MOVEMENT.search((description or "").upper()):
        return {"is_shared": False, "payer_share_pct": 50, "why": "money movement"}
    row = db.execute("SELECT shared_default FROM bank_accounts WHERE account_id = ?",
                     (account_id,)).fetchone() if account_id else None
    shared = bool(row and row["shared_default"])
    return {"is_shared": shared, "payer_share_pct": 50, "why": "card default"}


_ACCOUNT_ROWS_SQL = """
    SELECT t.id, t.external_id, t.paid_by, t.txn_date, t.description,
           t.amount_cents, t.is_shared, t.source, t.direction,
           (SELECT s.share_bp FROM splits s WHERE s.transaction_id = t.id
                AND s.member_id = t.paid_by) AS payer_bp,
           EXISTS (SELECT 1 FROM links l WHERE l.link_type = 'settles'
                   AND l.to_id = t.id) AS settled
    FROM transactions t
    WHERE t.source = 'simplefin' AND t.direction = 'out'
    ORDER BY t.txn_date, t.id"""


def bank_accounts(db):
    """Every synced bank account Ledger knows, with whose it is and how its
    charges are credited today: the Accounts sheet and fix_payers.py read it.

    An account is known from a bank_accounts row (the sync notes each one it
    sees) or from its synced charges (accounts imported before migration
    #020). Per account: `charges` (synced money-out rows from it), `by_payer`
    ({member_id: count} as those rows are credited now), `joint` (marked as
    the household's, migration #021), and, when an owner or joint is set,
    `mismatched` (charges not recorded that way: credited to someone else, or
    for a joint account not recorded as joint) and `mismatched_open` (the
    ones no settle-up has closed yet). `label` is the SimpleFIN name, or
    "Account ending XXXX" until the sync has reported one. `sample` is the
    latest charge's description, so an unnamed account is still recognisable.

    Money-out rows only (direction='out', source='simplefin'), so no inflow
    can reach a count (tripwire-safe). Pure read; integer counts."""
    owners = {r["account_id"]: dict(r) for r in db.execute(
        "SELECT account_id, name, member_id, joint, shared_default FROM bank_accounts")}
    joint_ids = {k for k, v in owners.items() if v["joint"]}
    acc = {}
    for r in db.execute(_ACCOUNT_ROWS_SQL).fetchall():
        aid = _sync_account(r["external_id"])
        if aid is None:
            continue
        a = acc.setdefault(aid, {"charges": 0, "by_payer": {}, "last_date": None,
                                 "sample": None, "rows": []})
        a["charges"] += 1
        a["by_payer"][r["paid_by"]] = a["by_payer"].get(r["paid_by"], 0) + 1
        a["last_date"], a["sample"] = r["txn_date"], r["description"]
        a["rows"].append((r["paid_by"], bool(r["settled"]),
                          _is_joint_charge(r, r["payer_bp"], joint_ids)))
    out = []
    for aid in sorted(set(acc) | set(owners)):
        a = acc.get(aid, {"charges": 0, "by_payer": {}, "last_date": None,
                          "sample": None, "rows": []})
        o = owners.get(aid, {})
        member_id = o.get("member_id")
        joint = bool(o.get("joint"))
        mismatched = mismatched_open = 0
        if member_id is not None or joint:
            for paid_by, settled, is_joint in a["rows"]:
                wrong = (not is_joint) if joint else (paid_by != member_id)
                if wrong:
                    mismatched += 1
                    if not settled:
                        mismatched_open += 1
        name = o.get("name")
        out.append({
            "account_id": aid, "name": name,
            "label": name or f"Account ending {aid[-4:]}",
            "member_id": member_id, "joint": joint,
            "shared_default": bool(o.get("shared_default")),
            "charges": a["charges"],
            "by_payer": a["by_payer"], "last_date": a["last_date"],
            "sample": a["sample"], "mismatched": mismatched,
            "mismatched_open": mismatched_open,
        })
    return out


def payer_fixes(db, include_settled=False, account_id=None):
    """The synced charges not recorded the way their account says: credited
    to someone other than the account's owner, or, for a joint account, not
    recorded as joint (shared, payer's share 100%). What fix_payers.py would
    correct. Only accounts with an owner or joint set count; rows a settle-up
    already closed are left out unless `include_settled` (re-crediting a
    settled charge reopens it and moves the balance for a period you already
    squared). Oldest first. Each fix has `owner` (a member id, or None for a
    joint fix) and `joint`.

    Money-out rows only (direction='out', source='simplefin'); never a
    settlement, bill or manual row. Pure read; integer cents."""
    rules = {r["account_id"]: (r["member_id"], bool(r["joint"])) for r in db.execute(
        "SELECT account_id, member_id, joint FROM bank_accounts "
        "WHERE member_id IS NOT NULL OR joint = 1")}
    if account_id is not None:
        rules = {k: v for k, v in rules.items() if k == account_id}
    if not rules:
        return []
    joint_ids = {k for k, (_, j) in rules.items() if j}
    out = []
    for r in db.execute(_ACCOUNT_ROWS_SQL).fetchall():
        aid = _sync_account(r["external_id"])
        if aid not in rules:
            continue
        owner, joint = rules[aid]
        if joint:
            if _is_joint_charge(r, r["payer_bp"], joint_ids):
                continue
        elif r["paid_by"] == owner:
            continue
        if r["settled"] and not include_settled:
            continue
        out.append({
            "transaction_id": r["id"], "date": r["txn_date"],
            "description": r["description"], "amount_cents": r["amount_cents"],
            "is_shared": bool(r["is_shared"]), "settled": bool(r["settled"]),
            "account_id": aid, "paid_by": r["paid_by"],
            "owner": None if joint else owner, "joint": joint,
        })
    return out
