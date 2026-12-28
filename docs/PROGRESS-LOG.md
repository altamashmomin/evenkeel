# Ledger — progress log

The full append-only narrative of the `rework` build: every increment, its
gate result, deploy record, and the design decisions behind it. Split out of
`CLAUDE.md` on Aug 9, 2026 so that file stays the load-bearing rules; the
history before the split lives in git. **Append new increment records here.**

---

## Current position in the sequence

**Deployed to the Pi and live (July 26, 2026).** The whole `rework` is
running on the Raspberry Pi 5: a gunicorn systemd service (`pifinance`)
auto-starting on boot, real bank data synced (income included — a real
paycheck landed as income, not spend), a daily SimpleFIN sync timer
(`pifinance-sync.timer`, 06:30), and an off-Pi "golden" backup. `v1.0`
is tagged at the pristine baseline `41c2040` on origin.

Deploy deviated deliberately from `deploy/pi-deploy.md`'s "v1.0-first
then gated migration" plan: a fresh Pi has no data to protect, so we
deployed the current app (`rework` HEAD) directly via `migrate.py init
finance.db --live` (full v5 schema), created accounts, connected the
bank. `deploy.sh`'s gated-migration path is for FUTURE updates now that
`finance.db` holds real data.

**Repo topology — reconciled (July 26, 2026):** `main` == `rework`'s tree.
`origin/main` was `e8f27d6`, a stale schema-v3 "hardening" state one merge
commit off the shared base (its hardening content already lived in
`rework` via the July 19 merge). Fixed by a merge commit (`09c8694`) whose
first parent is the old `origin/main` (so the push fast-forwarded — no
history rewrite) and whose tree is byte-identical to `rework`; `main` now
reflects what's deployed. Future increments still land on `rework`, gate,
then deploy from `main` via `deploy.sh main` (fast-forward `main` to
`rework` per increment). Deploy facts: Pi user `altamash`, path `/home/altamash/pifinance`;
systemd units carry a `pi`/`/home/pi` assumption — rewrite with `sed` on
copy, never edit the tracked file (future `git pull` would conflict).
**Tailscale — done (Jul 26, 2026).** Phone access is live: Mac, iPhone,
and the Pi are all on the tailnet under `altamashmomin@`. Pi tailnet IP
`100.108.237.13`, MagicDNS name `raspberrypi`; the app is reachable at
`http://raspberrypi:8080` (or the 100.x IP) over a direct P2P link (~32ms,
not relayed). Verified end-to-end from this Mac (which is on the tailnet):
`/api/status` → 200, `{"logged_in":false,"setup_required":false}`. No open
deploy/infra tasks remain.

Done (sessions one and two, on `rework`; session one reviewed and
approved, session two awaiting review):
- Migration runner `migrate.py` + migration #001 (`schema_version`)
- The balance gate `gate.py` (snapshot / compare / run, enumerated
  expected diffs)
- Synthetic seed generator `seed_db.py` (frozen v1.0 DDL, faithful
  settlements)
- Migration #002 — `users` → `members` (ids preserved), split column
  exploded into basis-point `splits` rows, old column dropped; app +
  sync moved to members/splits with byte-identical API responses;
  gated with zero balance/monthly change (notes/002-gate-expectation)
- Migration #003 — `links` table, unwired; gated (one empty table)

Hardening (from `codex/rework-hardening`) reviewed, accepted, and merged
into `rework` (July 19, 2026):
- Schema is migration-owned end to end: `migrate.py init` creates fresh
  databases, app/sync verify migration history read-only at startup.
- The gate compares old code + untouched DB against new code + a
  separately migrated copy, via each version's own derivations.
- 15 regression tests, including byte-identical API parity (v1 vs
  current) and the finance.db name guard; `--live` flag added for the
  Pi's own deploy steps.
- The four review dispositions are settled — recorded under "Hardening
  dispositions" in CORE-DESIGN.md.

Verb extraction underway (one route per session):
- `settle_up` extracted (July 19, 2026): migration #004 (`audit_log`),
  `actions.py` registry born, settlement route is a thin caller; the
  verb writes row + splits + `settles` links + audit atomically. Gated
  (one empty table, zero number change); suite at 22 tests.

- `mark_bill_paid` + `unmark_bill_paid` extracted (July 19, 2026): bill
  pay/unpay routes are thin callers; unmark reverts links too. Bugfix
  alongside: deleting a settlement-covered transaction cleans up its
  links. Zero-diff gate; suite at 28 tests.

Correction pass (July 20, 2026) — Codex's nine-point review of the verb
extractions, implemented jointly (Codex commits ddf5f24..fe3d733, Claude
finished the baseline pin, auth parity, and --live proof):
- Synthetic clock explicit: `seed_db.py --as-of`; fixtures are pure
  functions of (seed, months, as_of); tests freeze 2026-07-19.
- Verbs own their transaction boundary (`action_transaction`: BEGIN
  IMMEDIATE, rollback on any failure, refuse pre-open transactions).
- Legacy split adapter honestly two-member-only with cardinality
  submission criteria; percentages parsed as exact basis points.
- `settle_up` is a command: server derives amount/ower/description from
  `compute_balance(as_of=...)`; caller values are stale-state assertions
  (curl-level arbitrary settlements now rejected — deliberate).
- Deletion centralized (`delete_transaction_graph`) with before-image
  audit details; settlement-history edit policy recorded in CORE-DESIGN
  for the coming `edit_transaction` extraction.
- Parity pinned to immutable baseline 41c2040 (→ `v1.0` tag later) and
  covers status/categories/unauthenticated surface. Suite at 35 tests;
  zero-diff gate dbd5cd4→HEAD.

- Goal verbs extracted (July 20, 2026): `create_goal`, `delete_goal`,
  `contribute_to_goal`, `withdraw_from_goal` — registry rows first, four
  verbs under the corrected contract, `/contribute` dispatches on sign
  (row stores the signed amount, the verb name records intent),
  `delete_goal` audits goal summary + contribution count + saved total
  before the cascade. `archive_goal`/`restore_goal` still deferred to
  their own migration increment. Zero-diff gate f39f3ba→HEAD; suite at
  43 tests.

- `edit_transaction` + `delete_transaction` extracted (July 22, 2026):
  transaction PUT/DELETE routes are thin callers. `edit_transaction`
  enforces the settlement-history edit policy — settlement rows refuse
  edits (delete and recreate is the correction path), and editing a
  covered ordinary row severs its incoming `settles` link in-verb,
  recorded in the audit detail, reopening the row for the next
  settlement. `delete_transaction` wraps the existing
  `delete_transaction_graph` helper with an audit row carrying the full
  before-image; deleting a settlement reopens everything it covered via
  the same graph cleanup. `payer_share_pct` moved from `app.py` into
  `actions.py` since the edit verb needs it to carry an untouched share
  forward. `set_splits` still deferred — no standalone caller exists
  yet. Zero-diff gate f31ab1f→133ca94 (fresh seeded `dev.db`, no
  `finance.db` yet — pre-step-0); suite at 59 tests.

- `record_transaction` extracted (July 22, 2026): the last verb in the
  extraction sequence. Unifies the UI's manual-entry insert and
  `simplefin_sync.py`'s insert — dedupe on `external_id` lives inside
  the verb (`ON CONFLICT DO NOTHING`, same as the deployed sync script
  used directly, now a no-op-not-an-error return value rather than a
  silent skip), `source` is a verb decision never taken from caller data
  (same discipline as `settle_up`/`mark_bill_paid`). Closes a real gap:
  manual entries previously wrote no audit row at all. `sync.py` drops
  its hand-rolled insert/split/`other_id` logic for one call per
  transaction, each committing independently now rather than the whole
  run sharing one transaction — matches every other verb's per-call
  atomicity. `set_splits` still deferred — no standalone caller exists.
  Zero-diff gate 9168edf→3ace89d (fresh seeded `dev.db`, no `finance.db`
  yet — pre-step-0); suite at 71 tests.

Verb extraction (CORE-DESIGN sequence step 5) is now complete: every
write path is a named verb in `actions.py`, and audit_log covers UI and
sync both.

Income build underway (CORE-DESIGN sequence step 6, per INCOME-DESIGN):
- Migration #005 — income classification foundation (July 22, 2026):
  `transactions` gains `direction` (`'out'`|`'in'`, default `'out'`) and
  `income_type` (NULL until classification lands); `income_rules` table,
  unwired. Schema only — no verb touches these columns yet, so every
  existing row keeps its exact meaning. `set_paid_by` references
  `members(id)` per CORE-DESIGN's amendment. Two product decisions
  settled going into this build: **refund netting stays honest** (a
  refund reduces its category's spend total in the month it lands,
  accepted dip and all) and **auto-rule suggestion waits for a repeat
  match** rather than firing on the first tag — robustness over fast
  convergence, both per Alta's call. Gated with the enumerated diff
  (one empty table, schema_version bump; notes/005-gate-expectation);
  suite at 72 tests.

Out-of-sequence cleanup, found during a cohesion check right after
(July 22, 2026): bill definitions (`bills` table — name/amount/due
day/category, distinct from `mark_bill_paid`'s transaction-producing
verb) were the one mutating table still taking raw SQL from a route,
and their create/edit/delete wrote no audit row at all.
- `create_bill`/`update_bill`/`delete_bill` extracted: registry rows
  added first (growth rule), then the three verbs; bill routes are thin
  callers. Deployed validation preserved exactly, including an
  asymmetry kept rather than "fixed" — `create_bill` distinguishes
  "amount must be positive" from "due day must be between 1 and 31,"
  `update_bill` uses one combined message for both. Delete stays soft
  (`active=0`); past `bill_payments` and their transactions are
  untouched, matching `delete_goal`'s bounded-transition posture. True
  zero-diff gate dbe7119→2879986 (no schema change); suite at 90 tests.

Classification foundation built (July 22, 2026), per INCOME-DESIGN's
build order step 1:
- `classify_inflow` extracted: the tagging endpoint (`PUT
  /api/transactions/<id>/classify`), submission criterion straight from
  the registry (`direction='in'` only), `income_type` validated against
  INCOME-DESIGN's seven-value vocabulary (`actions.INCOME_TYPES`). Route
  response merges `direction`/`income_type` on top of the existing
  `txn_to_json` shape rather than extending that helper — the listing
  JSON stays byte-pinned to v1.0. Zero-diff gate (no verb creates
  `direction='in'` rows yet, so nothing existing is touched); suite at
  100 tests.
- Rules engine extracted: `create_income_rule` (conflict check against
  existing enabled rules, at-least-one-match-criterion, integer-cents
  bounds, active-member `set_paid_by`), `set_rule_enabled` (no delete —
  disabled rules keep history and drop out of matching), `apply_rules`
  (priority-ordered first-match-wins over unclassified inflows, `dry_run`
  per AGENT-DESIGN's preview-first pattern, `hit_count` observability,
  batch audit row skipped entirely on a no-op match). `match_account` is
  parsed off `external_id`'s `simplefin:<account>:<txn>` convention — the
  only place account identity lives; no schema column exists for it.
  Zero-diff gate 2879986→da30f5f; suite at 123 tests.

Sync flip landed (July 22, 2026), INCOME-DESIGN build-order step 2:
`simplefin_sync.py`'s `amount >= 0: skip` branch is gone. Money in now
inserts through `record_transaction` (extended, not duplicated) with
`direction='in'`: no share fields regardless of what's passed, matched
against enabled `income_rules` immediately on insert
(`_first_matching_rule`, the same first-match-wins logic `apply_rules`
uses for backfill) — a match sets `income_type` and, if the rule
overrides the owner, `paid_by`, and bumps `hit_count`; no match lands
`'unclassified'`. Manual UI entry gets the same capability for free,
since it's the same verb. Outflow behavior is unchanged byte-for-byte.

Cross-error audit done before touching sync, not after: `spending_summary`
had no `direction` filter at all — every inflow would have inflated
monthly spend the moment it landed. Fixed (mandatory).
`compute_balance` and `settle_up`'s covered-rows query were already
safe via their splits `INNER JOIN` (inflows never get split rows) but
got an explicit `direction='out'` filter too, as defense-in-depth —
`tests/test_income_isolation.py` manufactures inflows *with* split rows
attached (something `record_transaction` itself never produces) to
prove the explicit filters catch it, not just benefit from splits
happening to be absent today. Zero-diff gate `da30f5f`→`4d311cf`
(seeded data has no inflows, so this checks the code path is inert for
existing data — the isolation suite is what actually exercises mixed
in/out data); suite at 137 tests.

Hardening pass (July 23, 2026) — a routine integrity sweep (now a
standing per-session ritual) came back green, then a deeper audit of the
income code found two latent issues, both fixed:
- Migration #005 was the only non-idempotent migration (raw `ALTER TABLE
  ADD COLUMN` errors on re-run). Converted `.sql` → a guarded `.py`
  (PRAGMA table_info gate per add), matching 002's pattern and hard
  rule 1. Safe to change a committed migration only because no deployed
  DB has applied it (pre-step-0).
- `settle_up` and `mark_bill_paid` left `direction` to the schema
  DEFAULT `'out'` rather than setting it, so the balance's/spend's
  correctness for settlement and bill rows was emergent from a default,
  not stated or tested. Made explicit in both INSERTs (behavior-neutral,
  gate zero-diff) and pinned with tests that flip the row to `'in'` and
  watch the number move. Suite at 142.
- Finding 3, since closed: a manual `POST /api/transactions` could create
  an inflow because `record_transaction` read `direction` from the client
  `data` blob. Promoted `direction` to a verb parameter (default `'out'`,
  like `source`) — the manual route passes only `source='manual'` so a
  client's `"direction"` key is never read; only sync passes
  `direction='in'`. Closes the undesigned path at the source; gate
  zero-diff (real callers unchanged). Manual income entry, if ever wanted,
  becomes a new explicit path rather than this one silently allowing it.

The routine integrity sweep is now mostly automated (July 23, 2026):
`tests/test_architecture.py` enforces invariant 1 (no raw writes to the
nine governed tables outside actions.py/migrations/fixtures, `members`
carved out as a documented `KNOWN_EXCEPTIONS` entry for the pre-verb
setup route) and registry↔code coherence (every actions.py verb appears
in CORE-DESIGN's table). With schema-version coherence already tested
and the derivation tripwire in place, a green suite now *is* four of the
old by-hand checks. Each tooth was verified to bite by temporarily
introducing the violation. The sweep reduces to: run the suite, run the
balance gate (still manual — the crown-jewel arc check), glance at git.
Suite at 145.

Income build step 3 underway (INCOME-DESIGN build-order step 3), one
brick at a time:
- Step 3a — `income_summary` derivation + `GET /api/income/summary`
  (July 23, 2026): the dashboard card's data source and the third named
  read-time derivation CORE-DESIGN specifies. `gross_inflows` (all 'in'),
  `true_income` (paycheck only), `net_cash_flow` (true − the shared
  `spending_summary` total), `savings_rate` (the one display ratio,
  None-guarded on zero income), `unclassified_count` (the tag-me nudge).
  Integer cents, dollars at the JSON edge. New endpoint, not a field on
  `/api/dashboard`, so the byte-pinned v1 surface stays frozen (parity
  green). `income_summary` added to the tripwire's EXEMPT set (the one
  derivation that *should* see inflows), verified load-bearing. Zero-diff
  gate; suite at 156.

- Step 3b — dashboard income card frontend (July 23, 2026): the SPA's
  dashboard shows an income card beside Spent, consuming
  `/api/income/summary` for the month the dashboard resolved to. Headline
  `true_income` (green), signed `net_cash_flow` (green/red), `savings_rate`
  as a percent or "—", a "total money in" row only when gross ≠ true, a
  brass tagging nudge, and an empty state when there are no inflows.
  Verified visually across every state in a throwaway harness rendering
  the real shipped function against `style.css` — which caught a
  subject-verb-agreement bug the Python tests couldn't. Frontend only;
  backend untouched; suite at 156. Nudge-scope question resolved: the
  card uses `income_summary`'s month-scoped count (the card is a month
  view); a *global* tagging-queue count belongs with the Activity feed's
  tag affordance, not here.

Rest of step 3 planned as a 7-increment build (Alta's scope call, Jul 24:
full scope incl. the analytics chart; rule prompt fires on the 2nd
same-type tag with an editable pre-filled match). Ordered:
1. `GET /api/activity` — done (Jul 24). New read-only endpoint: extended
   txn shape (direction/income_type on top of `txn_to_json`, so
   `/api/transactions` stays byte-frozen), `filter=all|spending|income`,
   and a *global* unclassified-inflow count for the nudge/badge. Zero
   derivation/schema change → gate zero-diff; parity green; suite at 164.
2. Activity feed frontend — done (Jul 24). Inflows render distinct (green
   +amount, "money in", green income-type chip / brass TAG chip for
   unclassified); a 3-way All/Spending/Income filter bar; `txnRow`
   branches on direction (missing → outflow, so the dashboard's shared
   use is safe). The dashboard "Recent" list also switched to
   `/api/activity` so inflows aren't mislabeled as spend there. Verified
   end-to-end against a running app with mixed data (all filters; balance
   and Spent still exclude income). Frontend only; suite at 164.
3. Tagging — done (Jul 24). Tap an inflow → `dlg-classify` type-picker
   ("What kind of income?", six types) → `PUT …/classify`; row re-renders
   with a green income-type chip. Tap handler branches on direction
   (`findTxn` resolves the row across activity / dashboard-recent):
   inflows classify, outflows still edit — inflows never open the spend
   dialog. Classified inflows re-open with their type pre-selected
   (mis-tag is fixable). A global "N inflow(s) still need tagging" badge
   tops the Activity feed (jumps to the Income filter); its grammar and
   the card nudge now share `nudgeText` in render.js (one tested string,
   not two). Verified live (tag → chip flips, badge decrements w/ correct
   singular grammar; re-tag; outflow→edit intact). Suite at 165.
4. "Make this a rule?" — done (Jul 26). On the 2nd inflow tagged with a
   given real income_type, the classify route returns a `rule_suggestion`
   (pre-filled `match_desc` from the description, the type just assigned);
   the SPA offers an editable `dlg-rule` → `POST /api/income/rules`. Fires
   exactly once per type (count==2), suppressed when an enabled rule
   already matches the row — the settled auto-rule-aggressiveness call
   (wait for a repeat match; don't nag). Backend is a read-only helper,
   `actions.suggest_rule_after_classify`, kept out of `classify_inflow` so
   that verb stays a pure one-row edit (its docstring already reserved this
   as a UI-layer concern); `ruleSuggestionText` joins `nudgeText` in
   render.js (one tested wording). No schema/derivation change → zero-diff
   gate 10237b8→547b936; suite 175 python + render.js. Live browser check
   across 1st/2nd/3rd tag, create-rule, and suppression.
5. Refund netting — done (Jul 26). A `direction='in'` `income_type='refund'`
   row subtracts from its category's spend in the month it lands
   (`spending_summary` signed UNION, **no clamp** — a refund can push a
   category/month total negative, the deliberate honest dip). Moved
   `spending_summary` into the tripwire's EXEMPT set (it now reads inflows
   on purpose), bounded to refunds only; the automated coverage that gave
   up is replaced in `test_income_isolation` — refund nets its own
   category/month (incl. the negative dip + cross-month scoping) and EVERY
   non-refund inflow type is proven to leave spend untouched. Netting flows
   into `income_summary` via the one shared spend total (positive test;
   one prior assertion updated to the netted number). Zero-diff gate on the
   refund-free frozen fixture (proves inertness for existing data) **and**
   an enumerated-diff demonstration (`notes/refund-netting-gate-demo.seed.json`)
   showing exactly one diff — that month's total reduced by the refund
   amount, into the negative, nothing else. Live end-to-end: tagging a
   $2,964.43 inflow Refund dropped July Spent $2,610.92 → −$353.51, balance
   untouched. Suite 175→181. Depends on refunds being categorized via the
   existing edit flow (no new mechanism).
6. Income trend derivation — done (Jul 26). The deferred trailing-window
   form. `_monthly_series(db, metric_fn, months_back, anchor)` is the
   reusable trend engine increments 7–16 ride — maps ANY per-month
   `metric_fn` over a window ending at `anchor` (default: latest data
   month, clock-free), empty months zero-filled for a continuous chart
   axis; private on purpose (takes a callable, so not a tripwire aggregate).
   `income_trend(db, …)` = `_monthly_series` over `income_summary`, so each
   month means exactly what the card does and refund netting flows through;
   EXEMPT in the tripwire. `GET /api/income/trend` (anchor default
   `current_period()`, `months_back` clamped 1..24, dollars at the edge;
   v1 surface frozen). Engine tested with a trivial metric_fn to prove it's
   content-blind (the reuse property). Zero-diff gate; suite 181→198.
   (Also: `test_architecture` scan now skips `.claude/`/`venv/` — a harness
   worktree is a full repo copy whose nested `tests/` dodged the dir
   exclusion; committed separately.)
7. Analytics tab + income-vs-spend chart — done (Jul 27). New nav tab
   consuming `GET /api/income/trend` (trailing 6-month window ending at the
   viewed month; month-prev/next shift the window). Hand-rolled SVG, no
   chart lib (CSP + no build step): a stacked bar per month — neutral
   `spent` base + green `saved` cap (the shaded gap) + red `over` cap when
   spend exceeds income — so surplus, deficit, and refund-month (negative
   net spend → all-green) all render from one geometry. Pure helpers in
   `render.js` (`trendBars` geometry, `trendSummary` window aggregate,
   `shortMonth`, `incomeTrendChartHTML`), unit-tested in the
   `node tests/test_render.js` seam (26 checks; every sign case + empty
   state), no `fmt` change (kept clear of the running format task).
   Frontend only — no gate; suite 198 python + render seam. Live browser
   check across the real chart, refund netting (a tagged refund shows July
   all-green), zero-fill (empty months keep their axis label), window
   navigation, and the per-window savings-rate headline.

Deeper-analytics extensions (planned Jul 26, 2026, post-step-3; Alta's
selected set from a recommendation menu). These ride the two primitives
that steps 6–7 build — the shared `monthly_series(db, metric_fn,
months_back)` month-bucketing engine (build it *inside* inc 6, don't
one-off it) and the analytics tab's SVG seam — so each is a small
increment: "pass a different `metric_fn`," gated zero-diff, tripwire
covering the income-isolation filter automatically. Architectural
throughline: build the trend engine once, then these grow cheaply. Order
is by leverage (cheapest-onto-the-new-tab first):

Tier A — pure read-time derivations, no schema, zero-diff gate:
8.  Category trend — done (Jul 27). `derivations.category_trend(db,
    category, months_back, anchor)` rides `_monthly_series` over
    `spending_summary` (the "pass a different `metric_fn`" payoff), + a
    trailing 3-mo rolling average (`round_ratio`, integer cents, ties-even,
    warms up over 2 months) + exact MoM delta (None first). Refund netting
    flows through per-category; EXEMPT in the tripwire (reads refunds via
    `spending_summary`). `GET /api/analytics/category-trend` (new
    `/api/analytics` namespace; category required, anchor/months_back like
    the income trend, dollars at the edge). **Backend only** — the
    category-trend *visuals* are deferred to a batched analytics-tab
    frontend increment (kept clear of `render.js` while the negative-format
    task edits it). Zero-diff gate; suite 198→210.
9.  Savings-rate trend — done (Jul 27). `derivations.savings_rate_trend`
    reuses `income_trend` (no aggregate recomputed — per-month rate is the
    card's exactly) and layers a trailing 3-month **rolling** savings rate:
    cumulative Σ net_cash_flow ÷ Σ true_income (weights by income, not an
    average of ratios), which smooths the single-month noise. Non-redundant
    on purpose — the raw per-month rate already lives in `income_trend`, so
    the rolling rate is the reason this exists. EXEMPT like `income_trend`;
    `GET /api/analytics/savings-rate-trend` passes ratios through (not
    money), null on zero income. Backend only. Zero-diff gate; suite
    214→223.
10. Category mix + top merchants — done (Jul 27).
    `GET /api/analytics/spending-composition` returns a month's total, by_
    category with a `share` (= amount/total computed at the edge over
    `spending_summary`, so shares reflect refund netting — NOT a new
    aggregate), and `top_merchants`. `derivations.top_merchants(db, month,
    limit)` IS new — outflows grouped by description ('who did we pay the
    most?'), outflows only, settlements excluded, deliberately not
    refund-netted (different axis). Reads outflows only, so NOT exempt — the
    tripwire proves it ignores inflows. Money `{cents, display}`. Zero-diff
    gate; suite 233→242.
11. Per-member view — done (Jul 27). `derivations.member_breakdown(db,
    month)`: per active member, paid (fronted shared) vs owed (basis-point
    share) vs net; nets sum to zero, `round_ratio` per row like
    `compute_balance`. Shared outflows only → NOT exempt; a
    `test_income_isolation` case proves the `direction='out'` filter guards
    paid/owed from a mis-split inflow (same bar as `compute_balance`).
    `GET /api/analytics/member-breakdown`; money `{cents, display}`.
    Zero-diff gate; suite 242→251.
12. Bill-vs-actual variance — done (Jul 27). `derivations.bill_variance(db,
    period)`: per active bill, defined `bills.amount_cents` vs actual (the
    `bill_payments`→`transactions` amount) vs variance (actual − defined;
    +over); unpaid → None. Outflows only → NOT exempt.
    `GET /api/analytics/bill-variance`; money `{cents, display}`, null for
    unpaid. Zero-diff gate; suite 251→259. **Completes Tier A (#8–12).**

Tier B — needs a heuristic, still no schema change:
13. Recurring-charge / subscription detection — **DONE + DEPLOYED (Aug 5,
    2026), backend + MCP.** `recurring_charges(db)` clusters outflows by
    **normalized merchant + IDENTICAL amount** and flags those recurring on a
    **regular cadence** (≥3 charges, gaps within ±40% of the median); reports
    the detected interval, a cadence label (**any rhythm** — weekly..yearly, or
    "every ~N days", Alta's call), and the next expected date. A *suggestion*,
    not an authority — conservative bar + a merchant normalizer (`_normalize_
    merchant`) that biases to **under-merge** so it never invents a phantom
    subscription (verified on real bank descriptions: NETFLIX.COM/Spotify/Citi/
    NJM normalize clean, no false merges). Clock-free like `restock_forecast`;
    outflows-only + settlements excluded → tripwire-covered, no exemption. `GET
    /api/analytics/recurring` (money {cents, display}) + shared read tool
    `ledger_recurring_charges` (both doors — analyst/MCP and Ask; read-tool count
    14→15, MCP tools 18→19). **Backend-first** (Alta's call) — the "Subscriptions"
    card joins the analytics frontend batch later. Zero-diff balance gate PASS
    (no money path) + live deploy GATE PASS (no migration, v9;
    `finance.db.bak-2026-08-05-012130`). Suite 369→**381**. Honest caveat: sparse
    on real data until a few months of history (a monthly charge needs 3 months).
14. Cash-flow forecast — **DONE + DEPLOYED (Aug 5, 2026), backend + MCP.**
    `cash_flow_forecast(db, period)` = `income_summary`'s net-so-far (income −
    spend, month-to-date) minus the bills still UNPAID this period (from
    `bill_variance`) → projected month-end **NET CASH FLOW**. **Grounding
    correction (important):** the roadmap's premise here was wrong — `income_
    rules` do NOT encode cadence, goals have NO scheduled contributions, and the
    app tracks NO cash/account balance. So it's a deliberate **conservative
    FLOOR**: bills-only (no inferred paycheck → real month-end is usually
    better), **net flow not a balance**, goals excluded (Alta's call). EXEMPT in
    the tripwire like `income_summary` (counts income by construction; the bills
    half is guarded by `bill_variance`). `GET /api/analytics/cash-flow-forecast`
    + shared read tool `ledger_cash_flow_forecast` (both doors; analyst granted).
    Zero-diff gate PASS; suite 381→387. (Not `_monthly_series`-based — it's a
    single-period floor, not a trailing window.)
15. Anomaly flags — **DONE + DEPLOYED (Aug 5, 2026), backend + MCP.**
    `anomaly_flags(db, month, threshold_pct=50)`: flags a category whose month
    spend is ≥ threshold% above its trailing 3-month **exclusive** average (vs
    recent norm, not a dampened self-average). Two noise guards: positive
    baseline + a min $20 jump (so a tiny category's big-% wobble doesn't spam).
    Reads `spending_summary` → refund-netted → EXEMPT in the tripwire like
    `category_trend` (a refund can legitimately clear a flag; proven by a test).
    `GET /api/analytics/anomalies` (month + tunable `threshold`) + shared read
    tool `ledger_anomaly_flags` (both doors; analyst granted). Default 50%
    (Alta's call). Zero-diff gate PASS; suite 396→407. **Completes analytics
    Tier B (#13–16 all shipped).**
16. Goal pace / projection — **DONE + DEPLOYED (Aug 5, 2026), backend + MCP.**
    `goal_pace(db, as_of)`: per goal, net saved ÷ days since the first
    contribution (**lifetime-average** rate, Alta's call) → a monthly rate + a
    projected finish date, compared to `target_date` → status
    complete/on_track/behind/projected/no_pace. Signed `amount_cents` so
    withdrawals net out; float-free (`round_ratio`). Reads goals +
    goal_contributions ONLY (never transactions) → trivially tripwire-safe, no
    exemption. `GET /api/analytics/goal-pace` (`as_of` defaults to today) +
    shared read tool `ledger_goal_pace` (both doors; analyst granted). Zero-diff
    gate PASS; suite 387→396. First of the three forecasts with real data to
    chew on (two live goals), so immediately useful.

Deferred (Tier C, its own designed feature — NOT smuggled inline):
category budgets / envelopes. Explicitly out of scope in INCOME-DESIGN;
needs a `budgets` migration + `set_budget` verb + a `budget_status`
derivation. Take it on as its own design increment when wanted, not as a
quick analytics add.

Income build step 3 is now complete (increments 1–7 all done): the whole
income/classification feature ships — sync flip, dashboard card, activity
feed, tagging, auto-rules, refund netting, income trend, and the analytics
chart.

**CORE-DESIGN step 7 — the assistant — started (Jul 27).** Design
discussion held (see AGENT-DESIGN): much of its "build order" is already
done (audit_log, one-write-path verbs, INCOME-DESIGN 1–3, and the read
derivations that make "the agent does no math" true).

**DOOR DECISION MADE (Jul 27) — two doors on one shared read layer:**
- **Charlee → in-app "Ask" tab.** A Flask route runs an Anthropic tool-use
  loop over the read functions IN-PROCESS under the existing session login —
  no MCP, no bearer token, no Funnel, nothing new exposed. Reopens
  AGENT-DESIGN's "no embedded chatbot" line *deliberately*: Charlee is
  non-technical, phone-first, and barely uses claude.ai, so an in-app chat
  beats a claude.ai connector. Cost accepted: an Anthropic API key on the Pi
  + modest per-query billing. Satisfies "one write path" *better* than MCP
  (it reuses the same verbs the UI does). Needs a chat UI in the SPA.
- **Alta → tailnet-only MCP server.** FastMCP sibling process wrapping the
  read endpoints over HTTP with a bearer token; connect from Claude
  Code/Desktop over Tailscale. **No Funnel / no public exposure** — the one
  option with public exposure is off the table.
Recommended build order (MCP-first, to get a working assistant fast that
de-risks the shared tools before Charlee's UI, and needs no Anthropic key):
`api_tokens` + bearer auth ✅ → **MCP read tier ✅ (deployed to Pi, Alta
soaks it over Tailscale)** → **in-app Ask endpoint + chat UI (Charlee) ←
SCOPED, building** → two-phase write tier. Token
identity = **per-person** (decided). Still pending: income-visibility
policy (enforce at the API), and the write-tiering ratification (classify
direct, rules two-phase — due at the write tier). Prereqs Alta must supply:
an Anthropic API key (for in-app) and their MCP client over Tailscale.
- Auth foundation done (Jul 27): migration #006 `api_tokens` (v5→v6) +
  bearer auth. Per-person revocable tokens, SHA-256-hash-only storage,
  plaintext returned once; `create_api_token`/`revoke_api_token` verbs
  (registered; `api_tokens` in GOVERNED_TABLES); `find_active_api_token`
  auth helper bumps `last_used_at`. `login_required` now accepts session OR
  bearer, **scope enforced by HTTP method** (GET=read, mutating=write);
  `ui_actor` → `mcp:<label>` for tokens. Token mgmt routes
  (`POST/GET /api/tokens`, `.../revoke`) are `session_required` (a token
  can't mint tokens); mint issues `'read'` only until the write tier.
  Enumerated gate (notes/006): api_tokens + schema_version bump, nothing
  else. Suite 259→277. Live-verified: bearer read 200, bearer write 403,
  bearer-mint 401.
- **MCP read tier built (Jul 27)** — `ledger_mcp.py`, the FastMCP sibling
  process (AGENT-DESIGN build-order step 2). Holds no state, does no math: a
  thin `httpx` client of the Flask read API under a **`read` bearer token**
  (`api_get` maps 401→"issue a new token", 403→lacks scope, other 4xx→the
  API's own message). 13 read-only tools wrapping every read endpoint —
  `ledger_household_snapshot` (start-here), `_balance`,
  `_spending_composition`, `_category_trend`, `_income_summary`,
  `_income_trend`, `_savings_rate_trend`, `_member_breakdown`,
  `_bill_variance`, `_list_income_rules`, `_unclassified_inflows` (search
  wrapper), `_search_transactions` (evidence), `_list_goals_and_bills`.
  Docstrings ARE the product (units-twice, true_income≠gross_inflows, "search
  ≠ totals"). Serves over streamable HTTP; `deploy/ledger-mcp.service`
  (systemd, Requires=pifinance), `.env` vars (`LEDGER_MCP_TOKEN`/`_API_BASE`/
  `_HOST`/`_PORT`), and `deploy/mcp-read-tier.md` (mint→deploy→`claude mcp
  add` over Tailscale). Deps: `mcp>=1.2`, `httpx>=0.27`. **No schema/
  derivation change → no balance gate** (pure HTTP client of already-gated
  endpoints, like the frontend increments); safety net is
  `tests/test_ledger_mcp.py` — each tool's JSON proven byte-equal to the
  Flask endpoint it wraps (can only reshape, never recompute), driven through
  FastMCP dispatch over an httpx WSGITransport at the real app. Suite 277→289.
  End-to-end smoke-verified: real streamable-HTTP client lists 13 tools and
  reads live snapshot/search through the running app.
  **Charlee's Ask tab — scoped (Jul 29, 2026)**, decisions settled with
  Alta (full plan in AGENT-DESIGN "Ask tab — v1 build plan"): read-only
  Q&A, model Haiku 4.5, send-and-wait UX, one shared read-tool spec that
  both `ledger_mcp` and the in-app loop consume (no docstring drift),
  client-side history, full income visibility (current default). Build in a
  tool-loop-round cap + Anthropic prompt caching. Increments: (1) shared
  read-tool registry + bounded loop harness, tests via a MOCKED Anthropic
  client + endpoint-parity (no key/live calls in tests); (2) `POST /api/ask`
  (session_required, model+key from env, vocabulary system prompt); (3) the
  "Ask" SPA tab (chat UI, render.js helpers, node-seam tests). Read surface
  → no schema/migration/gate. Prereqs Alta supplies: `ANTHROPIC_API_KEY` in
  the Pi `.env` (only for live test + deploy — inc 1 & 3 need no key) and the
  `anthropic` SDK in requirements.
- **Ask tab increment 1 — done (Jul 29, 2026).** `agent_read_tools.py`: the
  ONE read-tool surface both doors consume — all 13 tools' name/description/
  input_schema in one place (`DESCRIPTIONS` is the single source), plus
  `call_read_tool(getter, name, args)` routing each tool to its real read
  endpoint via an injected getter (reshape only, never recompute) and
  `anthropic_tools()` (Messages-API format, prompt-cache breakpoint).
  `ask_loop.py`: `run_ask`, the bounded tool-use loop (client + getter
  injected, round cap, tool errors caught + recoverable, read-only).
  `ledger_mcp` refactored to import `DESCRIPTIONS` (docstrings dropped; typed
  params still drive its schemas) so the two doors can't drift — a test
  asserts its live tool descriptions equal `DESCRIPTIONS`. Loop tested against
  a MOCKED Anthropic client (no key/live calls); registry tested over a
  seeded app. `anthropic>=0.40` added (runtime-only). Suite 289→300; read
  surface, no gate.
- **Ask tab increment 2 — done (Jul 29, 2026).** `POST /api/ask` in `app.py`:
  `session_required` (NOT bearer — a read token must never trigger paid API
  calls), reads message + client-held history, runs the loop, returns
  `{answer, tools_used, rounds, stopped}`; 503 when no key, 400 on empty. The
  plumbing lives in `ask_loop.py`: `answer()` (client injectable — tests pass a
  mock, prod builds it from env), `make_app_getter(app, user_id)` (in-process
  getter running the app's read endpoints under the caller's session via a test
  client — no HTTP/token), `system_prompt(period)` (the vocabulary rules the
  model reads), and a LAZY `_make_client` (app imports fine with no SDK).
  5 route tests via a mocked client (loop runs+answers, empty→400, no-key→503,
  no-session→401, bearer→401); suite 300→305. `anthropic` installed. Live
  smoke-verified end-to-end against the REAL Anthropic API (`ask_smoke.py`,
  untracked, synthetic data): "is rent paid?" → correct warm answer quoting
  the display string, real tool call — proving the SDK response shape matches
  the loop.
- **Ask tab increment 3 — done (Jul 29, 2026).** The SPA "Ask" tab: a new
  nav tab, a phone-first send-and-wait chat. `askThreadHTML(messages, pending)`
  in `render.js` (pure: brass user bubbles, dark bot bubbles, escaped content,
  animated thinking dots, an empty state with example-question chips); `state.
  ask` holds client-side history; `renderAsk`/`askSend` in `app.js` POST to
  `/api/ask` with `{message, history}` and re-render (history = the turns
  before the question). Wired in `wireMain` (submit, example chips, scroll-to-
  latest, refocus). 4 node-seam render checks (35→39); full suite 305. Visual
  pass against `style.css` in a harness across empty/conversation/pending —
  which caught a real cascade bug (`form > .btn.primary { width:100% }`
  squashed the input; fixed with a higher-specificity `.ask-bar .btn.primary`).
  Frontend only, no gate. **Ask tab v1 is feature-complete (inc 1–3).**
  `ask_smoke.py` (untracked) is the local live-check.
- **Ask tab DEPLOYED to the Pi (Jul 31, 2026).** Advanced `main` to rework's
  tree via `--no-ff` merge `1c5a27e` (fast-forward push); `deploy/deploy.sh
  origin/main` on the Pi → zero-diff `GATE PASS` (no migration; `pip install`
  pulled the `anthropic` SDK); `ledger-mcp` restarted for the shared-desc
  refactor. Verified over the tailnet: `POST /api/ask` now 401 (was 404, live +
  session-gated), served `render.js`/`app.js` carry the Ask tab, and the MCP
  server is back up with 13 tools on the refactored descriptions. Rollback
  backup `finance.db.bak-2026-07-31-201628`. **CONFIRMED LIVE (Jul 31):** the
  in-app Ask tab answered a real question in the app — `ANTHROPIC_API_KEY` is
  set on the Pi and the whole path works end to end. **BOTH USERS LIVE (Jul 31):**
  Charlee's Tailscale device-share is set up (her own account, Alta shared just
  the Pi node) and she reached the app + Ask tab on her phone. Key note: the
  `ANTHROPIC_API_KEY` on the Pi expires in ~30 days (set Jul 31) — Alta will
  mint a fresh one then (same billing/credits carry over).

**CORE-DESIGN step 7 read+chat surface is DONE and live:** `api_tokens`/auth →
MCP read tier (Alta, Tailscale) → in-app Ask tab (Charlee) — all deployed and
proven on the Pi, both users onboarded. **The two-phase write tier is now
SCOPED (Aug 1, 2026)** — the remaining step-7 work, planned in AGENT-DESIGN
"The write tier — v1 build plan". Key finding: the four write verbs
(`classify_inflow`, `create_income_rule`, `set_rule_enabled`, `apply_rules`)
already exist and already run over bearer; this tier is the two-phase
choreography + write-scope token + MCP tools around them, not new verbs.
Decisions settled with Alta: **write tiering ratified as designed** (classify +
set_rule_enabled direct/logged; create_rule + apply_rules two-phase),
**MCP-only this tier** (Ask-tab write deferred), **`also_apply_to_existing` =
new-rule-only** (confirm reclassifies just the new rule's matches, so the
preview count == what changes). Four increments: **(A) done (Aug 1, 2026)** —
migration #007 `pending_actions` (schema_version 6→7), the table into
`GOVERNED_TABLES`, `propose_action`/`confirm_action` rows added to CORE-DESIGN's
registry first (verbs land in B), `REQUIRED_SCHEMA_VERSION` 6→7; enumerated-diff
gate PASS (notes/007: pending_actions=0 + schema_version bump, nothing else);
suite 305 python + 39 render, green. Not yet deployed (deploy is inc D, with
`#007 --live`). **(B) done (Aug 1, 2026)** — `propose_action`/`confirm_action`
in `actions.py` (propose validates + dry-runs + parks a frozen payload;
confirm claims the pending row `pending→confirmed` FIRST then dispatches, so a
re-confirm never double-executes; create_rule confirm applies **new-rule-only**
via `_apply_single_rule` so the effect equals the previewed count) + thin
routes `POST /api/actions/propose` and `POST /api/actions/confirm`
(`login_required`, write scope for bearer). `_validate_income_rule` extracted
so propose+create share one validator; `_write_matches`/`_matching_pass(rules=)`
factored out of `apply_rules`. No schema/derivation change → **zero-diff gate
PASS** (v7 source, ca3b9a7→cec35b1); suite 319 python + 39 render. **(C) done
(Aug 1, 2026)** — `read,write` token minting: `POST /api/tokens`'s hardcoded
`"scopes":"read"` lifted to a caller-chosen `data.get("scopes","read")` (the
`create_api_token` verb already validated the value; default stays `read`).
No token UI exists — tokens are minted via `curl POST /api/tokens` (per
`deploy/mcp-read-tier.md`), so this is backend-only; that doc's stale
"read-only until the write tier" note corrected. Tests: mint `read,write` →
can POST `/api/actions/propose` (201); default `read` → 403; unknown scope →
400. No schema/derivation/data change → no gate; suite 322 python + 39 render.
**(D) done (Aug 1, 2026)** — five MCP write tools in `ledger_mcp.py` over an
`api_write(method, path, body)` helper (401→reissue / 403→needs `read,write` /
4xx→verb's message): DIRECT `ledger_classify_inflow` + `ledger_set_rule_enabled`,
and TWO-PHASE `ledger_propose_income_rule` / `ledger_apply_rules` →
`ledger_confirm_action`. Server instructions/docstring updated (writes exist,
user-confirmed, propose→preview→yes→confirm; settle/edit/delete/money-movement
still absent). Write-tool descriptions live in `ledger_mcp` (MCP-only — Ask
loop stays read-only), so the shared-registry drift test is scoped to read
tools and the read-registration test relaxed to a subset. `tests/test_ledger_mcp_write.py`
(7 tests, WSGITransport seam, read,write token, each write's effect checked in
the db + single-use through dispatch + a `read` token proven 403 on a write
tool); pure HTTP client of gated endpoints → no balance gate; suite 329 python
+ 39 render. Tool surface: 18 total (13 read + 5 write). **The two-phase write
tier is CODE-COMPLETE (inc A–D); CORE-DESIGN step 7 is fully built.**
- **DEPLOYED TO THE PI + verified live (Aug 1, 2026).** Advanced `main` to
  rework's tree via `--no-ff` merge `74e637f` (first parent = prior main
  `1c5a27e`, fast-forward push); `deploy/deploy.sh origin/main` on the Pi →
  **GATE PASS** (no money moved; enumerated structural diff only —
  `pending_actions` None→0 + `schema_version` 6→7), migration `#007` applied
  `--live`, `pifinance` restarted clean. Rollback backup
  `finance.db.bak-2026-08-01-184437`. Minted a `read,write` token (per-person,
  via curl login→`POST /api/tokens` with `scopes:"read,write"`), set it as the
  Pi's `LEDGER_MCP_TOKEN`, restarted `ledger-mcp`. Verified over the tailnet:
  Flask write endpoints now 401 (were 404); the MCP server exposes all **18
  tools** (5 write); and a live phase-1 `ledger_apply_rules` propose succeeded
  under the deployed token (**not** 403 → the token is genuinely `read,write`),
  parking an auto-expiring no-op pending action (rows_affected 0) — the full
  read→write→two-phase path is proven end to end on real data.
  **CORE-DESIGN step 7 (the assistant) is now COMPLETE and live: read tier,
  in-app Ask tab, and the two-phase agent write tier all deployed.** (Note: a
  connected MCP client must reconnect to re-list the 5 new write tools; the
  server serves them regardless.) (Note: the propose endpoint is `/api/actions/propose`, generic
over `action_type`, not the rules-specific path the scope note first sketched —
one propose path serves both create_rule and apply_rules.)
Flagged build frictions: `confirm_action` can't wrap the dispatched verb (it
opens its own `BEGIN IMMEDIATE`) → mark-confirmed-first then dispatch;
compound confirm is create + scoped-classify, two atomic sub-calls. Prereq:
Alta mints a `read,write` token (inc C) and repoints the MCP client.
Lighter alternatives if a read feature is preferred instead: analytics Tier B
(#13–16: recurring-charge detection, cash-flow forecast, anomaly flags, goal
pace) or the still-open income-visibility policy. Untracked dev tools left in
the tree on purpose: `ask_smoke.py` (live-checks `POST /api/ask`) and
`soak_local.sh` (local MCP soak).

- **Mobile bottom-nav fix — DEPLOYED (Aug 1, 2026).** The SPA tab bar's six
  tabs (Home/Activity/Bills/Goals/Analytics/Ask) overflowed on a phone: the
  mobile `.tabbar` was `display:flex; justify-content:space-around` with
  non-shrinking padded buttons, so under `nowrap` the last tab (Ask) was
  pushed off the right edge and couldn't be tapped. Fixed in `static/style.css`
  — `.tabbar button` → `flex:1 1 0; min-width:0` (equal-width, shrink-to-fit,
  so the row always divides the bar evenly and no tab can overflow), then the
  labels sized to 10px/no-tracking (iOS's own tab-label size) so the longest,
  "Analytics", shows in full; the ellipsis stays only as a guard for
  extreme/ancient (≤320px) screens. Desktop `topnav` untouched. Frontend-only
  → no gate; render seam still 39 checks. Shipped in two deploys (the fix,
  then the label sizing): `main` `74e637f`→`d751c35`→`3984f35` (each a
  `--no-ff` merge, first parent = prior main, tree identical to rework;
  `deploy/deploy.sh origin/main` each → **GATE PASS zero-diff**, no
  migration). Verified live on Alta's phone after a hard-refresh: Ask
  reachable, Analytics full. Note: the in-app Browser tool was wedged this
  whole session (repeated 300s navigate timeouts), so the visual checks fell
  back to code analysis + a throwaway CSS harness + on-device confirmation
  rather than a screenshot.

- **Ask-tab write (tagging) for Charlee — SCOPED (Aug 2, 2026).** The chosen
  next increment now that step 7 is complete: extend Charlee's in-app Ask loop
  from read-only to letting her TAG inflows by chatting (her door; the MCP
  write tier is Alta's). Plan in AGENT-DESIGN "Charlee's Ask tab — write
  (tagging) build plan". Decisions settled with Alta: **tagging only**
  (`classify_inflow`; rules two-phase deferred), **conversational confirm** (no
  card — reversible + logged), **model stays Haiku 4.5**. Key facts: the loop
  (`ask_loop.py`) and the write verbs/routes already exist, and the Ask
  session already carries write scope — so the write goes through the same
  `PUT …/classify` route the SPA uses (invariant 2), attributed to
  `ui:<charlee>`; dangerous verbs stay omitted; the request/response boundary
  is a natural human-confirm gate. Three increments: (1) `make_app_caller`
  in-process POST/PUT + a one-entry write-tool surface (kept out of the
  read-only shared registry) + loop routing, mocked-client tests assert the
  db row flips; (2) `POST /api/ask` write-enabled + updated system prompt; (3)
  Ask-tab "tagged ✓" UI feedback. No schema/migration/gate (existing verb).
  Prereq: `ANTHROPIC_API_KEY` already on the Pi (rotated Aug 18, 2026;
  expires 2026-09-17).
  - **Inc 1 done (Aug 2, 2026).** `agent_write_tools.py` — one-tool surface
    (`ledger_classify_inflow`), kept out of the read-only shared registry,
    executing via an injected caller against the same `PUT …/classify` route
    the SPA uses. `ask_loop.py`: `make_app_caller` (in-process POST/PUT under
    the caller's session, 4xx→recoverable tool error) + `run_ask` gains a
    `caller` param — when given, the write tools are appended (one prompt-cache
    breakpoint on the combined block) and their `tool_use` routes to the caller;
    `caller=None` stays byte-unchanged read-only. **The live route is still
    read-only — enabling it is inc 2.** `tests/test_ask_write.py` (4, mocked
    client, no key): the tool actually flips `income_type` through the route +
    logs as `ui:avery`; write tools appear only with a caller (14 vs 13); a bad
    id and an outflow are both caught (the verb's inflow-only criterion holds).
    Suite 329→333 python + 39 render; no gate.
  - **Inc 2 done (Aug 2, 2026).** `answer()` now passes `make_app_caller` into
    `run_ask`, so `POST /api/ask` is write-enabled; the system prompt's "you can
    look but not change anything" became the tag-after-they-tell-you rule (only
    `classify_inflow`, never guess, confirm after; still no money-movement /
    settle / rules / edit / delete). Module + route docstrings updated.
    `test_ask_route`: a classify `tool_use` through the route really flips
    `income_type` + logs as `ui:avery`, write tool offered (14), prompt grants
    tagging. Suite 333→334 python + 39 render; no gate. **The feature is
    functionally complete once deployed** — the chat's text reply ("Tagged it
    as your paycheck ✓") IS the confirmation.
  - **Inc 3 done (Aug 2, 2026).** UI honesty + a write signal: `askThreadHTML`
    shows a subtle "✓ tagged" chip on an assistant reply that actually tagged
    an inflow (message carries `tagged`, set in `askSend` from `tools_used`;
    stripped from the history sent back to the model). Fixed the stale copy —
    the empty-state sub and the ask-note both claimed the assistant "never
    changes anything" / is "read-only"; now they say it can tag a deposit (other
    changes still in the app). `.ask-tagged` chip in style.css. Frontend only;
    render seam 39→41; no gate. **Ask-tab write (tagging) is feature-complete
    (inc 1–3).** Visual check of the chip fell to the render seam + code (in-app
    Browser tool still wedged). Deferred later: rules two-phase in chat,
    streaming, conversation persistence.
  - **DEPLOYED TO THE PI (Aug 2, 2026).** Advanced `main` to rework's tree via
    `--no-ff` merge `6d0414f` (first parent = prior main `3984f35`, fast-forward
    push); `deploy/deploy.sh origin/main` → **GATE PASS, zero diff, no
    structural changes** (frontend + route only, no migration; `pip install` a
    no-op — `anthropic` already present), `pifinance` restarted clean (no
    `ledger-mcp` restart — this doesn't touch the MCP server). Rollback backup
    `finance.db.bak-2026-08-02-224128`. Verified over the tailnet: served
    `/render.js` carries the `ask-tagged` chip + "tag a deposit" copy (stale
    "never changes" gone), `/app.js` reads `tools_used`→`tagged` (stale
    "Read-only" gone), `/style.css` has `.ask-tagged`; app healthy. **Charlee
    can now tag inflows by chatting in the Ask tab** — write path is
    session-based and live wherever `ANTHROPIC_API_KEY` is set (rotated
    Aug 18, 2026; expires 2026-09-17). **CONFIRMED LIVE (Aug 2, 2026): Charlee tagged a real deposit
    through the Ask tab on her phone** — the full chat→tag path works end to end
    for the priority user. Ask-tab tagging is DONE and in use.

**UI REDESIGN — "Garden" (started Aug 2, 2026).** Charlee wants a full visual
redesign: modern, app-like, organic. Direction chosen = **the Garden** — warm,
growth-themed, rounded, shipping with **both light and dark** (daylight garden /
night garden are one design's two themes, not two designs). Alternate "Refined"
direction set aside. Concept artifacts (plain-HTML mockups, shareable with
Charlee): two-directions compare w/ live light-dark toggle
`claude.ai/code/artifact/7558c5b2-5be2-480a-9b7b-85e6a0d39cb2`; single dashboard
`…/8e42a827-315c-4b30-9815-92697cf12af9`.
- **Build path decided (Alta): restyle the EXISTING vanilla app in-place first;
  framework migration DEFERRED to a later phase** (do it once the look is
  validated + when richer interactions actually demand it — not both at once,
  which would be the big-bang rewrite the project refuses). So CORE-DESIGN's
  "no framework migration" line STANDS for now; amend it only at the framework
  phase. Backend/verbs/gate/balance: untouched — this is frontend-only, ships
  through the zero-gate frontend deploy, fully reversible.
- Phased plan: **(1) design-token foundation + light/dark** — DONE (Aug 2):
  the whole app is token-driven (~15 CSS vars), so redefining `:root` +
  `@media (prefers-color-scheme)` + `data-theme` overrides shifts every screen
  to the Garden palette + rounded type + softer radii at once; `--mono` swapped
  to system rounded (dropped the IBM Plex Mono Google-Fonts link — one fewer
  external dep), `--radius` 12→20, FAB shadow softened, `theme-color` metas per
  scheme. Suite 334 + 41 render green; no gate (CSS/HTML only). NOT deployed yet
  — holding the deploy until the signature components land so Charlee's first
  sight is the coherent Garden, not a half-reskin. **(2) signature components —
  DONE for the dashboard (Aug 2):** income savings ring (`incomeCardHTML` →
  conic ring, seam-tested, commit a7b66b5); balance hero (`beamHTML` → green
  `.balance-hero` card, which also dropped its state-coupling); goal growth
  vessels; floating rounded Garden nav pill + rounded-square FAB (f5c6ee3).
  render seam 41 + suite 334 green; frontend-only, no gate. The Garden
  dashboard is now coherent. **IA note deferred:** the mock's 5-tabs-+-center-+
  nav is an information-architecture change (real app has 6 tabs) — kept 6 tabs
  + separate FAB for now; consolidating is a UX call for Alta/Charlee later.
  **(3)** sweep the other tabs (Activity/Goals/Bills/Analytics/Ask) for
  per-screen polish; **(4)** motion + organic touches (ambient blobs,
  transitions, growth animations). Since the in-app Browser tool is wedged,
  visual sign-off is on the real device after deploy (a synthetic preview is
  both heavy and less faithful than the real app given the token-driven CSS).
  **Decision (Aug 3): Alta wants the app modeled EXACTLY on the Garden mock**
  (artifact `7558c5b2…`). Built + deployed the exact match in pieces, each a
  clean frontend deploy (GATE PASS zero-diff): **inc 2b** greeting header +
  member avatars + ambient drifting blobs + a manual ☀︎/☾ theme toggle
  (data-theme + localStorage, overrides prefers-color-scheme); **inc 2c**
  theme CROSSFADE (View Transitions), the mock's 5-slot mobile nav
  (Home·Activity·[+]·Goals·Ask, elevated honey center + = add txn; Bills +
  Analytics moved to two Home "shortcut" pills via data-goto; desktop keeps the
  6-tab topnav; FAB desktop-only), green active tab, "Coming up"/"Growing
  toward" copy, goal 🌱 + caption, green category bars; **inc 2d** rounded emoji
  icon-tiles on the bills/recent lists via a shared seam-tested `catEmoji()`
  (💵 for money-in). **The Garden dashboard now matches the mock**; the only
  unbuilt mock element is the "▲ vs last month" pill (needs a prior-month
  figure `/api/dashboard` doesn't return — deferred, minor). render seam 42 +
  suite 334 throughout. Light/dark is a manual toggle OR follows the phone.
  **(3) done (Aug 3):** Garden-polished the other tabs — Bills rows get emoji
  icon-tiles + Goals get the 🌱 sprout (Activity already inherits icon-tiles via
  txnRow); the All/Spending/Income filter → rounded pills w/ green active, month
  switcher rounder, tag banner honey-pill; badges → soft-filled chips (cascades
  to income/tag chips + bill badges). Analytics/Ask were already token-themed.
  render seam 42 + suite 334. **(4) done (Aug 3):** growth motion — category
  bars / goal vessels grow up (scaleX) on render, the savings/income ring's
  conic fill animates 0→rate via a registered `@property --p`, balance hero +
  cards get a soft fade-rise; all replay on render, all off under
  prefers-reduced-motion (guard now kills animations too). **The Garden redesign
  (phases 1–4) is complete and deployed** — whole app, light+dark w/ crossfade,
  dashboard matches the mock, other tabs polished, growth motion. **The "vs
  last month" spent pill is done too (Aug 3)** — a seam-tested `vsLastMonth()`
  reads the existing `/api/income/trend` 2-month window on the frontend (no
  backend change; up=clay/down=green, null when no baseline), so the dashboard
  now matches the mock with nothing outstanding. Framework migration still
  deferred (CORE-DESIGN's no-framework line stands) — the one remaining
  optional future, if/when richer interactions demand it.

**NEW DIRECTION — Household Inventory ("the pantry"), SCOPED (Aug 3, 2026).**
Alta wants to go beyond finance: track the ~20–30 household staples they don't
want to run out of + a shared shopping list, so they don't buy twice or run
low. Design doc written: `docs/INVENTORY-DESIGN.md` (governs, checked against
CORE-DESIGN). Thesis: Ledger is uniquely placed because it already has the two
things standalone inventory apps lack — the **bank feed** (purchases = what
enters the home, for eventual self-population) and the **Ask assistant with
write access** (upkeep by conversation). Discipline: curated staples, NOT
exhaustive (exhaustive is the upkeep trap). Recommended MVP + settled defaults
(open to redirect): household-scoped (like bills/goals), ONE `items` table with
a 3-state `status` (stocked/low/out, NO quantities), the shopping list is a
DERIVATION not a stored table, one-offs archive themselves when bought, chat is
a first-class input from day one (add_item/set_item_status as direct writes
like classify_inflow). Deferred: purchase auto-population, restock prediction,
barcode, quantities, money tie-in. First non-finance domain → widens Ledger's
identity to "the shared household" (money invariants untouched — inventory
never touches money). Build order: **#008 items migration → verbs + derivations
(shopping_list/low_stock) + endpoints → Garden Inventory SPA view (Home
shortcut pill, 5-slot nav unchanged) → chat input → later inference/prediction.**
- **Inc 1 done (Aug 3, 2026).** Migration #008 creates the empty `items` table
  (schema_version 7→8): household staples + one-off needs, 3-state `status`
  (stocked/low/out), no quantities, soft-delete, `CHECK`-constrained `kind`/
  `status`. `items` into `GOVERNED_TABLES`; add_item/set_item_status/rename_item/
  set_item_note/archive_item rows added to CORE-DESIGN's registry first (verbs
  in inc 2); `REQUIRED_SCHEMA_VERSION` 7→8. **Enumerated-diff gate PASS**
  (notes/008: items=0 + schema_version bump, nothing else — inventory never
  touches money); suite 334 + 43 render. NOT deployed (deploy comes with a later
  inc, `#008 --live`).
- **Inc 2 done (Aug 3, 2026).** Verbs `add_item`/`set_item_status`/`archive_item`
  in `actions.py` (3-state, defaults + validation, audited; a one-off set
  `stocked` = bought auto-archives off the list); derivations `shopping_list`
  (staples low/out + active one-offs, urgent-first) + `low_stock` (staples only)
  — they read `items` not transactions, so the tripwire auto-covers them
  inflow-invariant; endpoints `GET /api/inventory` (items + computed shopping +
  low_count) and POST/PUT/DELETE thin callers (`login_required`, write scope for
  bearer). `test_item_verbs` + `test_inventory_routes` (incl. bearer write-scope
  gating). **Zero-diff balance gate PASS** (v8 source, 8242bd8→HEAD — inventory
  inert for the finance snapshot); suite 334→346 python + 43 render. Still not
  deployed.
- **Inc 3 done (Aug 3, 2026).** The Garden Inventory SPA view. Reached from a
  new **🧺 Pantry** Home shortcut pill (beside Bills/Analytics) + a desktop
  topnav tab (`TABS` grew to 7; the 5-slot mobile nav is deliberately
  unchanged — dedicated slot is a later IA call). Two cards: a derived "Need to
  buy" list (each row a "Got it" check-off = mark stocked; a one-off
  self-archives off the list when bought) and the Staples tracker with a
  tap-to-cycle **stocked→low→out** status chip (green/honey/clay, the badge
  palette), each card closing in a quick-add field; a faint ✕ stops tracking a
  staple. Pure `inventoryHTML(data)` in `render.js` (the analytics-helper
  pattern, node-seam tested); `itemIcon` gives pantry rows a 🧺 fallback + a few
  household keyword icons instead of the money-card glyph. `app.js` wiring is
  thin — cycle/got-it → `set_item_status`, adds → `add_item`, remove →
  `archive_item`, all the inc-2 endpoints (no backend change). Gotcha fixed: an
  input named `name` is shadowed by `form.name`, so the add handlers read the
  input directly. **Frontend only — no schema/derivation/route touched, so no
  balance gate** (like every prior frontend increment); suite 346 python + 43→48
  render. The in-app Browser tool worked this session: verified live end-to-end
  (status cycle drops Milk off the list + lowers the "running low" badge, both
  add fields, one-off archive-on-buy, mobile 5-slot nav + desktop 7-tab
  topnav). Still not deployed.
- **Inc 4 done (Aug 3, 2026).** Pantry chat input — Charlee keeps the pantry by
  talking ("we're out of coffee", "add paper towels", "what do we need?"). No
  new verbs/routes: the tools bottom out in the inc-2 endpoints the SPA uses
  (one write path). **Read surface (shared, both doors):** `ledger_inventory`
  joins the 13 read tools in `agent_read_tools.py` + a `ledger_mcp` wrapper
  (drift test stays green; Alta's MCP gains pantry *visibility* too) — it's the
  "what do we need?" read and how the model finds an item's `id` before
  changing it. **Write surface (Ask-only, Charlee's door):** `ledger_add_item`
  + `ledger_set_item_status` in `agent_write_tools.py` — direct writes like
  `classify_inflow` (logged, reversible, `ui:<name>`), executed via the session
  caller against POST/PUT `/api/inventory`; pantry never touches money, so no
  two-phase. Item removal is deliberately absent (ACL by omission — that's the
  app). System prompt gained the pantry capability; Ask-tab copy updated for
  honesty + a "what do we need?" example chip. **MCP-write tier (Alta's door)
  for the pantry is a later increment, if wanted.** Tests: pantry writes really
  create/flip the item row through the route + log as the person, bad id
  recoverable, write tools appear only with a caller (14 read + 3 write),
  `ledger_inventory` byte-equal to `/api/inventory` through MCP dispatch; four
  loop/route count bumps. Pure clients of gated endpoints → no balance gate;
  suite 346→350 python + 48 render. `ask_smoke.py` migrates to v8, so a live
  pantry question ("add coffee, we're low") is runnable with an
  `ANTHROPIC_API_KEY` (Pi key rotated Aug 18, 2026; expires 2026-09-17). **The pantry MVP (INVENTORY-
  DESIGN steps 1–4) is now CODE-COMPLETE** — tap OR talk.
- **DEPLOYED TO THE PI (Aug 3, 2026) — pantry MVP is LIVE.** Advanced `main`
  to rework's tree via `--no-ff` merge `0eb0301` (first parent = old main
  `26030f0`, tree byte-identical to rework, fast-forward push). Note: the FIRST
  `deploy.sh origin/main` run re-deployed old code — that run's internal
  `git fetch` landed a beat before `0eb0301` propagated, so it gated a no-op
  against unchanged code (safe: backup only, GATE PASS zero-diff, but
  `/api/inventory` still 404 over the tailnet). A manual `git fetch origin`
  (origin/main `26030f0`→`0eb0301`) then a re-run did the real thing:
  **GATE PASS** with the enumerated `#008` diff only (`items` None→0 +
  `schema_version` 7→8, **balance and every monthly total unchanged to the
  cent** — inventory never touches money), migration `#008` applied `--live`,
  `pifinance` restarted clean. Verified over the tailnet: `/api/inventory` now
  401 (was 404), served `render.js`/`app.js` carry the pantry frontend.
  Rollback backup `finance.db.bak-2026-08-03-211145`. **CONFIRMED LIVE on
  Charlee's/Alta's phone** — the Pantry tab and add both work (after a hard
  refresh). Lesson (2nd time, after the mobile-nav fix): a frontend deploy needs
  a per-device hard refresh to bust cached `app.js`/`render.js` — a stale cache
  made pantry "add" appear dead until refresh. `ledger-mcp` gains
  `ledger_inventory`; restart it + reconnect the client to see the new tool
  (app pantry works regardless).
- **Cache-busting shipped (Aug 3, 2026) — so future frontend deploys self-bust.**
  `index()` (app.py) now stamps `style.css`/`render.js`/`app.js` with a
  `?v=<mtime>` token and serves the shell `Cache-Control: no-cache`. Per-file
  mtime read at serve time (no build step, no git at runtime): a deploy's
  `git checkout` advances only the changed files' mtime, so the browser
  re-fetches exactly those. Route only → no balance gate;
  `test_index_cache_busting` locks it (stamped, no-cache, tracks mtime, stamped
  URL still serves). Suite 350→353 + 48 render. **One more hard refresh needed
  after THIS deploys** (to pick up the no-cache shell + new app.js); every
  frontend deploy after is automatic.
- **Cache-busting DEPLOYED (Aug 3, 2026).** Advanced `main` via `--no-ff` merge
  `be27345` (first parent = old main `0eb0301`, fast-forward push); a clean
  `git fetch origin && deploy.sh origin/main` → **GATE PASS zero-diff, no
  migration**, service restarted. Verified over the tailnet: `/` serves the
  `?v=<mtime>`-stamped tags + `Cache-Control: no-cache`, stamped asset 200.
  Both phones hard-refreshed once (the LAST manual refresh) → pantry add works.
  Future frontend deploys now self-bust.

**INVENTORY-DESIGN step 5 — purchase-feed auto-population, underway (Aug 3, 2026).**
Scoped with Alta: matching = **auto-guess by item name + optional override
phrase**; scope = **restock hints only** (new-staple suggestions deferred). Key
honest constraint surfaced first: SimpleFIN gives the MERCHANT, not products, so
this works for merchant-identifiable staples (dog food ← "chewy") and can't tell
coffee from milk inside a grocery run — the design leans on that. Model mirrors
income_rules; "suggest, don't assert."
- **Inc 5a done (Aug 3, 2026).** Migration #009 — `items.restock_match` (nullable
  override phrase; NULL → derivation falls back to the item name). Guarded `.py`
  (PRAGMA gate), `REQUIRED_SCHEMA_VERSION` 8→9. **Enumerated-diff gate PASS**
  (notes/009: only `schema_version` 8→9 — adding a column changes no row count;
  inventory never touches money). Suite 353.
- **Inc 5b done (Aug 3, 2026).** The logic. `restock_suggestions(db)` — each
  staple low/out AND with a matching **outflow** since it ran low (purchase dated
  ≥ the item's `updated_at`), matched by `restock_match` phrase or else the item
  name (case-insensitive, `instr`); one per staple, most-urgent first, evidence =
  the most recent matching purchase. OUTFLOWS ONLY → tripwire-covered; a
  manufactured matching inflow is proven ignored. `set_item_match` verb
  (set/clear, audited, registered in CORE-DESIGN); `add_item` accepts
  `restock_match`; PUT `/api/inventory/<id>` now takes status and/or
  restock_match; GET `/api/inventory` adds `restock_suggestions` (purchase amount
  {cents, display}). `item_to_json` carries `restock_match`. `ledger_inventory`'s
  shared description mentions suggestions → **both doors already surface them**
  (Charlee/Alta can ask "what did I probably restock?" NOW). No schema change →
  **zero-diff balance gate PASS**; suite 353→362.
- **Inc 5c done (Aug 4, 2026) — the Pantry restock UI.** `inventoryHTML` gained a
  "Looks like you restocked?" nudge card at the top of the pantry view (only when
  `restock_suggestions` is non-empty): each row shows the evidence purchase
  (`Bought <desc> · <short date> · <display amount>`) and a one-tap "Yes,
  restocked" → `data-restock-confirm` → the existing `set_item_status(id,
  'stocked')` (drops it off the shopping list). Each staple row also gets a faint
  🔎 match-editor (`data-item-match`) — a `prompt()` pre-filled from
  `window._inv` (stashed in `renderInventory`, the `_txns`/`_bills` pattern; no
  user content in an attribute since `esc` doesn't escape quotes) that PUTs
  `restock_match` (blank clears); a set phrase shows inline as `🔎 matches "…"`.
  New `shortDate` helper (exported). Three small CSS rules (`.restock-card` green
  left-accent, `.item-match:hover` neutral not danger-red, italic `.match-hint`).
  Frontend only — no schema/derivation/route change, **no balance gate**; render
  seam 48→52, full python suite 362 green. Visual sign-off was the render-seam +
  a real-markup dump (the in-app Browser tool was wedged again — 300s navigate
  timeouts, same as recent sessions); live on-device check comes after deploy.
  **DEPLOYED TO THE PI (Aug 4, 2026).** Advanced `main` to rework's tree via
  `--no-ff` merge `3cf9784` (first parent = prior main `a07f470`, fast-forward
  push; rework committed at `e2ae7aa`); `deploy/deploy.sh origin/main` → **GATE
  PASS, zero diff, no structural changes** (frontend only; migrate a no-op —
  already schema v9). Rollback backup `finance.db.bak-2026-08-04-161552`. **This
  deploy was the first to actually exercise the #009-shipped `deploy.sh`
  hardening** (both self-replaced before running last time): the backup ran
  through the WAL-safe `VACUUM INTO` path, and `deploy.sh` auto-restarted
  `ledger-mcp` (`Requires=` stops it with the app) — no manual restart needed.
  Both ops gaps [[ledger-ops-layer]] flagged are now closed and proven. `/api/
  status` 200; on-device check of the restock nudge + 🔎 match editor is a
  per-device hard-refresh away.
- **Step 5 SECOND HALF — restock *prediction* from cadence — DONE + DEPLOYED
  (Aug 5, 2026).** New read-time derivation `restock_forecast(db, min_purchases=3)`:
  for each staple with **≥3 matching purchases on distinct days**, the **median
  gap** between purchase dates projects `predicted_date = last_purchase +
  interval` (median is robust to one odd early/late buy; ≥3 = the conservative
  "suggest don't assert" bar, Alta's call). Purchase-matching factored out of
  `restock_suggestions` into a shared `_matching_purchases` helper (behavior-
  neutral — its tests stayed green). **Deliberately clock-free**: the derivation
  returns only history-derived facts (interval/last/predicted), never a "today",
  so it stays an inflow-insensitive aggregate the tripwire covers **with no
  exemption**; the "days-until / overdue" framing is computed at the **view
  layer** against the client's real date. (Honest deviation from the design doc's
  "rides `_monthly_series`" sketch — cadence is intervals between purchases, not
  monthly buckets.) `/api/inventory` gains `restock_forecast` (rides
  `ledger_inventory` to both doors, pure passthrough — MCP byte-equality test
  green). Frontend: a honey-accented **"Coming up"** pantry card
  (`restockForecastHTML`, stocked staples due ≤14d or overdue, soonest-first,
  informational — no auto-add). Scope was **prediction only** (Alta's call);
  **new-staple suggestions deferred** to their own increment. Seeded **zero-diff
  balance gate PASS** (23 values, no money path touched) + live deploy GATE PASS
  (no migration, schema stays v9; `finance.db.bak-2026-08-05-001709`); `ledger-mcp`
  auto-restarted. Suite 362→**369**, render seam 52→**57**. Honest caveat: sparse
  on real data at first (bank feed only ~2 weeks old → few staples have 3+
  matching purchases yet; fills in as history accrues), and inherits 5b's
  merchant-not-product limitation.
- **DEPLOYED TO THE PI (Aug 4, 2026) — step-5 backend (5a `#009` + 5b) is LIVE.**
  Advanced `main` to rework's tree via `--no-ff` merge `a07f470` (first parent =
  old main `be27345`, tree byte-identical to rework, fast-forward push); ran
  `deploy/deploy.sh origin/main` on the Pi (altamash). **GATE PASS** — balance and
  every monthly total unchanged to the cent, only the enumerated `#009` structural
  diff (`schema_version` 8→9; inventory never touches money); migration `#009`
  applied `--live`, `pifinance` restarted clean, `/api/status` OK; `ledger-mcp`
  restarted by hand (this deploy's `deploy.sh` doesn't yet auto-restart it — that
  fix shipped now, takes effect next deploy). Rollback backup
  `finance.db.bak-2026-08-04-140904`. Merge carried the whole Aug-4 agent/ops
  layer alongside #009 (a deliberate batch — safe because the gate is
  authoritative and every non-#009 change is tooling/docs/deploy/frontend, no
  schema/money-derivation impact). Gated via the `ledger-release` agent; the pre-
  gate step-C needed the expectation file pulled from `origin/rework`
  (`git show origin/rework:notes/009-gate-expectation.seed.json`) since the
  working tree was still at pre-#009 `be27345`. The chat-door restock suggestions
  are now live (Charlee/Alta can ask "what did I probably restock?").
- Alternative tracks if step 5 is paused: analytics Tier B (#13–16) or the
  income-visibility policy.
- **DEPLOYED TO THE PI (Jul 27, 2026).** The deployed line had drifted ~27
  commits behind `rework`; reconciled and shipped the same day. Pushed
  `rework` (`c01c747`); advanced `main` to rework's exact tree via `--no-ff`
  merge `2ba5056` (first parent = old `main`, fast-forward push); ran
  `deploy/deploy.sh origin/main` on the Pi. GATE PASSED — no money moved, only
  the enumerated structural diff (`api_tokens` table + `schema_version` 5→6);
  migration #006 (the only pending one) applied `--live`; service restarted
  clean. Live-verified over the tailnet: the formerly-404 read endpoints
  (`household_snapshot`, `transactions/search`, all `/api/analytics/*`,
  `income/trend`) now 401 (exist, auth-gated), `POST /api/tokens` now 401 (was
  405), bad bearer → 401. The Pi now runs the full read tier + bearer auth.
  Rollback backup: `finance.db.bak-2026-07-27-190635`.
- **MCP server stood up on the Pi over Tailscale (Jul 29, 2026) — Phase 3
  done.** `ledger-mcp.service` installed (sed-rewritten pi→altamash), `.env`
  `LEDGER_MCP_*` set (a per-person `read` token minted through the app's
  login→`POST /api/tokens`, bound to the Pi's tailnet IP `100.108.237.13:8765`,
  tailnet-only, no Funnel). Verified from this Mac over the tailnet: a real
  streamable-HTTP client at `http://raspberrypi:8765/mcp` lists all 13 tools
  and `ledger_household_snapshot` returns live data (full chain proven: token
  valid → Flask reachable → real numbers). Alta's Claude Code `ledger` client
  repointed from the local synthetic soak to the Pi. Alta now soaks the read
  tier against REAL data over Tailscale (the design's intended week-long soak).
- First read-tier brick done: `GET /api/household_snapshot` — one-call
  overview composing `derive_balance`/`spending_summary`/`income_summary` +
  goals + bills, every money field as `{cents, display}` (`money_display`
  helper), no new math (can't disagree with the dashboard). Decision-
  independent: serves both doors, needs no auth/exposure decision yet,
  matches current full-visibility default. Pure read; zero-diff gate; suite
  210→214.
- Second read-tier brick done (Jul 27): `GET /api/transactions/search` —
  the assistant's EVIDENCE tool (the one read it needed and lacked), vs the
  summary endpoints for totals. Optional ANDed filters (query substring,
  date_from/to, direction, income_type, category, paid_by username→owner),
  paginated (limit 1..100/offset, `total_matches`+`has_more`), money
  `{cents, display}`. Pure read; zero-diff gate; suite 223→233. **Read tier
  is now functionally complete** for the assistant (snapshot + summaries +
  trends + search); what remains for step 7 is the door decision, then
  `api_tokens`/auth + the client, then the two-phase write tier.

Also queued (analytics extensions, not blocking step 7): **Tier A backend
is complete (#8–12).** All are pure read-time derivations/endpoints under
`/api/analytics/*`, zero-diff gated, `{cents, display}` money. What remains
on the analytics track:
- Analytics-tab **frontend batch — done (Jul 29, 2026).** The Analytics tab
  now renders all Tier A reads under the existing month-window nav: the
  income-vs-spend chart (unchanged), a rolling savings-rate strip
  (`savingsRateTrendHTML`), spending composition — category mix reusing the
  dashboard `cat-bar` + a top-merchants list (`spendingCompositionHTML`), a
  category-trend drill-in for the month's biggest category, no picker
  (`categoryTrendHTML`), per-member paid/owed/net (`memberBreakdownHTML`),
  and bill planned-vs-actual reusing the badge palette (`billVarianceHTML`).
  All pure helpers in `render.js`, unit-tested in the `node tests/test_render.js`
  seam (26→35 checks); `renderAnalytics` fans out the six endpoints with
  `Promise.all`. Money shapes handled per-endpoint: composition/member/bill
  speak `{cents, display}`, income/category trends speak plain dollars.
  Frontend only — no gate. Visually verified against `style.css` in a
  throwaway harness across a refund month (all-green chart) and negative
  member-net / bill-variance / category-delta (the −$X fix below in action).
- **Tier B (#13–16)** — heuristics (recurring detection, cash-flow
  forecast, anomaly flags, goal pace); budgets (Tier C) stays deferred.
None of this blocks step 7 (the assistant is a sibling surface, not built
on the analytics). The read tier the assistant needs is already complete.

Cosmetic follow-up surfaced by inc 5 — **done (Jul 29, 2026).** A negative
money value (a month's Spent when a refund exceeds spend; a negative member
net, bill under-run, or category MoM delta) now renders `−$353.51`, minus
before the symbol, matching the server's `money_display` and the income
card's existing `−`. The fix was one function: `Render.fmt` in `render.js`
(the backend `money_display` was already correct). Pinned in
`tests/test_render.js`.

Repo housekeeping: `rework` → `main` merge **done (July 26, 2026)** —
`origin/main` now == `rework`'s tree via merge commit `09c8694`
(fast-forward push, see the reconciled topology note above). `v1.0` tagged
at `41c2040` on origin. Remaining non-feature task: Tailscale on the Pi
for phone access (headless).

**Agent + ops layer built (Aug 4, 2026) — a hands-off operations tier around
the app, all on `rework` and pushed; frontend/tooling only (no app/schema/
derivation change), so nothing to gate.**
- Seven role-scoped subagents in `.claude/agents/` under one standard,
  `docs/OPERATING-CHARTER.md`: `ledger-analyst` (read-only analysis over the MCP
  reads), `ledger-security` (defensive audit, advisory), `ledger-maintenance`
  (deps/back-end, stops before commit), `ledger-ops` (live-Pi SRE, recommend-
  only), `ledger-health-sweep` (weekly code+dep sweep), `ledger-release`
  (gated-deploy copilot — see NEXT), `ledger-chief-of-staff` (reconciles reports
  → one weekly briefing). Cross-session detail: memory [[ledger-ops-layer]].
- **Pi Ops guardian** — `deploy/ops-health-check.sh` + `deploy/pifinance-ops.
  {service,timer}`, installed OUT of the repo at `~/pifinance-ops/` on the Pi
  (so `deploy.sh`'s clean-tree guard stays happy), daily 07:00, LIVE + green.
  Checks service/disk/sync-freshness/backup-restorability/SECRET_KEY/API-key;
  alerts file a GitHub `ops-alert` issue on amber/red via curl+PAT (`.env`:
  `OPS_ALERT_GH_REPO` + `OPS_ALERT_GH_TOKEN`).
- Two cloud routines (RemoteTrigger): Mon 08:00 ET health-sweep, Fri 08:00 ET
  Chief-of-Staff briefing (both file issues on `evenkeel`).
- **Security audit** (`docs/SECURITY-AUDIT-2026-08-04.md`): no exploitable
  vulns; findings are hardening (rate-limit `/api/ask`, cookie Secure flag,
  login timing) + a clean dependency scan. Finding #1 (SECRET_KEY + 2 workers)
  VERIFIED RESOLVED (it's set on the Pi).
- `deploy.sh` hardened: WAL-safe backup (`VACUUM INTO`, not a raw `cp` — a cp of
  the WAL-mode live DB dropped uncheckpointed transactions) and it now restarts
  `ledger-mcp` after a deploy. Both activate on the deploy AFTER the one that
  ships them (deploy.sh backs up + self-replaces before those lines run).
- **Backup retention — self-pruning (Aug 6, 2026) — DEPLOYED.** Third piece of
  the deploy.sh hardening lineage. Problem: deploy.sh writes a `finance.db.bak-*`
  on EVERY run — including gate-failed and same-day propagation-race re-runs —
  with no pruning, so backups accumulated until the Pi Ops guardian's backup-count
  alert fired (28 files on Aug 6, amber two days running: `evenkeel` issues #4, #6;
  hand-pruned to 10 that day). Fix (design in `docs/BACKUP-RETENTION-DESIGN.md`):
  a best-effort prune step (3b) right after the new backup is written + verified —
  keep newest N (`DEPLOY_KEEP_BACKUPS` from `.env`, default 10; keep it < the
  guardian's `MAX_BACKUPS`=12), delete the rest, so the very runs that cause the
  bloat self-limit. **Keep-newest-N** (not time-thinning) — filenames embed the
  timestamp, so lexical sort == chronological. Safety: the just-written `$BACKUP`
  is newest → this run's own rollback point can never be pruned; the off-Pi golden
  backup is outside the glob; nothing is deleted until the new backup passes
  `PRAGMA integrity_check` (immutable=1 — the guardian's integrity-before-trust
  discipline); non-fatal under `set -euo pipefail` so housekeeping never aborts a
  deploy. Prune lives in **deploy.sh, not the guardian** — the guardian stays
  read-only, keeping its `> MAX_BACKUPS` amber as an independent backstop. Verified
  off-Pi by extracting the real `prune_backups` function and sourcing it against
  dummy dirs (11 checks: no-op under limit, keeps exactly N, keeps `$BACKUP`, never
  a sidecar, refuses+warns on a corrupt new backup, honors the `.env` override).
  That dry-run caught a real pre-Pi regression: the optional-key `grep .env`
  aborted the whole deploy under `set -e`+`pipefail` when `.env` lacked the key
  (the default) — fixed with `|| true`. Ops tooling only — no
  schema/verb/derivation/money path, balance gate N/A. Committed on `rework`
  `6b95541`, deployed via `main` `e1fe6b4` (`--no-ff` merge, first parent = prior
  main `3fc0201`, tree == rework; fast-forward push) — **GATE PASS zero-diff, no
  migration**. Shipped with a two-run deploy (the "takes effect on the deploy AFTER
  the one that ships it" quirk): run 1 swapped in the new script, run 2 executed it
  and **pruned 13→10 live**, integrity-gated on the fresh backup. Count on the Pi
  is now 10; guardian reads green on the backup-count line.

**Pantry #009 DEPLOYED (Aug 4, 2026) — done.** The gated migration shipped via
the `ledger-release` agent's go/no-go: `origin/main` advanced to rework's tree
(`--no-ff` merge `a07f470`, first parent = old main `be27345`, fast-forward
push), `deploy/deploy.sh origin/main` on the Pi → **GATE PASS** (enumerated
`schema_version` 8→9 only, no money moved), `#009` applied `--live`, `pifinance`
+ `ledger-mcp` restarted, `/api/status` 200. Rollback backup
`finance.db.bak-2026-08-04-140904`. Deployed line is now schema v9, `origin/main`
tree == `rework`. (Detail in INVENTORY-DESIGN step-5 block above.)

**Pantry step 5 COMPLETE + DEPLOYED (through Aug 5, 2026).** The whole
INVENTORY-DESIGN step 5 now ships: purchase-feed restock *hints* (5a `#009` + 5b
logic + 5c UI) AND restock *prediction* from cadence (`restock_forecast` + the
"Coming up" card). Deployed line is `origin/main` `f8ea301`, schema v9, tree ==
`rework` (`f57cc4a`, one doc-only commit ahead: this CLAUDE.md update). No open
deploy.

**Analytics frontend batch — DONE + merged to `main` (`5ded8a8`, Aug 5, 2026).**
The backend-only Tier B reads now render as Analytics-tab cards: cash-flow
forecast (#14), anomaly flags (#15), recurring/subscriptions (#13), goal pace
(#16) — four pure `render.js` helpers + a `renderAnalytics` `Promise.all`
fan-out, reusing the Garden card classes. Node-seam tested (57→62), frontend
only, no gate. (Deploy to the Pi is Alta's manual `deploy.sh` trigger — verify
before assuming it's live.)

**New-staple suggestions — DONE (Aug 5, 2026; on `claude/ledger-next-increment-prw28h`,
draft PR #5).** The remaining INVENTORY-DESIGN step-5 sibling. New read-time
derivation `new_staple_suggestions(db, min_purchases=3)`: clusters **outflows**
by normalized merchant (reuses `_normalize_merchant`) and offers those bought on
**≥3 distinct days** that aren't already tracked and aren't fixed-amount
subscriptions (excluded via `recurring_charges`) — the *discovery* counterpart
to `restock_suggestions`/`restock_forecast`, which act on already-tracked
staples. **Clock-free + outflows-only** → tripwire-covered, no exemption; reads
transactions + items, never touches money. `GET /api/inventory` gains
`new_staple_suggestions` (`total_spent` `{cents, display}`); rides
`ledger_inventory` to both doors (MCP byte-equality test extended). Pantry UI: a
muted "Bought a lot — track it?" card (`newStapleSuggestionsHTML`); one-tap
Track `add_item`s the merchant as a staple, seeding `restock_match` from the
suggestion. No schema/migration, no money-path change → **zero-diff balance gate
PASS** (`origin/main`→HEAD, 21 values); suite 414 python + 65 render. Honest
caveat inherited from step 5: merchant-not-product (finds a pet store, not one
grocery item). **Not yet deployed** — frontend + read-endpoint, ships through
the zero-gate frontend deploy path when Alta merges + runs `deploy.sh`;
`ledger-mcp` picks up the extended `ledger_inventory` desc on its restart.

**Income-visibility policy — RATIFIED: full transparency (Aug 5, 2026).** The
last open step-7 design question, closed. Design pass held (recorded in
INCOME-DESIGN "Two people can see each other's paychecks" + AGENT-DESIGN "What
the agent layer does to the income visibility question"): both members see all
income, matching the rest of the pooled-visibility app — Alta's call, neither
wants income private. A decisive finding drove it past a mere default: **for a
two-person household, owner-only rows + shared aggregates does NOT give privacy**
— a partner who sees any blended aggregate (net_cash_flow, savings_rate), knows
their own income, and sees shared spend can solve for the other's income by
subtraction. So the only coherent options were full transparency or a real
"personal income mode" (owner-scoped rows *and* aggregates); the household chose
transparency. The policy is the **absence** of per-owner filtering, pinned as a
cross-door tested contract in `tests/test_income_visibility_policy.py` (a
paycheck owned by each member, viewed as the other through BOTH the session and a
read token, shows both incomes + the household total; three teeth proven to bite
by temporarily injecting `WHERE paid_by=<viewer>`). Enforcement point is ready if
ever reopened: `g.auth["user_id"]` is the uniform key (`_resolve_auth` populates
it for session and token alike). **Docs + one load-bearing test only — no schema,
verb, derivation, route, or money-path change → no balance gate applies**; suite
414→**417** python + 65 render. **CORE-DESIGN step 7 (the assistant) is now fully
settled — no open design questions remain.**

Shipped alongside (Aug 5, 2026), via PR #5 (merged to `main` `14901b7`, DEPLOYED
— GATE PASS zero-diff, no migration, backup `finance.db.bak-2026-08-05-130114`):
`new_staple_suggestions` (pantry "Bought a lot — track it?") AND the
**maintenance pin** `mcp>=1.2,<2` (`a9b7dd1`) — mcp 2.0 removed
`mcp.server.fastmcp.FastMCP`, breaking a fresh install of `ledger_mcp.py`; the Pi
was unaffected (its 1.x already satisfied `>=1.2`) but the pin protects rebuilds /
`pip -U` / CI. `rework` reconciled to `main`'s tree afterward (merge `7f03984`,
first parent = old rework tip so the push fast-forwarded; tree byte-identical to
`main` — invariant restored).

**Pantry predicted-low nudge — DONE + DEPLOYED (Aug 5, 2026).** The
INVENTORY-DESIGN step-5 payoff: `restock_forecast`'s "Coming up" card was
read-only, so the prediction never *did* anything. Now an **overdue or due-today**
stocked staple (predicted_date ≤ the client's today, computed at the view layer —
the derivation stays clock-free) gets a one-tap **"Mark low"** button that flips it
to `low` via the existing `set_item_status` verb/endpoint, dropping it into "Need
to buy." Future "heads-up" rows keep their date badge, no action — the nudge only
fires when the prediction says you're probably low *now*. Still a human-confirmed
suggestion, never an auto-flip (INVENTORY-DESIGN discipline). **Frontend only** —
`restockForecastHTML` (render.js) grows the button on `days <= 0` rows, one line
of `data-mark-low` wiring in app.js reusing `setItemStatus`; no schema, verb,
derivation, route, or money path → **no balance gate**. render seam 65→66 (overdue
& due-today actionable, future/1-day-out not); full python suite 417 green. Visual
pass in light AND dark via a throwaway harness rendering the real function against
`style.css` (in-app Browser tool worked this session). Deployed via `main`
`47fb5b0` (`--no-ff` merge, first parent = prior main `14901b7`, tree == rework),
`deploy.sh origin/main` → GATE PASS zero-diff, no migration; verified live
(`data-mark-low` served from the Pi's `render.js`, `/api/status` 200).

**Pantry broken-match detector — DONE, NOT YET DEPLOYED (Aug 5, 2026).** The
brainstorm's highest-leverage inference: the match phrase (`restock_match`, or the
item name when unset) is the linchpin of EVERY purchase inference — restock hints,
forecast, and the predicted-low nudge all bottom out in `_matching_purchases` — so
a staple with a wrong/too-specific phrase silently gets no hints forever and
nobody would know. New read-time derivation `unmatched_staples(db)`: active
staples whose phrase has matched ZERO purchases ever; each carries name,
`restock_match`, `matched_by` (phrase|name), and `tracked_since` (created_at).
**Clock-free** (a "tracked ≥21 days" grace lives at the view layer against the
client date, so a just-added staple isn't nagged) and **outflows-only** via
`_matching_purchases` (an inflow naming the item never counts as a match, so a
broken staple stays surfaced) → tripwire-covered, no exemption; reads items +
transactions, never touches money. `GET /api/inventory` gains `unmatched_staples`;
rides `ledger_inventory` to both doors (MCP byte-equality test extended). Pantry
UI: a muted "Check the match?" card (`unmatchedStaplesHTML`) listing each
long-unmatched staple with a **"Fix match"** action reusing the existing
`data-item-match` editor (no new app.js wiring). A REVIEW prompt, never an
assertion the phrase is wrong — some staples are bought inside grocery runs and
can't match by product (the step-5 merchant-not-product limit). No schema/
migration, no money path → **zero-diff balance gate PASS** (`origin/main`→HEAD);
suite 417→**422** python + 66→**70** render. Visual pass in light+dark via harness.
**DEPLOYED (Aug 5, 2026)** via `main` `16d575d` (`--no-ff` merge, first parent =
prior main `47fb5b0`, tree == rework), `deploy.sh origin/main` → GATE PASS
zero-diff, no migration; `ledger-mcp` restarted (picks up the extended
`ledger_inventory` passthrough). Verified live: the Pi's `render.js` serves
`unmatchedStaplesHTML` + "Check the match?". Deploy note: the first `deploy.sh`
run hit the propagation race (its `git fetch` got the prior `47fb5b0` a beat
before `16d575d` landed, so it re-shipped predicted-low); a second `git fetch
origin && deploy.sh origin/main` deployed `16d575d` — the same race+fix seen on
the Aug 3 pantry MVP deploy.

**Pantry list-rot detector — DONE, NOT YET DEPLOYED (Aug 5, 2026).** Third pantry
inference this session, and the exact inverse of `restock_suggestions`. New
read-time derivation `stale_shopping_items(db)`: staples that have been **low or
out** for a while with **no matching purchase since they ran low** — sitting on
the shopping list, forgotten (restock_suggestions owns the ones WITH a purchase-
since, a probable restock; this owns the ones without). Each carries name,
status, and `low_since` (updated_at, the day it went low/out). **Clock-free** (a
"low/out ≥14 days" grace lives at the view layer) and **outflows-only** via
`_matching_purchases` (an inflow naming the item is never the missing restock, so
a neglected item stays surfaced) → tripwire-covered, no exemption; reads items +
transactions, never touches money. `GET /api/inventory` gains
`stale_shopping_items`; rides `ledger_inventory` to both doors (MCP byte-equality
test extended). Pantry UI: a "Still need these?" card (`staleShoppingHTML`) below
"Need to buy", each row showing how long it's been neglected + a **"Not anymore"**
action reusing the existing `data-item-remove` archive (no new app.js wiring;
still-need-it → leave it, it stays on the list). No schema/migration, no money
path → **zero-diff balance gate PASS**; suite 422→**426** python + 70→**73**
render. Visual pass light+dark via harness. **DEPLOYED (Aug 5, 2026)** via `main`
`ed38edd` (`--no-ff` merge, first parent = prior main `16d575d`, tree == rework),
`deploy.sh origin/main` → GATE PASS zero-diff, no migration (no propagation race
this time); verified live (`staleShoppingHTML` + "Still need these?" served,
prior cards intact).

**Pantry money tie-in — DONE, NOT YET DEPLOYED (Aug 5, 2026).** INVENTORY-DESIGN
step 5's explicitly-named deferred future ("$40/mo on coffee"). New read-time
derivation `staple_spend(db, min_purchases=3)`: for each tracked staple with ≥3
matching purchases on distinct days, `total_cents` + `monthly_cents` (total ÷
inclusive calendar months first→last, float-free via `round_ratio`) — what the
habit costs, over the SAME `_matching_purchases` every restock inference uses.
**Clock-free** (total + span are history-derived, no "today") and **outflows-only**
(an inflow never inflates a staple's cost) → tripwire-covered, no exemption; it
REPORTS money but never MOVES it (integer cents, computed on read — the money
invariants hold). `GET /api/inventory` gains `staple_spend` with `total`/`monthly`
as `{cents, display}` at the edge; rides `ledger_inventory` to both doors (MCP
byte-equality test extended). Pantry UI: a "What your staples cost" card
(`stapleSpendHTML`, priciest-first) below Staples — "Coffee · $60 over 3 mo · 3×"
with a `~$20.00/mo` badge; informational, no action, no client date needed.
Honest limit (step 5): merchant-level — the whole coffee shop, not one cup; a
grocery-hidden staple shows nothing. No schema/migration; reports money but the
gate's balance/monthly/rowcount snapshot is untouched → **zero-diff balance gate
PASS** (`origin/main`→HEAD, 23 values); suite 426→**430** python + 73→**75**
render. Visual pass light+dark via harness. **DEPLOYED (Aug 5, 2026)** via `main`
`a63f6d1` (`--no-ff` merge, first parent = prior main `ed38edd`, tree == rework),
`deploy.sh origin/main` → GATE PASS zero-diff, no migration; verified live
(`stapleSpendHTML` + "What your staples cost" served, prior cards intact).

**Pantry post-shopping review nudge — DONE, NOT YET DEPLOYED (Aug 5, 2026).** The
last of the four brainstormed pantry inferences, and the one that leans hardest
INTO the merchant-not-product limit: the feed can't say WHAT you bought inside a
grocery run, so instead of guessing which staples you restocked, it prompts you
to review. New read-time derivation `last_shopping_trip(db)`: the most recent
outflow in a shopping category (`SHOPPING_CATEGORIES = Groceries, Household`),
`{date, merchant, category}` or None. **Clock-free** (returns only the trip date)
and **outflows-only**, settlements excluded (like `top_merchants`) → an inflow
never counts as a trip, tripwire-covered, no exemption; reads transactions, never
touches money. `GET /api/inventory` gains `last_shopping_trip`; rides
`ledger_inventory` to both doors (MCP key-set test extended). Pantry UI: a gentle
green nudge (`postShoppingHTML`) above "Need to buy" — "You shopped yesterday · 🛒
FRESH MART — check off anything you restocked below" — shown ONLY when the trip is
within a **3-day window** (view-layer) AND the shopping list is non-empty, so it
self-clears once the list is emptied or the trip ages out. No action of its own
(it points at the Need-to-buy Got-it buttons — no duplication). No schema/
migration, no money path → **zero-diff balance gate PASS**; suite 430→**433**
python + 75→**78** render. Visual pass light+dark via harness. **DEPLOYED (Aug 5,
2026)** via `main` `e5b50bb` (`--no-ff` merge, first parent = prior main
`a63f6d1`, tree == rework), `deploy.sh origin/main` → GATE PASS zero-diff, no
migration; verified live (`postShoppingHTML` + "check off anything you restocked"
served, prior cards intact).

The pantry inference track is complete (predicted-low ✅ + broken-match ✅ +
list-rot ✅ + money-tie-in ✅ + post-shopping ✅, all deployed).

**ANALYTICS TIER C — BUDGETS, underway (Aug 5, 2026).** Category spending limits,
designed in `docs/BUDGETS-DESIGN.md` (governs, checked against CORE-DESIGN).
Settled with Alta: **simple monthly budgets** (fresh limit each month, NOT
rollover envelopes), an **Analytics-tab card** (not a dedicated view), per-category
limits, any category budgetable (picker defaults to `DEFAULT_CATEGORIES`),
display-only (no alerts v1), show an "unbudgeted spend" line, refunds net against
actuals via `spending_summary`. Build order (one migration/verb per merge): **#010
migration → `set_budget`/`remove_budget` verbs → `budget_status` derivation +
endpoint → Analytics UI.** First schema-touching feature since #009 — inc 1
carries an enumerated-diff gate + a `--live` migration on deploy; the rest are
zero-gate reads/frontend.
- **Inc 1 done (Aug 5, 2026).** Migration #010 creates the empty `budgets` table
  (schema_version 9→10): `category UNIQUE` + `amount_cents` (monthly limit) +
  soft-delete, mirroring #008's additive posture. `budgets` into `GOVERNED_TABLES`;
  `set_budget`/`remove_budget` rows added to CORE-DESIGN's registry first (verbs in
  inc 2); `REQUIRED_SCHEMA_VERSION` 9→10. **Enumerated-diff gate PASS** (notes/010:
  `budgets`=0 + `schema_version` bump, nothing else — a budget is not a
  transaction, never touches money); suite 433 green. NOT deployed (deploy comes
  with a later inc, `#010 --live`).

- **Inc 2 done (Aug 5, 2026).** Verbs `set_budget`/`remove_budget` in `actions.py`
  (validate → edit → audit, the standard contract): `set_budget` upserts one row
  per category (`INSERT … ON CONFLICT(category) DO UPDATE`, reactivating a removed
  one), `remove_budget` soft-deletes (`active=0`, NotFound on missing/already-
  inactive). Thin routes `GET`/`POST /api/budgets` + `DELETE /api/budgets/<id>`
  (`login_required`, write scope for bearer), money `{cents, display}` at the edge
  via `budget_to_json`. `test_budget_verbs` (5) + `test_budget_routes` (5, incl.
  bearer write-scope gating). No new schema (rides inc 1's v10), no money path →
  **isolated zero-diff gate PASS** (`bc8fddb`→HEAD); suite 433→**443**. Still not
  deployed (deploy with a later inc, `#010 --live`).

- **Inc 3 done (Aug 5, 2026).** Derivation `budget_status(db, period)`: for each
  ACTIVE budget, `budgeted`/`actual`/`remaining`/`over`/`pct` where **actual is
  refund-netted** (reads `spending_summary`), plus `unbudgeted_spend_cents` (net
  spend in categories with no budget, so nothing hides); over-budget sorts first.
  EXEMPT in the tripwire like `category_trend` (reads refund inflows via
  spending_summary — bounded exemption; also takes a `period` arg). `GET
  /api/analytics/budget-status` (period default `current_period()`, money `{cents,
  display}` at the edge, `pct`/`over` pass through). `test_budget_status` (4:
  refund netting, over-budget, unbudgeted, over-first sort) + `test_budget_status_
  route` (2). No new schema, no money-path change → **isolated zero-diff gate PASS**
  (`e085bf2`→HEAD); suite 443→**449**. Still not deployed (deploy with inc 4,
  `#010 --live`).

- **Inc 4 done (Aug 5, 2026) — feature CODE-COMPLETE.** The Analytics-tab Budgets
  card: `budgetStatusHTML(data, categories)` (render.js) — each budget a progress
  bar (green under, red over via `.cat-bar i.over`, capped at 100% width) with
  "actual of limit · pct%" and a remaining/over badge, ✎ edit (prompt) + ✕ remove;
  an "Unbudgeted spend" line so nothing hides; a set-a-budget form (category
  datalist from `/api/categories` + amount). `renderAnalytics` fans in
  `/api/analytics/budget-status` + `/api/budgets` (ids) + `/api/categories`,
  stashes `window._budgetStatus`/`window._budgets` (index-addressed actions, no
  user content in attributes); `setBudget`/`editBudget`/`removeBudget` in app.js
  wired in `wireMain`. One CSS gotcha fixed: the bar is stacked (not in a flex
  row), so `.budget-bar` gives it explicit block/full width. Frontend only → no
  gate; render seam 78→**80**, python suite 449. Visual pass light+dark via
  harness (caught the collapsed-bar bug).

**BUDGETS FEATURE IS CODE-COMPLETE (inc 1–4).** Ready for ONE batched deploy that
ships `#010 --live` + the verbs + derivation + UI together: advance `main` to
rework, `deploy.sh origin/main` runs its dry-run gate (PASSES — money-neutral —
and prints the `#010` structural diff: `budgets` None→0 + `schema_version` 9→10,
eyeball against notes/010), applies `#010 --live`, restarts. First `--live`
migration since #009. Alternative if paused: nothing else substantial is open.

**Mobile UI fixes — DONE, NOT YET DEPLOYED (Aug 5, 2026)** (reported by Alta on an
iPhone 14 Pro; frontend-only, no gate). Three fixes, all in `static/`:
- **Ask tab zoomed in on open.** `.ask-bar input` was `font-size:15px`; iOS Safari
  auto-zooms a focused input under 16px, and the Ask tab auto-focuses its input on
  open (app.js `$("#ask-input").focus()`), so opening the tab zoomed the page.
  Bumped to `16px` (the iOS threshold) — the standard fix.
- **Add-expense calendar popped on open.** `openTxnDialog` did `showModal()`, which
  auto-focuses the first field (the date input), and iOS shows its date picker on
  focus — so tapping the ⊕ FAB opened the calendar immediately. Now it blurs the
  auto-focused element after `showModal()`; the user opens the picker by tapping
  the date field.
- **Date/amount overlap in the add dialog.** `.row2` is a `1fr 1fr` grid; a native
  date input's min-content (calendar icon + spinners) is wide and, with grid
  items' default `min-width:auto`, overflowed its column into the amount field on
  a phone. Added `.row2 > label, .row2 input { min-width: 0 }` so they shrink.
  All three visually verified at 375px in light+dark harnesses. render seam 80,
  suite 449. (Same picker-on-open pattern may affect other date-first dialogs
  (bill/pay/contrib) — not reported, the same one-line blur fixes them if wanted.)

**Declarative action parameters — SCOPED, not started (Aug 5, 2026).** Ontology
convergence #2, designed in `docs/ACTION-SCHEMA-DESIGN.md`. The problem: a write
action's parameter contract is hand-maintained in 3–4 places (e.g. `classify_
inflow`'s income-type vocabulary lives in `INCOME_TYPES` frozenset AND
`agent_write_tools`' `REAL_INCOME_TYPES` enum AND `ledger_mcp`'s Field-description
prose), so adding an item status / income type silently leaves the agent tools'
enums stale — nothing binds them. Design (decided with Alta): **full spec, write
verbs only** — a `PARAM_SPECS` registry in `actions.py` (enums *reference* the
existing constants, no copies) that GENERATES the Ask + MCP write-tool schemas,
extending the same shared-source pattern that already binds `agent_read_tools.
DESCRIPTIONS` across both doors. Structural shape only; semantic validation stays
in the verb. Consolidation, not new capability → **no schema/migration/gate**.
Build order: (1) `PARAM_SPECS` + byte-equal test vs today's schemas; (2)
`agent_write_tools` generates from it; (3) `ledger_mcp` consumes it + drift test
extended; (4–5 optional) verb-side first-pass validation (must preserve the
parity-pinned error strings) + generated CORE-DESIGN registry table.
- **Inc 1 done (Aug 5, 2026).** `PARAM_SPECS` + `param_schema(verb)` +
  `Param` dataclass in `actions.py` — the single source for the three agent-exposed
  write verbs' parameter schemas (`classify_inflow`, `add_item`, `set_item_status`).
  Enums reference NEW ordered vocabulary tuples (`REAL_INCOME_TYPE_ORDER`,
  `ITEM_KIND_ORDER`, `ITEM_STATUS_ORDER`) that the membership frozensets now
  DERIVE from (`INCOME_TYPES`/`ITEM_KINDS`/`ITEM_STATUSES` = `frozenset(order)`),
  so offered-choices ↔ validated-vocabulary can't drift, and the order (a
  presentation choice) stays human-controlled. **Nothing consumes PARAM_SPECS yet**
  (inc 2/3 do) → zero behavior change; the constant refactor is value-identical
  (full suite proves it). `tests/test_action_schema.py` (4): `param_schema(verb)`
  **byte-equal** to today's hand-written `agent_write_tools` `input_schema` (tooth
  verified — perturbing the hand-written schema fails it), enum-order ↔ frozenset
  membership bound, `REAL_INCOME_TYPE_ORDER` ↔ `agent_write_tools.REAL_INCOME_TYPES`
  bound (until inc 2). No schema/route/money change → no balance gate; suite
  449→**453** python + 80 render.

- **Inc 2 done (Aug 5, 2026).** `agent_write_tools` now GENERATES each tool's
  `input_schema` from `actions.param_schema(verb)` — the hand-written schema
  blocks + the `_obj` helper + the `REAL_INCOME_TYPES` copy are deleted (128→94
  lines). The served schemas are byte-identical to before (inc 1 pinned
  `param_schema` == the old hand-written; the ask-write/loop/route tests confirm
  end-to-end). The single-source is now real: the income-type/kind/status
  vocabulary lives ONLY in `actions.py`. `test_action_schema` updated (the
  byte-equal test became "tools consume PARAM_SPECS"; the income-binding test
  became an unclassified-excluded check). No schema/route/money change → no gate;
  suite **453** python + 80 render.

- **Inc 3 done (Aug 5, 2026).** The MCP door: `ledger_mcp`'s write tools carried
  the income vocabulary in prose twice (`classify_inflow`'s `income_type`,
  `propose_income_rule`'s `set_type` — "One of: paycheck, …"). FastMCP builds its
  schemas from the function signature (not a schema you can hand it), so rather
  than force a whole-`param_schema` consume, the actual drift risk — the
  VOCABULARY — is now sourced from `actions.REAL_INCOME_TYPE_ORDER` via Pydantic
  `Field(json_schema_extra={"enum": …})`, and the type-list is dropped from the
  prose. Bonus: the MCP schema now ENFORCES the enum (prose never did — the verb
  was the only guard). Drift test in `test_agent_read_tools` (parallel to the
  read-tier descriptions drift test) asserts both tools' generated income enums
  equal the shared constant. No money/schema/route change → no gate; suite
  453→**454**. **The three vocabulary copies (verb constant + Ask enum + MCP
  prose×2) are now one source in `actions.py`, across BOTH doors.** Honest limit:
  FastMCP's signature-introspection means the parameter STRUCTURE (names/
  descriptions) still lives in the MCP signatures — descriptions legitimately
  differ per door (as the read tier already does); only the drift-prone vocabulary
  is unified.

**Action-schema build order steps 1–3 are DONE — the vocabulary is single-sourced
across the verb, the Ask door, and the MCP door, drift-tested at every seam.**
Optional remaining: inc 4 (verb-side first-pass structural validation from
`PARAM_SPECS`, must preserve the parity-pinned error strings) + inc 5 (generate/
coherence-check the CORE-DESIGN action-registry table). Neither is needed for the
drift-prevention payoff, which is fully banked.

**Batched deploy of the whole `rework` stack — main advanced (Aug 6, 2026).**
`main` → `d100cac` (`--no-ff` merge, first parent = prior main `e5b50bb`, tree ==
rework): budgets (Tier C, migration #010), mobile UI fixes, action-schema inc 1–3.
Full gate PASS — enumerated #010 diff only (`budgets` None→0 + `schema_version`
9→10), balance/monthly unchanged to the cent. Deployed by Alta (`#010 --live`).

**HOTFIX (Aug 6, 2026) — Analytics tab was blank post-deploy** ("Can't find
variable: budgetStatusHTML"). Root cause: budgets inc 4 added `budgetStatusHTML`
to `render.js` + called it (bare name) in `renderAnalytics`, but never added it to
app.js's `const { … } = window.Render` destructuring — so it was undefined at
runtime and `renderAnalytics` threw, blanking the whole tab. The node seam missed
it (it calls `R.budgetStatusHTML` directly, not through app.js's import). Fixed by
adding it to the destructuring, AND added a **build guard** in `test_render.js`
that statically asserts every Render helper app.js calls by bare name is
destructured from `window.Render` (verified it bites — fails with the exact
missing name). Frontend-only, zero-gate; render seam 80→**81**.

**Aug 6, 2026 — post-Foundry pivot: Agents tab, Ask expansion, ontology inc 1,
and the FRESH-START RESET (all deployed the same day).**
- **Foundry-comparison exploration closed:** ontology visualized (artifact
  `e8ac34b5…` + a Claude Design atlas); verdict recorded — the grammar is
  complete, remaining Foundry imports are judged per-need, lineage/ACL stay
  refused. **Ontology manifest inc 1 shipped** (per
  `docs/ONTOLOGY-MANIFEST-DESIGN.md`): `ontology.py` `manifest()` +
  `GOVERNED_TABLES` relocated test→`actions.py` + coherence tests (incl. the
  registry↔code check that closes ACTION-SCHEMA step 5). **Inc 2 (`GET
  /api/ontology`) not built yet** — the manifest is code-only, no route.
- **Agents tab v1 + polish — DEPLOYED.** `agent_catalog.py` (7 subagents
  coherence-tested vs `.claude/agents/`, model read from each file, + Ask/MCP/
  sync/guardian service entries, plain-language GLOSSARY), `GET /api/agents`
  (login-gated, shared — owner-gating was built then deliberately removed),
  Garden tiles in collapsible `<details>` groups w/ counts, collapsible "What
  the labels mean" Key (per-pill hover tooltip added then removed — the Key is
  the one explanation surface). 8th tab + 🤖 Home pill; mobile 5-slot nav
  unchanged.
- **Ask chatbot expansion — DEPLOYED (Alta's scope: budget_status read, quick-win
  pantry writes, money line HELD).** `ledger_budget_status` joined the shared
  read registry + `ledger_mcp` (reads 18→19, MCP 24 tools);
  `ledger_archive_item` + `ledger_set_item_match` joined `agent_write_tools`
  (writes 3→5), schemas generated from new `PARAM_SPECS` entries; system prompt
  gives the bot broad pantry freedom (lookup-first) and budget answers.
  Settle/edit/delete/rules remain out of Ask.
- **reset_money — DEPLOYED + EXECUTED on the Pi (Aug 6, 2026).** The household's
  numbers had drifted from the real accounts, so the ledger restarted from zero
  (Alta's call: clear money, keep setup, fresh bank links). CLI-only verb
  (registered row first; NO route — unreachable from UI/MCP/Ask; confirm phrase
  `reset all money rows`; one transaction; one audit row w/ before-counts;
  keep-set proven byte-identical in tests; runbook `deploy/reset-money.md`).
  Live run cleared: 134 transactions, 170 splits, 83 links, 1 bill_payment,
  1 goal_contribution, 1 pending_action; structure intact (`setup_required:
  false` post-reset, app 200). Pre-reset backup `finance.db.bak-pre-reset-<ts>`
  on the Pi is the undo. **The ledger now fills FORWARD from fresh SimpleFIN
  connections** — history does not replay (~10-day lookback window per claim);
  early numbers are recent-only and partial by design. NEXT: Alta re-claims
  SimpleFIN per bank (runbook step 4) as they connect accounts.
  Deploys: `main` `88e6d18` (Agents) → `9df0000` (Ask expansion + tooltip
  removal) → `de02dc7` (reset verb), each `--no-ff`, tree == rework, GATE PASS
  zero-diff, no migration. Suite **480** python + **90** render.
- **reset_money RUN AGAIN (Aug 8, 2026).** Second fresh-start wipe via the same
  CLI verb + `deploy/reset-money.md` — the Aug-6 reset's fresh bank re-claim was
  never done (the Jul-26 `simplefin_access.url` claim kept pulling), so Alta
  redid it clean: **keep the current banks**, let the twice-daily sync timer
  refill the empty ledger. Rehearsed on a `/tmp` copy first, then live-cleared
  **77 transactions, 124 splits, 61 links, 2 income_rules hit_counts zeroed**
  (bill_payments/goal_contributions/pending_actions all 0); structure kept intact
  (2 members, 4 bills, 1 goal, 33 pantry items). Pre-reset archive
  `finance.db.bak-pre-reset-2026-08-08-095321` (VACUUM INTO) — also copied off-Pi
  to the Mac `~/Ledger-archives/` (prune-proof; the Aug-6 pre-reset backup
  archived there too). Banks refill from the Jul-26 claim on the next timer runs
  (~18:08 same day, then 06:30 daily). No deploy — an operational data reset, not
  a code change.

**Aug 6, 2026 — ops/backup/sync hardening batch (deployed `main` `b8fa7e0`).**
Post-reset operational work; all off-Pi tooling / read-frontend, no schema/verb/
money path, zero-diff gates.
- **Ops panel on the Agents tab** — read-only in-app views: Pi guardian health
  badge + report (`GET /api/ops/health` reads `ops-status.txt`), recent audit
  activity (`GET /api/ops/audit`), both `login_required`, shared. An on-demand
  "Sync now" button + `POST /api/ops/sync` + a `record_sync_run` verb were built
  then DELETED after the SimpleFIN research (below) — kept the two read views.
- **SimpleFIN reality check (web-verified):** the Bridge refreshes bank data
  only ~once/24h and expects ≤~24 `/accounts` req/day; exceeding DISABLES the
  token. So: (a) no on-demand sync button (redundant + footgun); (b) `simplefin_
  sync.py` gained a **min-interval budget guard** (`SYNC_MIN_INTERVAL_S`, default
  1800s; clean no-op skip; `--force` for setup; `.last-sync` stamp by the db,
  gitignored so it can't dirty the Pi tree); (c) sync is now **twice daily
  (06:30 + 18:00)** — catches the daily refresh whenever it lands, 2 of 24, far
  above the guard interval. Hourly was rejected (same snapshot 24×, sits on the
  token-disabling ceiling).
- **Nightly backup** (`NIGHTLY-BACKUP-DESIGN.md`): `deploy/nightly-backup.sh` +
  `pifinance-nightly-backup.{service,timer}` @ 03:00 — a SEPARATE pool
  (`finance.db.nightly-*`, keep-newest `NIGHTLY_KEEP_BACKUPS`=14) so deploy
  bursts can't evict data snapshots; integrity-gated prune, read-only vs the db.
  Guardian gained a nightly check block AND **retired its deploy-pool age check**
  (a non-signal once nightlies exist). `*.db.nightly-*` + `.last-sync` gitignored.
- **Operator cheatsheet** — `deploy/CHEATSHEET.md` (full reference) +
  `deploy/pi-welcome.sh` (curated SSH-login greeting, wired via `~/.bashrc`,
  self-updating from the repo).
- **Ontology manifest** stayed at inc 1 (code-only `manifest()`); `GET
  /api/ontology` (inc 2) still not built.
- Suite **484** python + **92** render. **Manual Pi steps still pending** (NOT
  done by `deploy.sh`): install the nightly-backup systemd units + re-install the
  changed sync timer (sed-copy + daemon-reload), and the one-time `~/.bashrc`
  greeting wiring. Then tomorrow: **golden-backup refresh** (July-26 copy is
  pre-reset — dangerous) + **reconnect banks** (`--claim` per bank, then
  `simplefin_sync.py --force`).

**Mobile nav redesign + Ask-tab keyboard fix — DONE + DEPLOYED (Aug 6–7,
2026).** Two mobile complaints from Alta, one frontend-only increment. (1) The
5-slot mobile bottom bar only reached Home/Activity/Goals/Ask + Add — the other
four tabs (Bills/Analytics/Pantry/Agents) were reachable ONLY via Home shortcut
pills, so from any non-Home page you couldn't get to them. Redesigned to a
**pinned bar + "More" sheet** (Alta's pick from three options; pinned tabs =
Home/Activity/Ask, also Alta's call): bar is now **🏡 Home · 📋 Activity · [＋] ·
💬 Ask · ☰ More**, and **More** opens a rounded Garden bottom sheet
(`<dialog id="dlg-more" class="sheet">` + `moreSheetHTML` in render.js) listing
**all 8 tabs** as a 4×2 tile grid — so every tab is reachable from every page.
The active tab is highlighted in the sheet, and the **More button itself lights
green** when the current tab lives inside the sheet ("you are here"). Dropped the
now-redundant Home shortcut pills (+ their dead `.home-links` CSS). `MORE_TABS`
is derived from `TABS`, so a future 9th tab shows up in the sheet automatically.
(2) The Ask tab auto-focused its input on every render, popping the iOS keyboard
and hiding the example-question chips on open — now it focuses **only once a
conversation exists** (keeps the keyboard up for follow-ups) and NOT on the empty
tab. Frontend only — no schema/verb/derivation/route/money path → **no balance
gate**; render seam 92→**94** (moreSheetHTML: tile-per-tab + single active
highlight + no-false-highlight), python suite 484 green. Visually verified in the
in-app Browser (worked this session) via a throwaway harness rendering the REAL
`render.js` + `style.css` at 375px: bar layout, sheet open/close, tile→tab
switch, and the More "you are here" highlight all confirmed in **light AND dark**.
Committed `rework` `c7b19da`; deployed via `main` `544f7bc` (`--no-ff` merge,
first parent = prior main `b8fa7e0`, tree == rework). **DEPLOYED to the Pi (Aug 7,
2026)** — `deploy/deploy.sh origin/main b8fa7e0` → **GATE PASS zero-diff, no
migration** (schema stays v10), `pifinance` + `ledger-mcp` restarted; rollback
backup `finance.db.bak-2026-08-07-001329`. Verified live over the tailnet: new
nav (`moreSheetHTML`) served, dead `home-link` code gone, cache-busting stamping
the fresh `render.js?v=…`. Per-device hard refresh picks it up.

**Pi deploy footgun hit + fixed this deploy (Aug 7, 2026) — READ before the next
Pi deploy.** The Pi's git model: deploys run `deploy/deploy.sh origin/main`, whose
`git checkout origin/main` leaves **HEAD detached** at the deployed commit; the
Pi's local **`main` branch is NOT advanced by deploys**. The merge commit
`544f7bc` itself was made **correctly, on the Mac** (Alta ran it there — that's
why its first parent is `b8fa7e0` and its tree == rework; the Pi's stale
`main`@`e8f27d6` could never have produced that topology). The damage came from
running the **same** Mac-side merge command (`git checkout main && git merge
--no-ff rework && git push … && git checkout rework`) a **second time on the Pi**
— in a separate chat that lacked this Mac-vs-Pi context. On the Pi its `git merge`
step did nothing useful (stale `main`), but its leading `git checkout main`
reverted the whole working tree to the Pi's stale local `main` — which was
pinned all the way back at **`e8f27d6` (schema v3, July)** — so on-disk `app.py`
became v3 (`REQUIRED_SCHEMA_VERSION=3`), `deploy.sh` vanished (didn't exist at
v3), and the app kept serving only because gunicorn still held the v10 code in
memory. **Latent outage:** any `systemctl restart`/reboot would have loaded v3
code, which hard-rejects the v10 DB (`require_current_schema` wants history
`[1,2,3]`, DB is `[1..10]`) → workers die. `finance.db` was never at risk (it's
gitignored, untouched by any checkout). Recovery (all Pi-side): (1) `git checkout
origin/main` — restore disk to v10, **no restart, zero downtime**; (2)
`deploy/deploy.sh origin/main b8fa7e0` — the explicit old-ref `b8fa7e0` is what
made the gate compare v10-vs-v10 (real frontend diff) instead of the v3-vs-v10
mismatch a bare `deploy.sh origin/main` would have hit; (3) `git branch -f main
origin/main` — **heal the stale local `main`** so a future `git checkout main`
can't revert to v3 again (now done — local `main` == `origin/main`). **Lessons:**
Mac-side git (merge/push to `main`) and Pi-side git (`deploy.sh`) are separate —
LABEL which machine each command is for; never run the merge command on the Pi.
When a Pi deploy's gate would compare against the wrong baseline, pass the
actually-deployed commit as `deploy.sh origin/main <old-ref>`. Cross-session
detail: memory [[ledger-workflow]].

**REDVAULT security squad + team codenames — DONE, NOT DEPLOYED (Aug 7, 2026).**
Seven new role-scoped subagents in `.claude/agents/` forming an authorized,
defensive pen-test → verify → patch → re-test pipeline over the household's OWN
Ledger stack (concept artifact `fbc269c3-03c3-4298-b6f3-402653230ac3`):
`ledger-scout` (SCOUT · recon/scope-marshal, read-only), `ledger-picklock`
(PICKLOCK · auth/session, dev copy), `ledger-mirage` (MIRAGE · injection +
prompt-injection of the Ask/MCP tool boundary, dev copy), `ledger-keyring`
(KEYRING · access-control/IDOR + two-phase-write replay, dev copy),
`ledger-blackout` (BLACKOUT · infra/secrets/exposure, recommend-only on the Pi
like `ledger-ops`), `ledger-patchwright` (PATCHWRIGHT · fix author — edits `rework`
+ a regression test proven to fail-first, stops before commit like
`ledger-maintenance`), `ledger-tribunal` (TRIBUNAL · verifier/purple-lead —
adversarially confirms findings, runs the closed loop where the original finder
re-attacks the patch, hands Alta the go/no-go). All bounded by
`docs/OPERATING-CHARTER.md`: own assets only, `dev.db` copies never `finance.db`,
recommend-only on the live Pi, every fix clears the balance gate, no agent deploys.
Tools scoped per role (only PATCHWRIGHT gets Edit/Write; MIRAGE/BLACKOUT get
WebSearch/WebFetch). Registered in `agent_catalog.py` (SUBAGENTS 7→14, new
`redvault` group, +1 glossary label `dev copy`) so the coherence test
(`test_subagents_match_agent_files`) stays green, and the standing seven each got a
tactical codename too (ORACLE/WARDEN/QUILL/KEEPER/GATEKEEPER/PULSE/BEACON) in both
the catalog display name and their file. Tooling/frontend only — no schema/verb/
derivation/money path → **no balance gate**; suite 484 python + 94 render green.
The in-app Agents tab now shows the REDVAULT group + codenames once deployed.

**CODE REVIEW + REMEDIATION — every P0 and P1 shipped (Aug 7, 2026).** A
three-pass adversarial review of `rework` (security / architecture-quality /
test-quality subagents), written up in `docs/CODE-REVIEW-2026-08-07.md` (findings,
failure scenarios, fixes, live remediation-status blocks). Every finding verified
against the real code before landing; every regression-critical guard watched to
FAIL on the old code first. Suite 484 → **499 python + 96 render**. Shipped across
three gated deploys — `main` `bda68a3` → `346b838` → `3de39fc`, each `--no-ff`,
first parent = prior main, tree == rework, **GATE PASS zero-diff, no migration**.
- **P0-1 stored XSS — FIXED + LIVE.** `static/render.js` `esc()` escaped only
  `&<>`, so a `"`-bearing item name / budget category broke out of the aria-label
  attributes into a live event handler (items/categories are household-shared →
  one member's payload runs in the other's privileged session; same-origin fetch
  could mint a `read,write` token). `esc()` now escapes both quote forms; unit +
  attribute-breakout regression, both proven to fail on the old code.
- **P0-2 unauthenticated MCP port — CLOSED (Tailscale ACL).** `ledger_mcp` ran
  with NO inbound auth (probed live: `100.108.237.13:8765` answers
  unauthenticated), so any tailnet peer — incl. Charlee's device — could drive all
  24 tools + both halves of the two-phase write tier under the Pi's `read,write`
  token. Closed with a tailnet ACL (grants format, `deploy/mcp-tailnet-acl.md`):
  `altamashmomin@github → *:*` (Alta's devices full), everyone else →
  `100.108.237.13:8080` ONLY, so `:8765` is Alta-only. Built-in `tests` block
  makes the deny provable — a clean save == the "Charlee can't reach :8765" test
  passed. NOTE: Charlee is a Tailscale ADMIN (kept — Alta's call, useful for phone
  support); the port is closed to her *device* regardless of role (network access
  is grant-governed, not role-governed), so the posture holds — her *account*
  could edit the policy, an accepted trust decision.
- **P0-3 LAN exposure — CLOSED (BIND_HOST + dual-bind).** gunicorn bound `0.0.0.0`
  (tracked `pifinance.service`), exposing a plaintext-http login on the home LAN.
  Introduced `BIND_HOST`; the Pi's `.env` sets the tailnet IP. **Same-day
  follow-up bug + fix:** binding ONLY the tailnet IP broke Pi-local clients —
  `ledger_mcp` reaches Flask over `LEDGER_API_BASE=http://127.0.0.1:8080` and
  `deploy.sh`'s health check probes loopback; both went dark (silent since the
  P0-3 step — the deploy WARNING surfaced it). The unit now ALWAYS binds loopback
  PLUS the optional `BIND_HOST` interface (`ExecStart=/bin/sh -c` with
  `${BIND_HOST:+…}`, `$$`-escaped so the shell does the conditional); LAN still
  never bound. Verified on the Pi: two listeners `127.0.0.1:8080` +
  `100.108.237.13:8080`, no `0.0.0.0`; loopback + tailnet both 200; `ledger-mcp
  active`. `After=tailscaled.service` added so the tailnet-IP bind survives a
  reboot. **Lesson: a service binding a specific non-loopback IP must ALSO bind
  loopback, or Pi-local siblings + the deploy health check break** [[ledger-ops-layer]].
- **P1 — all correctness findings FIXED + LIVE.** Live bearer-token 500 in
  `pay_bill`/`contribute` (`session["user_id"]` → `g.auth["user_id"]`, + bearer
  tests); `finance.db` guards made case-insensitive + symlink-resolving
  (`basename(realpath).lower()` in `seed_db`/`seed_income`/`migrate`/`gate`);
  `WRITE_RE` widened (INSERT OR REPLACE/IGNORE, REPLACE INTO, DROP/ALTER TABLE) +
  full-text scan; CSP + `nosniff` + Referrer-Policy via `after_request`; a JSON
  `errorhandler(Exception)` so a backend 500 can't blank a tab; login
  timing-oracle closed (dummy-hash) and the login route finally tested; **rate
  limiting** (in-process fixed-window: `/api/login` 10 fails/15min reset-on-
  success, `/api/ask` 30/hr/user → 429; per-worker with 4 workers, accepted for a
  two-person home app); the **derivation tripwire made non-vacuous** (fixture now
  seeds `items` + a matching in-window shopping-category probe → removing the
  `direction='out'` filters trips **1→8** functions under mutation; the "tripwire-
  covered" overclaim corrected at its definitional point in Conventions); the
  **balance gate** gained optional `by_category`/`income` snapshot sections
  (catches a category reassignment / income misclassification the old net-only
  snapshot missed; v1.0-baseline path preserved via compare-only-when-both-have-
  it); the **txn-list N+1** killed (`actions.prefetch_payer_shares` → `/api/
  transactions`, `/api/activity`, dashboard-recent issue ONE splits query, was up
  to ~502; byte-parity held); the **render build-guard** given the inverse
  direction (resolves every bare call in `app.js` → catches a call to a name that
  exists nowhere, the real blank-tab outage class); **#7 prompt-injection
  hardening** (Ask system prompt leads with an untrusted-data rule, every tool
  result labeled `[untrusted tool data …]` in the loop, refund tagging requires
  explicit user say-so since it's the one Ask write that moves a spend total).
- **Capacity:** service unit → `--workers 4 --timeout 120` (Pi 5 has 4 cores;
  `/api/ask` holds a worker for the whole model loop).
- **Deploy footgun (again):** the propagation race bit the FIRST deploy attempt —
  its internal `git fetch` grabbed the prior `main`, gated old-vs-old (GATE PASS
  but shipped nothing, HEAD stuck at `544f7bc`). Fixed by fetching to confirm
  `origin/main` propagated, then `deploy.sh origin/main <currently-deployed-ref>`
  with the explicit old-ref so the gate compares the right baseline [[ledger-workflow]].
- **#16 perf sub-path 1 — DONE + DEPLOYED (Aug 7, `main` `e699444`).** The pantry
  N+1: `/api/inventory`'s five staple-looping derivations (`restock_suggestions`,
  `restock_forecast`, `unmatched_staples`, `stale_shopping_items`, `staple_spend`)
  each did one `instr()` table scan per staple (~150 with 30 staples). Now they
  share one `_purchase_index(db)` scan (all outflows, pre-sorted) that
  `_matching_purchases` filters in Python when passed `index=`; the per-item SQL
  path stays for lone calls. Byte-identical (parity test index==SQL, balance GATE
  PASS 42 values zero-diff, measured 125→5 scans). Suite 500 python + 96 render.
- **#16 perf sub-path 2 — DELIBERATELY SKIPPED (Alta's call, Aug 7).**
  `_monthly_series`'s per-month `spending_summary` (income/category trends). On the
  occasional analytics tab it saves ~10 fast queries but a clean fix touches three
  MONEY derivations (`income_summary`/`income_trend`/`category_trend`) with real
  parity risk — cost/benefit doesn't justify it. NOT a gap; a decision.
  **The Aug-7 code review is now fully closed** — every P0, every P1, and the one
  #16 sub-path worth doing, all shipped. Nothing outstanding from it.

**iOS add-expense dialog fix + user-set pantry restock cadence — DONE + DEPLOYED
(Aug 7, 2026).** Two aesthetics/UX items Alta reported from an iPhone, built as
two separate commits on `rework`, shipped together in one batched deploy.
**Deployed via `main` `faccf9d`** (`--no-ff` merge, first parent = prior main
`c1a5439`, tree byte-identical to rework; fast-forward push). `deploy.sh
origin/main` on the Pi (baseline defaulted to the deployed HEAD `e699444` — a
v10 commit; `origin/main`'s earlier `c1a5439` was a docs-only merge the Pi had
never deployed, so nothing was skipped) → **GATE PASS**, enumerated `#011` diff
only (`schema_version` 10→11; balance + every monthly total unchanged to the
cent), `#011` applied `--live`, `pifinance` + `ledger-mcp` restarted clean,
`/api/status` OK. Rollback backup `finance.db.bak-2026-08-07-194546` (retention
prune kept newest 10). Per-device hard-refresh picks up the frontend. First
`--live` migration since #010.
- **iOS date/amount overlap (`586360d`, frontend-only, no gate).** In the
  add-expense dialog the Date and Amount fields overlapped on iOS Safari. Root
  cause: iOS renders `input[type=date]` with its native control, which keeps an
  intrinsic content width and IGNORES `width:100%` inside the `.row2` 1fr grid
  column, so the date field overflowed into amount. The Aug-5 `min-width:0` fix
  only helps standard browsers (Chromium at 375px was already clean, confirmed
  in a harness) — iOS needed `-webkit-appearance:none` to honor the width/box
  model. Scoped to the mobile layout (`@media (max-width: 719.98px)`, below the
  720px desktop breakpoint) so desktop keeps its native calendar-picker button.
  Covers every date dialog (bill/goal share `.row2`). render seam 97.
- **#011 — user-set restock cadence (`168c38f`, gated migration).** Answers
  Alta's "I don't understand where the pantry gets its intervals from": today
  they're purely INFERRED (`restock_forecast` = median gap between bank-feed
  matched purchases, ≥3 needed) — invisible and sparse (merchant-not-product).
  Now a person can SET one. Migration #011 adds `items.restock_interval_days`
  (nullable; NULL = infer, prior behavior) + `items.last_stocked_at` (the anchor
  the manual cadence counts from — Alta's chosen anchor: "last time marked
  stocked"; `add_item`/`set_item_status` write it on a stock event). New verb
  `set_item_interval` (staple-only, 1..365 or None-to-clear, audited, UI-only —
  not exposed to Ask/MCP this increment); `restock_forecast` gains a MANUAL
  branch (`predicted = last_stocked_at + N`, no purchase history needed) beside
  the CADENCE branch, each row carrying `interval_source`. Pantry UI: a per-
  staple ⏰ "remind every N days" editor + hint line, and the "Coming up" card
  now attributes the number — "(you set this)" vs "(from your purchases)". Still
  clock-free (anchor+interval from stored data) → tripwire covers it, no
  exemption; never touches money. **Enumerated-diff balance GATE PASS** (`586360d`
  → `168c38f`, seeded v10 db: only `schema_version` 10→11, balance + every
  monthly total unchanged to the cent; notes/011). Suite 500→**510** python + 96→
  **97** render. **Deploy: this is the first `--live` migration since #010** —
  advance `main` to rework, `deploy.sh origin/main` runs its dry-run gate (prints
  the #011 structural diff to eyeball vs notes/011), applies `#011 --live`,
  restarts. Per-device hard-refresh picks up the frontend.

**Ask-tab chat cadence for Charlee — DONE + DEPLOYED (Aug 7, 2026).** Deployed via
`main` `873a78d` (`--no-ff` merge, first parent = prior main `faccf9d`, tree
byte-identical to rework; merged in an isolated worktree to avoid disturbing
Alta's uncommitted `/trace` WIP in the working dir). `deploy.sh origin/main` on
the Pi → **GATE PASS, zero diff** (no migration — schema stays v11 — no money
moved), `pifinance` + `ledger-mcp` restarted clean, `/api/status` OK. Rollback
backup `finance.db.bak-2026-08-07-212724`. No per-device refresh (backend +
system-prompt only). The
follow-on to #011: let Charlee set a restock cadence by *chatting* ("remind me to
restock coffee every two weeks"), not just via the ⏰ editor. Scoped to her door
only (Ask), like the other pantry writes — the MCP write tier (Alta's door) for
this stays a later increment if ever wanted. No new verb/route/schema: it bottoms
out in the same `set_item_interval` verb via `PUT /api/inventory/<id>` the SPA
uses (one write path, `ui:<name>`, logged, reversible). Changes: a `PARAM_SPECS`
entry for `set_item_interval` (item_id + days, generated schema — the verb was
UI-only at #011); `ledger_set_item_interval` in `agent_write_tools` (writes 5→6,
so the Ask loop offers 19 read + **6** write = 25 tools); Ask system prompt gains
the cadence capability + example. `test_ask_write` proves the tool flips
`restock_interval_days` through the route as `ui:avery` and that an out-of-range
value (9999) is caught by the verb (not written) and recoverable; `test_action_schema`'s
VERB_TOOL map + the tool-count assertions updated. Pure client of the already-gated
inventory route → **no balance gate**; suite 510→**512** python + 97 render.
**Deploy is a plain frontend/agent path** (no migration, schema stays v11):
advance `main` to rework, `deploy.sh origin/main <deployed-ref>`, GATE PASS
zero-diff, `ledger-mcp` restarts (no new MCP tool, but the restart is harmless).
Prereq already met: `ANTHROPIC_API_KEY` on the Pi (rotated Aug 18, 2026;
expires 2026-09-17). No
per-device refresh needed for this one (backend + prompt only — the ⏰ editor UI
already shipped with #011).

**`/trace` — the architecture Trace Web — DONE + DEPLOYED (Aug 7, 2026).** A
static, self-contained interactive map of the ontology served at `/trace`
(callers → verbs → objects → derivations → doors), click-to-isolate any node's
full read/write path. Ungated like the rest of the frontend (carries no
household data, only the code's shape); its edge logic is a same-origin script,
so the strict `script-src 'self'` CSP holds; the shell version-stamps the script
and injects the live schema version. **Self-verifying**: `tests/test_trace_web_data.py`
parses the map's data and pins it to the source at BOTH levels — node membership
(verbs↔`ontology.manifest()`, objects↔`GOVERNED_TABLES`, derivations↔`derivations.py`)
AND the wiring (every verb→object write proven in actions.py, every
object→derivation read proven in derivations.py, the doors↔`manifest.doors`), so
it can't silently drift from the code. Building the edge guard surfaced + fixed
two real edges the hand-drawn map had missed (`record_transaction`→`income_rules`
hit_count bump; `confirm_action`→`transactions`+`income_rules` via
`_apply_single_rule`) and a stale door count. Every guard verified to bite. The
map reconciled to current source (29 verbs incl. `set_item_interval`/`reset_money`,
the latter on a distinct `CLI · maintenance` caller — the one write path bypassing
every door; footer counts computed in-page). Frontend + one ungated read route —
no schema/verb/derivation/money path, no balance gate; suite **526** python + 97
render. Deployed via `main` `f3d086f` (`--no-ff` merge, first parent = prior main
`873a78d`, tree == rework, merged in an isolated worktree to avoid disturbing the
then-uncommitted WIP; local `main` synced to `origin/main` afterward). `deploy.sh
origin/main` → **GATE PASS zero-diff, no migration** (schema stays v11),
`pifinance` + `ledger-mcp` restarted, `/api/status` OK; rollback backup
`finance.db.bak-2026-08-07-223107`. **Live at `http://raspberrypi:8080/trace`**
over the tailnet (session-gated as of Aug 8, 2026 — see the code-review fix
below; originally shipped ungated). **Discoverable from the Agents tab (Aug 8, 2026):** a Garden `.trace-link` card
at the top of the Agents tab (`agentsHTML`) links to `/trace`, opening in a new
tab so the SPA keeps its place (the map page has no back). Frontend only, render
seam 97→98, no gate; deployed via `main` `243e315` (`--no-ff`, first parent =
prior main `f3d086f`, tree == rework) → GATE PASS zero-diff, `/api/status` OK.
One-time per-device hard refresh to pick up `render.js`/`style.css`.
Remaining optional future (#3, not built):
data-drive the map from a live `GET /api/ontology` so it needs no guard at all —
a separate feature that needs that endpoint built first (ontology-manifest inc 2).

**Agent roster pruned 14 → 6 (Aug 8, 2026), after a full codebase review.** The
comprehensive review (six parallel domain reviewers + a security re-audit; PDF
delivered to Alta) found the roster ~3× over-scaled for a two-person app — the
Operating Charter governed only 7 of 14, and the two "manager" roles
(chief-of-staff, tribunal) structurally can't supervise (an agent can't spawn an
agent). Kept the lean set: `ledger-analyst`, `ledger-release`,
`ledger-health-sweep`, `ledger-maintenance` (now also authors backend/security
fixes — `patchwright` folded in), `ledger-ops`, and one red-teamer `ledger-mirage`
(the injection/agent boundary is the newest, least-covered surface). Deleted 8:
`security` (routine checks fold into health-sweep; deep audits on-demand),
`chief-of-staff`, and the six other REDVAULT agents (`scout`/`picklock`/`keyring`/
`blackout`/`patchwright`/`tribunal`) — a full pentest squad is now spun up
on-demand, not kept standing. Also dropped the codename ceremony (plain role names).
`agent_catalog.py` SUBAGENTS/GROUPS updated in the same change (the `redvault`
group became `security`), `test_agents.py`'s model assertion repointed off the
deleted `ledger-security`, and cross-references in the kept files + the Charter's
separation-of-duties table reconciled. Frontend/tooling only — no schema/verb/
derivation/money path → **no balance gate**; suite 526 python + 98 render green.
Committed `rework` `6db9273`; **DEPLOYED to the Pi (Aug 8, 2026)** via `main`
`a57ff79` (`--no-ff` merge, first parent = prior main `243e315`, second parent =
`6db9273`, tree byte-identical to rework; fast-forward push — the Mac-side merge was
run on the Mac, not the Pi). `deploy/deploy.sh origin/main 243e315` → **GATE PASS,
zero diff, no migration** (schema stays v11), `pifinance` + `ledger-mcp` restarted
clean, `/api/status` 200. Rollback backup `finance.db.bak-2026-08-08-133350`
(retention pruned to newest 10). The in-app Agents tab now shows 6 (one-time
per-device hard refresh to pick up the roster).
**member_breakdown cent bug — FIXED + DEPLOYED (Aug 8, 2026).** The first
code-review finding actioned. The Analytics per-member paid/owed/net card rounded
EVERY member's share independently, so a shared expense that didn't divide to whole
cents (a 101¢ 50/50 split) leaked the residual into the payer's net — per-member
nets summed to ±1 not 0, disagreeing with `compute_balance` by a cent. (The core
who-owes-whom balance was always correct; `compute_balance` already rounded only the
non-payer share.) Fix mirrors `compute_balance`: within each transaction round only
the non-payer shares and let the PAYER absorb the residual, so per-txn shares sum to
the whole. Regression tests (101¢ + 103¢, both rounding parities) proven to FAIL on
the old code first, pinning conservation AND agreement-with-balance. Read-time
derivation only — `member_breakdown` is NOT in the gate's snapshot and no gated
function changed → **zero-diff balance gate PASS** (36 values, seeded dev.db,
`a57ff79`→`rework`). Suite 526→**528** python + 98 render. Committed `rework`
`104b074`, **DEPLOYED** via `main` `73e963f` (`--no-ff` merge, first parent = prior
main `a57ff79`, tree == rework), `deploy.sh origin/main a57ff79` → GATE PASS
zero-diff, no migration (schema stays v11); `pifinance` + `ledger-mcp` restarted,
`/api/status` 200. Rollback backup `finance.db.bak-2026-08-08-224638`.
**`/trace` auth — FIXED + DEPLOYED (Aug 9, 2026).** Code-review finding
P3-1: `/trace` served the full internal data model (every verb, table, derivation,
door, two-phase target) with no auth. Gating the HTML route alone was insufficient —
the model actually lives in `static/trace-web.js`, static-served at the root
(`static_url_path=""`), so it was directly fetchable. Fix is a single
`_gate_trace_web` `before_request` hook covering BOTH `/trace` and `/trace-web.*`:
session-only (the map is a human page; bearer/MCP clients read the model through the
tools, never this page), redirecting an unauthenticated browser to the SPA login
`/`. The Agents-tab link still works — a logged-in browser carries the session
cookie to the new tab. Regression test proven to FAIL first (gate neutralized →
`302 != 200`): unauthenticated `/trace` AND `/trace-web.js` both redirect and leak
neither `confirm_action` nor `buildEdges`; existing trace tests now authenticate via
`session_transaction`. Route/auth change only — no schema, verb, derivation, or money
path → **no balance gate** (like the cache-busting / mobile-nav frontend increments).
Suite 528→**529** python + 98 render. Changed `app.py` (+ `redirect` import) and
`tests/test_trace_route.py`. **DEPLOYED** via `main` `fd15244` (`--no-ff` merge, first
parent = prior main `73e963f`, tree == rework), `deploy.sh origin/main 73e963f` →
**GATE PASS zero-diff, no migration** (schema stays v11); `pifinance` + `ledger-mcp`
restarted, `/api/status` OK. Rollback backup `finance.db.bak-2026-08-09-084502`.
**Deploy + MCP P1 hardening — DONE + DEPLOYED (Aug 9, 2026).**
The two code-review P1s, in two increments; tooling/deploy/MCP-server only — no
app/schema/derivation/money path, so **no balance gate**. Suite 529→**530** + 98 render.
DEPLOYED via `main` `c5989e2` (`--no-ff` merge, first parent = prior main `fd15244`,
tree == rework), `deploy.sh origin/main fd15244` → **GATE PASS zero-diff, no
migration** (schema stays v11); `pifinance` + `ledger-mcp` restarted, `/api/status`
OK. Rollback backup `finance.db.bak-2026-08-09-210811`. Alta added
`LEDGER_MCP_ENABLE_WRITES=1` to the Pi `.env` before the deploy, and the MCP log
confirmed `write tier ENABLED` on restart (write tier preserved). This deploy ran
the OLD deploy.sh (self-replace quirk, as expected — the no-op-guard/heal/fatal-smoke
lines were absent from the output); the hardened deploy.sh takes effect next deploy.
**Still pending (Alta's, off-repo): verify the tailnet ACL from a NON-owner device**
— the Pi-local `curl :8765` returns a healthy MCP response but does NOT test the ACL;
from Charlee's phone the port should fail to connect (deploy/mcp-tailnet-acl.md).
- **deploy.sh footgun (P1-B).** `deploy.sh` did `git fetch` then a bare `git checkout`,
  never advancing local `main`, so both spellings could ship stale code (bare `main` =
  stale local branch → false GATE PASS; `origin/main` = detached HEAD leaving local
  `main` stale → the schema-v3 revert trap), and a failed post-apply smoke check only
  WARNed and exited 0 (masking a crash-loop till the 07:00 guardian). Fixes, all
  preserving the backup/gate/rollback flow: (1) a **no-op/propagation-race guard** —
  after fetch, if the resolved target SHA == the currently-deployed SHA, die instead of
  "deploying" the running code under a misleading PASS; (2) **heal the local branch** to
  the deployed commit on success, so a later `git checkout main` can't revert to stale
  code; (3) the **smoke check is now FATAL** — prints the rollback and exits non-zero,
  with a 15s startup retry loop. `pi-deploy.md` reconciled to the canonical
  `origin/main <deployed-sha>` (was a stale `deploy.sh main` on `/home/pi`). Git logic
  unit-tested off-Pi in a scratch repo; `bash -n` clean. **Quirk:** deploy.sh
  self-replaces mid-run, so these take effect on the deploy AFTER the one that ships them.
- **MCP write tier had no inbound auth (P1-A).** `ledger_mcp` ran the streamable-HTTP
  transport with no verifier — the only boundary was the out-of-repo tailnet ACL, and a
  `read,write` token meant any tailnet peer reaching `:8765` could drive writes. Added a
  **safe-by-default opt-in**: `_writes_enabled()` gates the single write choke point
  `api_write`, so **every MCP write is refused unless `LEDGER_MCP_ENABLE_WRITES` is set on
  the server** — a reachable port or a leaked token is no longer enough to change data
  (reads unaffected; this is MCP-door only — Charlee's Ask writes go through the session,
  untouched). Plus a **loud startup warning** when bound beyond loopback (no inbound auth
  → the tailnet ACL is the boundary) and a write-mode log line. `test_ledger_mcp_write`
  proves a `read,write` token is STILL refused with the flag unset (nothing written);
  `.env.example` + `deploy/mcp-write-tier.md` document the flag and the ACL-verify step.
  **This is defense-in-depth, not full closure**: the primary control is still the tailnet
  ACL (Alta's to verify live), and per-client inbound auth would need a bigger FastMCP
  change. **⚠ Operational step on deploy: Alta must add `LEDGER_MCP_ENABLE_WRITES=1` to the
  Pi `.env` (beside the restart) or the MCP write tier goes read-only.** Deploy is a plain
  frontend/tooling path (no migration); deploy.sh's own change lands a deploy later (the
  self-replace quirk). Remaining review findings (CLAUDE.md/test-infra bloat) — now
  actioned, see below.

**Repo-hygiene bloat cleanups — DONE on `rework` (Aug 9, 2026).** The last two
code-review findings (both P1-maintainability, no code/money path — no gate). Two
increments:
- **CLAUDE.md split (`eb9f6d1`).** CLAUDE.md was 2171 lines / 145 KB, ~95% an
  append-only journal loaded into context every session (~36 KB) while the
  load-bearing rules are <120 lines. Moved the "Current position in the sequence"
  journal body to **this file, `docs/PROGRESS-LOG.md`** (history preserved in git),
  leaving CLAUDE.md at 136 lines: the hard rules, per-increment loop, balance gate, a
  compact current-state pointer, and the conventions. New increment records append
  here now, not to CLAUDE.md.
- **Shared cached test fixture (`7ee09b2`).** Every test method's `setUp` shelled out
  to `seed_db.py` + `migrate.py` — ~1,000 subprocess spawns across the suite, most of
  its wall time. New `tests/_seedbase.py` builds each distinct `(seed, months, as_of)`
  template ONCE per process and file-copies it per test (byte-identical to a fresh
  build — fixtures are deterministic — so every test sees the same data on its own
  private copy). Converted 55 files via a one-shot transform verified by the full
  suite; left the 7 income files (they lean on `seed_income.py`'s own arg defaults,
  which don't map onto a shared key) and 4 bespoke-helper files untouched. Suite
  unchanged at **530 green**; **runtime ~64s → ~32s**. Dropped the now-unused
  `import subprocess` from the converted files. **All code-review findings are now
  closed** (the two deploy/MCP P1s' one remaining item is Alta's off-repo ACL check).

**`GET /api/ontology` + data-driven Trace Web — DONE on `rework` (Aug 10, 2026,
`f757174`).** The Trace Web's optional #3 (from the Aug-8 build) and
ONTOLOGY-MANIFEST-DESIGN's increment 2, together: the manifest becomes the map's
single source. `/trace` now fetches `/api/ontology` at load and draws whatever it
reports, so the map's facts CANNOT drift from the code — the old hand-kept edge
tables in `trace-web.js` and their sync guards are obsolete by construction. Only
presentation hints remain in the script (visual grouping, preferred ordering,
display labels, phase/sink styling, and the one FK-cascade edge — `delete_goal` →
`goal_contributions` — that SQLite enforces rather than code; a hint that goes
stale fails `test_trace_web_data`, now repurposed as the hints guard, incl. a DDL
check that the FK is still real).
- **`ontology.py` grew the edge-level facts**, each derived from source:
  `actions[].writes_direct` (a verb's OWN footprint — body + private helpers,
  stopping at other verbs; `writes` stays the full closure), `functions[].reads`
  (FROM/JOIN closure through derivations' helpers), `actions[].cascades`
  (verb→verb dispatch), and `callers` (ui/sync/mcp/ask/cli — the agent doors
  derived by walking their HTTP calls through app.py's route table; `cli` =
  verbs reachable from no surface, i.e. `reset_money`).
- **Two real derivation bugs found & fixed while building it**: (1) docstring
  prose registered as calls — `create_income_rule` was being charged with
  `confirm_action`'s writes off the prose mention "…propose_action/confirm_action
  (the MCP write tier)"; fixed with AST call detection over docstring-stripped
  source, applied everywhere incl. `_two_phase_targets`. (2) Paren-less verb
  references were missed — `actions.contribute_to_goal if cents > 0 else
  actions.withdraw_from_goal` — fixed with a reference (not call) scan for
  routes. Plus `reset_money` is now charged with `RESET_TABLES` (its f-string
  DELETE loop is invisible to the text scan; the constant itself is importable
  source, so the fact stays derived). `transactions.written_by` now honestly
  includes `reset_money`.
- **`/api/ontology` is `login_required`** — the code's shape is reconnaissance
  surface (CODE-REVIEW-2026-08-08 #P3-1); this is the API-shaped equivalent of
  `/trace`'s session gate (401 JSON; bearer read qualifies like every /api GET).
- The map's idle readout is now fully computed (widest write surface, "never
  read by a derivation" — which correctly surfaces links & income_rules beside
  the three sinks — and "no write verb: members"). Provenance line reads "Live
  from /api/ontology — 29 verbs · 14 tables · 23 derivations · schema v11".
  Verified visually via a fetch-stubbed harness fed the real manifest: 74 nodes ·
  233 edges (4 more honest edges than the hand map), CLI trace isolates only
  reset_money, confirm_action shows own-writes + phase + cascades.
- Manifest edge pins in `test_ontology` were chosen to bite on the exact bugs
  above; `test_trace_route` covers the endpoint, its gate, and the fetch wiring.
  Backend read route + frontend — no schema/verb/derivation/money path, **no
  balance gate**. Suite **536** python + **98** render. **DEPLOYED** via `main` `a6adc03` (`--no-ff` merge, first parent = prior main; merged in an isolated worktree, local `main` synced) → GATE PASS zero-diff, no migration; `pifinance` + `ledger-mcp` restarted, `/api/status` OK, and `GET /api/ontology` verified **401 unauthenticated** (the gate holds). `deploy.sh` reported an older `old ref` (`c5989e2`) and fired its **local-branch heal** — the Pi's local `main` had drifted behind the session's detached-checkout deploys; the safeguard snapped it back to `a6adc03`. Gate still valid (both sides v11, no migration). Rollback backup `finance.db.bak-2026-08-10-172646`. Hard-refresh the `/trace` tab to pick up the new script.

**ANTHROPIC_API_KEY rotated (Aug 18, 2026).** The Pi's Ask-tab key (set
Jul 31, expiring ~Aug 30) was replaced on schedule: new key minted in the
Anthropic Console (billing/credits carried over), `.env` updated
(`ANTHROPIC_API_KEY` + `ASK_KEY_EXPIRES=2026-09-17`), `pifinance` and
`ledger-mcp` restarted, and the ops guardian re-run — **all green**
(heartbeat `~/pifinance-ops/ops-status.txt`; the guardian lives OUT of the
repo per its out-of-tree install, and the installed unit pins
`OPS_STATUS_FILE` there explicitly). Old key retired in the Console.
**Next rotation due ~Sep 17, 2026** — the guardian ambers 14 days out.
Doc-only; the stale "expires ~Aug 30" warnings in this log and
AGENT-DESIGN were corrected in place.

**Forecast lab — SET ASIDE (Aug 18, 2026); scenario branch stays parked.**
The Cowork scenario-planner port (the Aug-12 "Sorting Finances" integration:
`forecast_baselines` + `/api/forecast/baselines` + the Analytics slider card,
plus goal-pace what-ifs and the savings optimizer, rebuilt on current code as
`claude/scenario-planning-ledger-4lt781`, ports 1-3) does NOT land — Alta's
call, made with Tier B fully shipped: #14 (cash-flow forecast) and #16 (goal
pace) already cover the forward-looking roadmap, so the what-if slider lab is
surplus. Nothing to remove from `rework` (it never merged); the origin branch
remains parked, unmerged, as the archive — revive by rebasing it and running
the suite + zero-diff gate. Two superseded copies exist only in the local
"Ledger copy" clone (branches `forecast-lab` / `stale-doc-commits`, built
against a ~115-commit-stale base); its untracked
`docs/FORECAST-INTEGRATION-BRIEF.md` carries real pay/fixed-cost figures —
never push or commit that file as-is.
*(Correction at the Aug 20 branch sync: the main-lineage records below
supersede this entry's "stays parked, unmerged" — the port HAD merged (PR #10)
and deployed (Aug 19), then was removed as a product call (PR #18). The
sensitive-clone warning above still stands.)*

## Aug 20, 2026 — Pantry v2 amendment (design only)

- **INVENTORY-DESIGN.md gains the "Pantry v2" amendment** — the post-MVP wave,
  sequenced. Stale status line at the top corrected (the doc still said "design
  only, not built"; the pantry is live through step 5, migrations #008–#011 —
  the live schema itself is v13 after the transfer work).
- Codifies the **parameter grammar** #009/#011 established: *explicit nullable
  override; NULL = infer/fall back* — every future per-item parameter is a
  structured, migration-owned, opt-in column; JSON attrs blob and
  maintenance-demanding parameters permanently refused.
- Names the highest-leverage unbuilt signal: **status transitions in
  `audit_log`** — human-confirmed stocked→out consumption cadence, immune to
  the merchant-not-product limit; becomes `restock_forecast`'s third source
  rung (manual → status-derived → purchase-median). No migration needed.
- Sequences 7 increments: (1) `restock_items` batch verb; (2) migration
  **#014** (`store`, `need_by`, `snoozed_until` — #012/#013 were claimed by the
  transfer increments) + setters + grouped shopping list; (3) status-derived
  cadence + `item_history`; (4) money tie-in (`item_spend`, `list_estimate`,
  price trend); (5) trip composition (trip closure + `trip_plan`); (6) hygiene
  (`stale_staples`, weekly pulse, Garden line); (7) the `ordered` status, only
  after an Alta/Charlee debate.
- Tripwire honesty carried forward: each new transaction-reading derivation
  must be verified reachable by the fixture's contaminating inflows before
  "tripwire-covered" is claimed — and every new purchase-reading derivation
  inherits the v12/v13 posture too: `is_transfer` rows are excluded alongside
  inflows and settlements (the merchant/pantry transfer-consistency rule).
- Docs-only — no code, no schema, **no gate**.

*(The entries below arrived via the `claude/*` PR lineage and were merged into
this log at the Aug 20 branch sync — they overlap the dates above.)*

**Forecast lab (scenario planning, port increment 1) — DONE on
`claude/scenario-planning-ledger-4lt781` (Aug 12, 2026).** First Ledger increment
from the "Sorting Finances" handoff (Alta & Charlee's standalone scenario
dashboards, per the Aug-12 Cowork brief): the Cash-Flow-Forecaster's what-if
mechanics become an Analytics-tab card. Rebuilt in-repo from the brief's spec —
the Cowork session's "already landed" tree was uncommitted and never left its
container, so nothing could be salvaged; this is a fresh build against the same
design.
- **`derivations.forecast_baselines(db, months_back=6, anchor=None)`** — the
  lab's measured facts ONLY: per-category average monthly NET spend (through
  `spending_summary`, so refund-netted exactly like every other surface) plus
  average monthly paycheck income (through `income_summary`), over the trailing
  window ending at `anchor` (defaults to the latest data month — clock-free,
  like the trend derivations). Averages `round_ratio` over the FULL window
  length (an empty month drags the run rate down — honest); categories whose
  window total isn't positive are omitted (a refund-dominated category has no
  run rate to put a lever on). EXEMPT in the derivation tripwire — counts
  paycheck income by construction, same bounded refund exemption as
  `category_trend` — with its income-sensitivity contract proven in
  `test_forecast_baselines` instead.
- **`GET /api/forecast/baselines`** — anchor validated / months_back clamped
  like the trend endpoints; `{cents, display}` at the JSON edge. Pure read, and
  deliberately the ONLY server half: no scenario is ever posted or stored
  (invariant 4) — the what-ifs live and die client-side.
- **Frontend: the Forecast-lab card** at the bottom of Analytics: 0–200%
  per-category sliders over the baselines, an income override input (blank =
  baseline average), a 6/12/24-month horizon, and a hand-rolled SVG cumulative
  kept/lost line (zero axis always in frame; deficit dives below it). All math
  is pure in `render.js` — `forecastScenario` (integer cents client-side too),
  `forecastLine` (geometry), `forecastChartSVG`, `forecastLabHTML` — node
  seam-tested (15 new checks incl. an attribute-breakout XSS probe on category
  names). `app.js` keeps the levers in `state.forecast` and patches the card's
  numbers in place on input (`refreshForecastLab`) — a full re-render mid-drag
  would refetch the tab and break the drag; Reset is the one full re-render.
  Honest copy on the card: "nothing here is saved, and it's not a prediction."
- Suite **550 python + 111 render** green. **Balance gate PASS — zero diff**
  (42 values), run in the cloud against a synthetic dev.db (seed 42 + income
  fixture; old = `origin/main` a6adc03, new = working tree) since no real
  finance.db exists off-Pi — **re-run the gate against a real `dev.db` copy on
  the Pi before deploy**, per the loop. NOT DEPLOYED.

**Goals tab: pace line + per-goal what-if (port increment 2) — DONE on
`claude/scenario-planning-ledger-4lt781` (Aug 12, 2026).** The handoff brief's
"how long to reach a goal" card, mapped onto what already exists: the deployed
`goal_pace` derivation + `/api/analytics/goal-pace` (Tier B #16, live since
Aug 5) already carry saved/target/remaining, the lifetime-average monthly rate,
and a projected finish — so this increment is FRONTEND-ONLY, no new backend.
(The brief sketched a trailing-3-month rate; the deployed lifetime-average
semantics win, per the "deployed spelling wins" rule.)
- **Each Goals-tab card gains a pace sentence** under its progress bar —
  "at ~$X/mo, done around <Month Year> — on track/behind target", "funded 🎉",
  or "no pace yet — log contributions to project a finish" — from
  `goalPaceLineHTML`, the prose form of the analytics card's status chips.
  `renderGoals` now fetches `/api/analytics/goal-pace` alongside `/api/goals`
  (one derivation, every surface) and matches entries by goal_id.
- **A per-goal what-if input**: type a $/mo and the readout recomputes in place
  ("≈ N mo — around <Month Year>"), patched without a re-render so typing keeps
  focus. Pure helpers in render.js, node seam-tested: `goalWhatIf`
  (ceiling division in integer cents; 0 = funded, null = unreachable),
  `addMonths` (the backend's months-since-year-zero walk, so year boundaries
  can't drift), `goalWhatIfText`. The typed rate is never stored; "now" enters
  at the view layer (`thisMonthISO`), derivations stay clock-free. The
  standalone card's optional APY input was skipped per the brief (fights the
  card layout).
- Suite **550 python + 115 render** green. Frontend-only — no schema, verb,
  derivation, or money path — **no balance gate**, per precedent. NOT DEPLOYED.

**Savings target + "Suggest cuts" optimizer in the Forecast lab (port
increment 3, the last planned one) — DONE on
`claude/scenario-planning-ledger-4lt781` (Aug 12, 2026).** The standalone
Savings-optimizer's mechanics, riding the lab: the sliders ARE the levers, so
this is FRONTEND-ONLY — no new backend, no new endpoint.
- **A savings-target input** in the lab card (state.forecast.target, "" = none):
  typing patches a status line — "on pace — $X/mo clears the $Y target" /
  "short by $Z/mo" — and a goal-bar-styled progress bar (net/target, clamped
  to [0,100]% so a deficit shows empty, not negative). `forecastTargetHTML`,
  pure and seam-tested.
- **"Suggest cuts"**: `forecastOptimize(baselines, scenario, targetCents)` —
  greedy client-side walk over categories by baseline descending, lowering each
  lever to 75%, then a second pass to 50%, until the scenario's net clears the
  target. Only ever LOWERS (a hand-set 30% stays 30%), stops the moment the
  target is met, and gives up honestly (`achieved: false`, everything at the
  floor) when even 50% across the board can't reach it. The result becomes the
  REAL slider state — values patched into the DOM — so every suggested cut is
  visible and individually undoable; that's the honesty mechanism the brief
  asked for ("what-ifs over baselines, not commands"). Reset keeps the target
  (it's the user's goal; the levers are the levers).
- Seam tests cover the greedy math (hits target & stops early, on-target no-op,
  never raises a lever, honest give-up with exact floor net, income-override
  interplay) plus the status-line forms and bar clamping. Suite **550 python +
  123 render** green. Frontend-only — **no balance gate**. NOT DEPLOYED.

**Port scope note (from the Aug-12 handoff brief, recorded so nobody re-opens
them):** NOT ported, deliberately — the standalone fixed-cost ledger
(bills + member attribution already are this; porting would duplicate nouns),
the named pay-scenario buttons (the lab's income override covers the mechanics;
personal pay figures stay out of the repo — a named-presets frontend add can
come later if Alta asks), "Elephant in the room" (Alta removed it from the
standalone; anomaly surfacing exists as Tier B #15), and the compare-any-two
panel (existing analytics cards cover it; revisit only on request). Data facts
worth keeping: Charlee's BofA account only receives ~half her $3,296.32
biweekly pay Jan–Jun (if that account ever syncs in, income figures change
materially); Alta's confirmed fixed amounts live in the brief for seeding
bills if asked.

**Recategorize from the Home "Spent" section — DONE on
`claude/recategorize-from-spent-4lt781` (Aug 19, 2026).** Alta wanted to create
categories directly from the Home page's "Spent in <month>" breakdown, tied to
where the values come from. Since categories in Ledger are emergent transaction
tags (no `categories` table — `/api/categories` merges 16 defaults with
`SELECT DISTINCT category FROM transactions`), "create a category" = retag the
transactions behind a spent row. Chosen approach (confirmed with Alta):
reclassify, frontend + the existing edit-transaction verb, NO schema change.
- **Read: `/api/activity` gains an optional exact `category` filter** (echoed in
  the response as `category`, null when absent; matched verbatim so "" means no
  filter). Extends the endpoint that already owns "a month's spending
  transactions" rather than adding a new one; `/api/activity` is explicitly not
  byte-frozen (only `/api/transactions` is), so parity is safe.
- **Write: reuses `edit_transaction`** — each checked transaction gets one
  partial `{category}` edit through the deployed `PUT /api/transactions/<id>`,
  one audit row each. A category-only edit relabels only: splits carry forward
  to the same values, so the balance and the month's spend total are unchanged
  — proven in `test_transaction_verbs.test_recategorize_leaves_balance_and_
  month_total_unchanged` (only the per-category distribution shifts).
- **Frontend**: the Home "Spent" rows become keyboard-reachable buttons
  (`data-spent-cat`, a `›` affordance) that open a recategorize bottom sheet
  (`dlg-recat`) — the category's spending txns this month as a checklist with a
  **select-all**, a category input sharing the app's `#category-list` datalist
  (existing names or a brand-new one), and a Move button enabled only when
  something's checked and a different target is typed. Moving loops the edits
  and re-renders; a new name simply appears in the breakdown once spend lands.
  Pure `recatSheetHTML` builder in render.js, node seam-tested (incl. an
  attribute-breakout XSS probe on the category name); honest copy on the sheet
  ("Reclassifying only relabels — amounts, splits, and who owes whom don't
  change").
- CORE-DESIGN check: no schema change, the one write path (`edit_transaction`)
  stays the only writer, nothing derived stored, no member-count assumption;
  categories stay emergent tags. Suite **554 python + 127 render** green;
  **balance gate PASS — zero diff** (42 values, synthetic dev.db — re-gate on
  the Pi before deploy). NOT DEPLOYED.

**DEPLOYED to the Pi — `origin/main` @ `0824348` (Aug 19, 2026), gate PASS
zero-diff.** Alta ran `deploy/deploy.sh origin/main` on the Raspberry Pi; the
live balance gate against the real `finance.db` passed zero-diff. This one
deploy brought the deployed tree from `a6adc03` up to `0824348`, taking live
everything that had been merged-but-not-deployed:
- the **scenario-planning port** (PR #10, `8074ffa`) — the Forecast lab
  (`forecast_baselines` + `/api/forecast/baselines` + the Analytics card),
  the Goals-tab pace line + per-goal what-if, and the savings target +
  "Suggest cuts" optimizer;
- **recategorize from the Home "Spent" section** (PR #16, `0824348`) — the
  optional `category` filter on `/api/activity` + the recategorize bottom
  sheet that retags a category's transactions via `edit_transaction`.
No migrations in either (schema stays **v11**); the zero-diff live gate
confirms the deploy changed no money figure. `origin/main` == the deployed
tree again. All the "NOT DEPLOYED" markers in the entries above are now
closed.

**Removed the Forecast lab — DONE on `claude/remove-forecast-lab-4lt781`
(Aug 20, 2026).** Product call by Alta: the Analytics-tab Forecast lab (the
scenario port's increment 1 + 3 — 0–200% category sliders, income override,
6/12/24-mo horizon, savings target, "Suggest cuts") wasn't earning its place.
It was a non-persistent what-if toy whose grounded cousins already exist and do
the honest version: **Budgets** (persistent category limits checked against
actual spend), the **Cash-flow forecast** card (month-end floor from real
bills), and the **Savings-rate trend**. Deleted, cleanly and reversibly (it's
in git history + the standalone "Sorting Finances" dashboards still exist).
- Removed: `derivations.forecast_baselines`, `GET /api/forecast/baselines` (+
  its app.py import), the tripwire EXEMPT entry, `tests/test_forecast_baselines.py`
  + `tests/test_forecast_route.py`; and the whole frontend surface — the
  render.js helpers (`forecastScenario`/`forecastLine`/`forecastChartSVG`/
  `forecastTargetHTML`/`forecastOptimize`/`forecastLabHTML`) + their exports and
  seam tests, the app.js state/fetch/stash/wiring (`state.forecast`,
  `forecastScenarioState`, `refreshForecastLab`, the wireMain handlers), and the
  `.fc-*` CSS block.
- **Explicitly KEPT** (different features, unrelated to the lab): the Goals-tab
  pace line + per-goal what-if (scenario port increment 2, genuinely useful),
  the recategorize-from-Spent flow, the Cash-flow forecast card + its MCP tool,
  and the pantry `restock_forecast`. Verified none reference the lab.
- Suite **540 python + 106 render** green (−14 backend tests / −21 render checks,
  exactly the lab's own); **balance gate PASS zero-diff** (42 values); browser
  smoke of the Analytics tab confirms the lab card is gone, the cash-flow card
  remains, and nothing calls `/forecast/baselines`. No schema, no money-write
  path touched. NOT DEPLOYED.

**DEPLOYED to the Pi — `origin/main` @ `cd878ad` (Aug 20, 2026), gate PASS
zero-diff.** Alta ran `deploy/deploy.sh origin/main` on the Raspberry Pi; the
live balance gate against the real `finance.db` passed zero-diff. This deploy
took the tree from `0824348` to `cd878ad` — the **Forecast-lab removal**
(PR #18) plus the intervening docs-only commit (`3356c26`, the previous deploy
record, no code). Frontend + read-surface only, no migrations (schema stays
**v11**); the zero-diff live gate confirms no money figure moved. The Analytics
tab no longer shows the Forecast lab; everything else (Budgets, Cash-flow
forecast, Savings-rate trend, Goals what-if, recategorize) is unchanged.
`origin/main` == the deployed tree again; nothing merged-but-undeployed remains.

**Settle-up breakdown — DONE on `claude/settle-breakdown-4lt781` (Aug 20, 2026).**
Alta asked for a way for either member to see *why* the settle-up amount is what
it is. New read-only surface that explains `compute_balance` line by line.
- **`derivations.settle_breakdown(db, as_of=None)`** — takes the authoritative
  number straight from `compute_balance` (never recomputes it, so /api/balance
  and the breakdown can't disagree), then itemizes the UNSETTLED shared
  expenses behind it: shared outflows one member fronted a share of, not yet
  closed by a settlement (no incoming 'settles' link), excluding settlement
  rows. Each is a signed line (+ ⇒ second owes first) using compute_balance's
  exact `round_ratio`. Plus directional subtotals (owed_to_first/second).
- **The reconciliation guard — `carryover_cents`.** A pure "since last
  settlement via links" filter can't be *guaranteed* to reconcile on arbitrary
  history: legacy settlements from before the links table (and the synthetic
  seed's directly-inserted settlements) affect `compute_balance` but link no
  rows, so the itemization would over-count. `carryover = signed_balance −
  Σ(open lines)` absorbs exactly that residual, so **lines + carryover == the
  balance, always, to the cent**. On clean data (every settlement via
  `settle_up`, which links what it closes) carryover is exactly 0 and never
  shows. **This was caught by a live browser smoke** (balance $115.75 vs a naive
  itemization's $401.84) *after* the controlled-fixture unit tests passed — the
  seed's unlinked settlements are the gap; the carryover fix reconciles it
  (verified live: lines −$401.84 + carryover +$286.09 = −$115.75).
- **`GET /api/settle/breakdown`** — {cents, display} at the edge, signed per-line
  `owed`, `carryover`, `login_required`, pure read.
- **Frontend**: a breakdown block in the settle-up dialog (`dlg-settle`) —
  authoritative headline ("You owe Blake $115.75" / "Blake owes you …", from the
  viewer's side via `state.meId`), a both-sides sub-line, and an expandable
  per-expense ledger; a single "Earlier balance" row appears only when carryover
  ≠ 0. Best-effort: a failed breakdown fetch never blocks recording the
  settlement. Pure `settleBreakdownHTML(bd, meId)` in render.js, seam-tested
  (both viewer perspectives, carryover row, XSS).
- Tests: `test_settle_breakdown` (10 reconciliation scenarios incl. two-settle
  cycle, backdated row, odd-cent split, and the legacy-settlement carryover
  case) + `test_settle_breakdown_route`. Tripwire-safe (splits INNER JOIN, like
  compute_balance). Suite **554 python + 113 render** green; **balance gate PASS
  zero-diff** (synthetic dev.db — re-gate on the Pi before deploy). Also
  browser-smoke-verified (dialog renders, headline matches balance, no console
  errors). NOT DEPLOYED.

**DEPLOYED to the Pi — `origin/main` @ `9016b30` (Aug 20, 2026), gate PASS
zero-diff.** Alta ran `deploy/deploy.sh origin/main` on the Raspberry Pi;
backup `finance.db.bak-2026-08-20-162802`, dry-run + live real-data gate both
**GATE PASS — zero diff** (balance and every monthly total unchanged, no
structural changes). Tree `cd878ad`→`9016b30`, shipping the **settle-up
breakdown** (PR #20) live. `migrate.py apply` reported "nothing to apply —
database is up to date" (no migration in this increment; schema stays **v11**).
Service restarted, `/api/status` OK on :8080, local branch healed to `9016b30`.
`origin/main` == the deployed tree again; nothing merged-but-undeployed remains.
(The T1/T2 transfer-neutral increments below were built and merged AFTER this
deploy — they are not yet on the Pi.)

**Transfer-neutral fix, increment T1 — `transactions.is_transfer` + derivation
exclusion — DONE on `claude/transfer-flag-t1-4lt781` (Aug 20, 2026).** First half
of the fix for SimpleFIN mis-signs: sync sets `direction` from the amount's SIGN,
so a credit-card "Payment Thank You" posts positive and lands as income when it's
really a transfer between the household's own accounts (and its funding leg is
not spend). Chosen model: a direction-agnostic **`is_transfer` flag** (not
overloading `income_type`, which is inflow-only — a transfer has an outflow leg
too), so one predicate `is_transfer = 0` excludes a flagged row from spend,
income, AND the balance.
- **Migration `012_transfer_flag.py`** — `ALTER TABLE transactions ADD COLUMN
  is_transfer INTEGER NOT NULL DEFAULT 0`, guarded-idempotent; `REQUIRED_SCHEMA_
  VERSION` 11 → 12.
- **`AND is_transfer = 0`** added to `compute_balance`, `spending_summary` (both
  legs), `income_summary` (gross, true_income, unclassified-nag count),
  `member_breakdown`, and `settle_breakdown` (so it still reconciles to
  compute_balance). Left the merchant/pantry inference derivations (top_merchants,
  recurring_charges, restock_*, …) untouched on purpose — they're display/inference,
  not the money invariants the gate checks; can be revisited if a transfer OUTFLOW
  ever needs hiding from those.
- **No verb sets the flag yet** — that's T2 (`set_transfer` + "Mark as transfer"
  UI). So this increment is **gate zero-diff by enumeration**: every row defaults
  to 0, so every money number is byte-identical. `notes/012-gate-expectation.seed.json`
  enumerates the sole diff (schema_version 11→12); **GATE PASS** matching it
  exactly (real-data run on the synthetic dev.db: old=origin/main v11 vs new=T1
  migrated copy). `txn_to_json` is a curated dict, so the new column can't leak
  into the byte-frozen /api/transactions shape (parity intact).
- Tests: `test_transfer_flag` (flag drops a row out of income/spend/balance/
  member-breakdown/settle-breakdown; column exists NOT NULL DEFAULT 0; non-transfer
  rows unchanged); `test_migrations` auto-covers v12 + idempotency; tripwire +
  income-isolation green (the new column doesn't perturb inflow-invariance). Suite
  **561 python + 113 render** green. NOT DEPLOYED. **T2 next: the `set_transfer`
  verb + route + neutral-rendering UI.**

**Transfer-neutral fix, increment T2 — `set_transfer` verb + "Mark as transfer"
UI — DONE on `claude/transfer-flag-t2-4lt781` (Aug 20, 2026).** Second half: the
mechanism that sets the T1 flag, so a mis-signed row can actually be corrected.
- **Verb `set_transfer(db, actor, txn_id, is_transfer)`** — validate (row exists;
  not a settlement), flip the flag, audit before/after. FLAG-ONLY (no split
  mutation), so fully reversible: unmark and the row returns to spend/income/
  balance exactly as before. Registered in CORE-DESIGN.md's action table (the
  `test_all_actions_registered` guard).
- **`PUT /api/transactions/<id>/transfer`** — thin caller; response extends
  txn_to_json with direction/income_type/is_transfer (new endpoint, frozen
  listing shape untouched).
- **`/api/activity`** now carries `is_transfer` per row and EXCLUDES transfers
  from the `spending`/`income` filters (they're neither — they stay visible under
  `all`, rendered neutrally).
- **Frontend**: `txnRow` renders a transfer neutrally (🔁, grey amount, a
  "transfer" chip — no green +/spend styling). The classify dialog drops the weak
  "Transfer" income-type button (a transfer isn't income) and gains a "Mark as
  transfer" toggle; the edit dialog gains the same toggle for outflow legs.
  `setTransfer()` PUTs the route and re-renders. Legacy `income_type='transfer'`
  rows still display.
- Tests: `test_set_transfer` (verb: mark/unmark reversible, settlement rejected,
  audit, flag-only leaves splits; route: marks + drops out of the income filter,
  stays under `all`, 404/401). `test_activity_route` updated for the new field.
  Suite **571 python + 113 render** green.
- **Balance gate PASS — zero diff** (no schema change; old=origin/main v12 vs
  new=T2, same derivations, nothing flagged by the gate). **Browser-smoke
  verified end-to-end**: marking the real "Payment Thank You - Web" case dropped
  gross income $270.36 → $0 and flipped the row to neutral, no console errors.
  NOT DEPLOYED. That completes the transfer-neutral fix (T1 + T2); T3
  (auto-tag-by-rule / account-type-aware sync) remains OPTIONAL/deferred.

**DEPLOYED to the Pi — `origin/main` @ `d04fa62` (Aug 20, 2026), gate PASS
(enumerated schema 11→12). SCHEMA NOW v12 LIVE.** Alta ran
`deploy/deploy.sh origin/main` on the Raspberry Pi; the live real-data gate
passed with the SINGLE enumerated diff `schema_version 11→12`
(`notes/012-gate-expectation.seed.json`) — balance and every monthly total
byte-identical. This deploy took the tree from `9016b30` to `d04fa62`, shipping
the **transfer-neutral fix (T1 + T2)** live: migration `012_transfer_flag`
applied to the live DB (**schema 11 → 12**), the `is_transfer` derivation
exclusion, the `set_transfer` verb + `PUT /api/transactions/<id>/transfer`, and
the "Mark as transfer" UI (`d04fa62` also carries the docs-only PR #21 record).
So a mis-signed "Payment Thank You" can now be marked a transfer on the live
app — dropping out of income, spend, and the balance. `origin/main` == the
deployed tree again; nothing merged-but-undeployed remains. First live schema
bump since the v11 baseline; the money invariants (integer cents, one write
path, migration-owned schema, the balance gate) held through it.

**Transfer-neutral fix, increment T3a — `income_rules.set_transfer` + engine
plumbing — DONE on `claude/rule-transfer-t3a-4lt781` (Aug 21, 2026).** Auto-tag
half of T3: a credit-card "Payment Thank You" arrives every statement cycle, so
it wants a RULE ("always treat this as a transfer") rather than a manual
Mark-as-transfer each time. Chosen approach (confirmed with Alta): explicit
`set_transfer` on rules, keeping `is_transfer` the single source of truth
(Approach A over the lighter income_type coupling).
- **Migration `013_rule_set_transfer.py`** — `ALTER TABLE income_rules ADD COLUMN
  set_transfer INTEGER NOT NULL DEFAULT 0`, guarded-idempotent;
  `REQUIRED_SCHEMA_VERSION` 12 → 13.
- **Engine honors the flag**: `record_transaction` (sync inflow pass) sets
  `is_transfer=1` when the matched rule carries `set_transfer`; `_matching_pass`
  carries it into the match dict and `_write_matches` applies it, so `apply_rules`
  flags the unclassified backlog retroactively (dry-run previews it too).
- **No verb sets the flag yet** — `create_income_rule` gaining `set_transfer` and
  the "make this a rule?" nudge after Mark-as-transfer are T3b. So this is **gate
  zero-money-diff by enumeration**: every rule defaults to 0, so sync/apply_rules
  behave byte-identically. `notes/013-gate-expectation.seed.json` enumerates the
  sole diff (schema_version 12→13); **GATE PASS** matching it exactly (old=main
  v12 vs new=T3a migrated v13 copy).
- Tests: `test_rule_transfer` (a set_transfer rule flags a synced inflow and the
  apply_rules backlog; ordinary rules don't; dry-run previews without writing;
  column NOT NULL DEFAULT 0). `test_income_rules` updated for the match dict's
  new `set_transfer` key. Suite **576 python + 113 render** green. NOT DEPLOYED.
  **T3b next: create_income_rule accepts the flag + the nudge UI.**

**Transfer-neutral fix, increment T3b — `create_income_rule` accepts
`set_transfer` + the "make this a rule?" nudge after Mark-as-transfer — DONE on
`claude/rule-transfer-t3b-4lt781` (Aug 21, 2026).** The mechanism that lets a
transfer rule be CREATED, completing T3 (the engine plumbing that honors such a
rule was T3a).
- **`create_income_rule` / `_validate_income_rule` accept `set_transfer`** —
  when set, `set_type` defaults to `'transfer'` (a transfer's income_type is
  irrelevant since it's excluded from income), so a transfer rule is just
  `{match_desc, set_transfer:1}`. `rule_to_json` carries the flag.
- **`suggest_transfer_rule_after_mark(db, row)`** — the transfer analog of the
  classify nudge: offers a pre-filled transfer rule when marking brings the
  transfer-inflow count to exactly two (wait-for-a-repeat, per the settled
  auto-rule aggressiveness call), suppressed when an enabled rule already covers
  the row. The `set_transfer` route returns it as `rule_suggestion`; `setTransfer`
  chains the rule dialog on top of the re-render, exactly like classify does.
- **Frontend**: the rule dialog carries `set_transfer` through to the POST and
  shows transfer-specific copy (`transferRuleText` in render.js — "you've marked
  two of these as transfers", not income wording). Creating the rule sweeps the
  unclassified backlog via `apply_rules` (T3a) and self-flags every future sync.
- Tests: `test_rule_transfer` gains create-verb + suggest coverage (defaults
  set_type; flags future sync; offers only at the 2nd; suppressed by a covering
  rule; ignores outflows/non-transfers). `test_income_rules_routes` +
  `test_render` updated for the new field/helper. Suite **582 python + 114
  render** green.
- **Balance gate PASS — zero diff** (no schema change — the column came in T3a;
  old=main v13 vs new=T3b, same derivations). **Browser-smoke verified
  end-to-end**: marking two "Payment Thank You" rows fired the nudge on the 2nd
  (transfer copy), and submitting created a `set_transfer` rule matching
  "Payment Thank You"; no console errors. NOT DEPLOYED. **That completes the
  transfer-neutral fix (T1–T3): mark once, then a rule auto-tags the rest.**

**DEPLOYED to the Pi — `origin/main` @ `4dc262a` (Aug 21, 2026), gate PASS
(enumerated schema 12→13). SCHEMA NOW v13 LIVE.** Alta ran
`deploy/deploy.sh origin/main` on the Raspberry Pi; the live real-data gate
passed with the SINGLE enumerated diff `schema_version 12→13`
(`notes/013-gate-expectation.seed.json`) — balance and every monthly total
byte-identical. This deploy took the tree from `d04fa62` to `4dc262a`, shipping
**transfer auto-tag (T3a + T3b)** live: migration `013_rule_set_transfer` applied
to the live DB (**schema 12 → 13**), the engine that flags matches of a transfer
rule (record_transaction + apply_rules), `create_income_rule` accepting
`set_transfer`, and the "make this a rule?" nudge after Mark-as-transfer. So the
transfer-neutral fix is now COMPLETE and LIVE end to end (T1–T3): mark a
mis-signed "Payment Thank You" once, accept the offered rule on the second, and
every future sync self-flags it (backlog swept via apply_rules). `origin/main` ==
the deployed tree again; nothing merged-but-undeployed remains. Second live
schema bump (v11→v12→v13); the money invariants held through both.

**Transfer consistency for the merchant/pantry views — DONE on
`claude/transfer-merchant-consistency-4lt781` (Aug 21, 2026).** Closes the scope
boundary T1 deliberately left: the money core (`compute_balance`,
`spending_summary`, `income_summary`, `member_breakdown`, `settle_breakdown`)
excluded `is_transfer=1`, but the merchant/pantry inference views still saw
transfer OUTFLOWS — so a marked "Chase card payment" could show under "top
merchants" or (worse) be detected as a recurring subscription.
- **`AND is_transfer = 0` added to every remaining outflow-reading derivation**:
  `top_merchants`, `recurring_charges`, `new_staple_suggestions`,
  `last_shopping_trip`, and the pantry purchase-match layer — both
  `_purchase_index` and `_matching_purchases`' non-index path (kept byte-identical,
  so restock_suggestions/restock_forecast/unmatched_staples/stale_shopping_items/
  staple_spend all inherit the exclusion consistently). Now a flagged transfer
  drops out of EVERY spend/merchant/pantry surface, not just the totals.
- Pure read-derivation change: no schema, no verb, no money path moved. Tripwire
  still green (these stay inflow-insensitive — the added filter doesn't change
  that). Tests: `test_transfer_flag` gains merchant/pantry exclusion cases (a
  transfer isn't a top merchant, a recurring charge, or a staple purchase). Suite
  **585 python + 114 render** green; **balance gate PASS zero-diff** (no row
  flagged in the gate db, and these views aren't gate-checked anyway). NOT
  DEPLOYED.

**DEPLOYED to the Pi — `origin/main` @ `e4a728f` (Aug 21, 2026), gate PASS
zero-diff.** Alta ran `deploy/deploy.sh origin/main` on the Raspberry Pi; the
live real-data gate passed **zero-diff** (balance and every monthly total
byte-identical, no structural change). Tree `4dc262a`→`e4a728f`, shipping the
**transfer merchant/pantry consistency** (PR #28) live — a marked transfer now
also drops out of top_merchants, recurring_charges, and the pantry inference
views, not just the money totals. No migration (schema stays **v13**). That
closes the transfer effort end to end and live: mis-signed row → flag → verb +
UI → auto-tag rule → consistent exclusion across every spend/merchant surface.
`origin/main` == the deployed tree; nothing merged-but-undeployed remains.

## Aug 20, 2026 — rework↔main sync + Pantry v2 increment 1: `restock_items`

**The sync (merge commit `360291c`).** `rework` had fallen behind the `claude/*`
PR lineage that advanced `main` to schema v13 (the transfer effort T1–T3,
settle-up breakdown, recategorize-from-Spent, the forecast-lab add/remove
cycle, txnRow/beamHTML extraction, HANDOFF.md). Merged `origin/main` into
`rework`; conflict resolutions recorded in the merge commit (this log keeps
both lineages, with corrective notes where they contradicted — the ontology
increment WAS deployed at `a6adc03`; the forecast "set aside, unmerged" entry
was superseded by main's merge→deploy→remove records). Suite 585+114 green on
the merged tree before any new work. The sync also revealed the main lineage
had pre-built three Pantry v2 ideas (`staple_spend`, `last_shopping_trip`,
`stale_shopping_items`) — the amendment now carries a correction note
shrinking increments 4–5 accordingly.

**Increment 1 — `restock_items`, the after-shopping batch verb (`2500f3e`).**
One action marks a bought set stocked ("we got everything"):
- **The verb**: validates EVERY id before ANY edit (all-or-nothing, ≤ 100,
  duplicates collapse), then gives each item `set_item_status`'s exact edit via
  a shared `_apply_item_status` helper — one-off archives itself,
  `last_stocked_at` re-anchors — plus its OWN audit row under `restock_items`,
  so the log stays per-item attributable. Registry row added to CORE-DESIGN
  (the architecture test enforced it before the code could pass).
- **Callers**: `POST /api/inventory/restock` (thin route); a
  "Got everything (N)" button on the shopping card when 2+ items are listed
  (per-row "Got it" stays for partial trips; render.js builds the markup,
  app.js confirms then batches); `ledger_restock_items` in the Ask write tier
  ("picked up the milk, eggs, and coffee"). MCP unchanged — its write tier
  never had pantry tools.
- **PARAM_SPECS grew array support** (`Param(items=...)` → JSON Schema
  `{"type":"array","items":{...}}`) for the id-list — the first non-scalar
  agent parameter; existing schemas byte-identical (the pin tests agree).
- Tests: 3 verb tests (per-item audits + order, all-or-nothing atomicity,
  shape validation + duplicate collapse), an Ask flow test (both rows flip,
  attributed `ui:avery`), a render check (button carries the listed ids; absent
  for a single item), + the pins that caught the growth honestly
  (registry/ontology callers/tool counts 19+7). Suite **589** python + **125**
  render. Honest note: the app.js click handler itself isn't browser-smoked
  (seeded users have fake password hashes); it mirrors the adjacent
  `data-item-got` handler line for line — click it once on the Pi after deploy.
- **GATE PASS zero-diff** (fixture `seed_db --seed 42 --months 8 --as-of
  2026-07-19` + migrate + seed_income; old=`360291c` new=`rework`, 42 values
  compared). No schema change; never touches money. NOT YET DEPLOYED.

**DEPLOYED (Aug 20, 2026, evening).** Alta pushed `main` (`6b3fba9`, the
`--no-ff` merge; tree verified byte-identical to `rework` before push) and ran
`git fetch origin && ./deploy/deploy.sh origin/main` on the Pi. Live real-data
gate **PASS zero-diff** (no migration; "nothing to apply"); `pifinance` +
`ledger-mcp` restarted; rollback backup `finance.db.bak-2026-08-20-231736`
(oldest pruned, 10 kept); deploy.sh healed the Pi's local `main` → `6b3fba9`.
Tailnet-verified from the Mac: `/api/status` OK, `POST /api/inventory/restock`
**401 unauthenticated**, served `app.js`/`render.js` carry the new
handler/button under a fresh `?v=` stamp. **Honest finding from the deploy
output:** the Pi's "currently deployed" ref was `4dc262a` — so PR #28's
merchant/pantry transfer-consistency change had NOT actually been live despite
its `e4a728f` deploy record (that entry was aspirational); THIS deploy shipped
it for real, alongside increment 1. Remaining manual check: with 2+ items on
the shopping list, tap "Got everything (N)" once — the only line no test
executed.

## Aug 20, 2026 — `merge_category`: delete/merge/rename a category, orphan-proof

Alta's ask from the Home "Spent" section: add/delete categories without the
glitch of orphaned references. Categories are EMERGENT transaction tags (the
Aug 19 recategorize call — no categories table), so the design answer:
- **"Add" already exists** in the emergent model: type a new name in the
  recategorize sheet (born at first retag), on a bill, or on a budget. No
  schema change wanted or made.
- **"Delete" = `merge_category(from, into)`** — the only safe meaning: relabel
  EVERY reference atomically into a caller-named destination. One transaction
  moves transactions across ALL months (not just the visible one), bills,
  pantry items (`updated_at` deliberately NOT bumped — it's
  restock_suggestions' since-bound and a relabel is not a stock event), and
  the budget: it FOLLOWS the merge if `into` has none, or RETIRES (active=0,
  reversible) if `into` keeps its own. Requiring a destination before
  anything moves IS the glitch-prevention: no orphan is constructible.
- **Guards**: `Settlement` protected on both sides (settle_up's system
  category), self-merge, empty names, unknown category. **Rename** = the same
  merge into a fresh name.
- **Callers**: `POST /api/categories/merge` + a collapsed "Delete … everywhere"
  zone in the recategorize sheet (button enables only with a destination
  typed; confirm spells out the all-months scope). UI-only — deliberately NOT
  in the Ask/MCP write tiers this increment (an all-months bulk relabel has a
  bigger blast radius than the pantry's single-row writes; revisit if wanted).
- Tests (6): the complete move + audit counts, both budget outcomes, the
  guards, normalization/rename, items.updated_at stability, and
  balance + monthly totals byte-identical across a merge. Suite **595** python
  + **126** render. **GATE PASS zero-diff** (old=`f825d8c` new=`rework`, 42
  values). No schema change; never touches money. **DEPLOYED (Aug 20,
evening):** `main` advanced to `a40e9ff` (`--no-ff` merge in the reused
deploy worktree; tree verified byte-identical to `rework` pre-push); Alta ran
`deploy.sh origin/main` on the Pi — the pasted output was actually the SECOND
run hitting the Aug-8 no-op guard ("target identical to currently-deployed"),
i.e. the first run had already applied and restarted cleanly (its smoke check
is fatal, and the backup `finance.db.bak-2026-08-20-234515` exists from the
guard run). Tailnet-verified from the Mac: `/api/status` OK,
`POST /api/categories/merge` **401 unauthenticated**, served `app.js` +
`render.js` carry the delete zone under stamp `v=1787283822`. Remaining manual
check (Alta): the delete button enables only once a destination is typed.

## Aug 20, 2026 — Pantry v2 increment 2: migration #014 + the store-grouped list

**Migration `014_item_store_needby_snooze`** (schema v13 → **v14**): three
nullable TEXT columns on `items`, each per the amendment's codified grammar
(NULL = today's exact behavior) — `store` (where it's bought), `need_by`
(a 'YYYY-MM-DD' deadline), `snoozed_until` (pause nudges until a date).
Guarded-idempotent, mirrors #009/#011.
- **Verbs**: `set_item_store` / `set_item_need_by` / `set_item_snooze` — one
  shared metadata edit, audited before/after, that deliberately does NOT bump
  `updated_at` (it's restock inference's since-bound; metadata is not a stock
  event — the merge_category rationale, now a rule for metadata setters).
  Dates validated as exact ISO; blank clears. Registry rows in CORE-DESIGN.
- **Derivations stay clock-free**: `shopping_list` orders deadline-soonest
  first, then status severity; rows carry the new columns; the three nudge
  emitters (`restock_suggestions`, both `restock_forecast` branches) pass
  `snoozed_until` through so the VIEW decides "snoozed right now" against the
  client's today.
- **Frontend**: the Need-to-buy card groups by store when any is set (A→Z,
  ungrouped last as "Anywhere"; flat list otherwise), need-by badges (overdue
  vs due framed against today), a "💤 Snoozed (N)" drawer with one-tap Wake,
  "Got everything" now covers only awake rows, snoozed items also drop out of
  the restock-nudge and forecast cards; 🏬/📅/💤 prompt-setters mirror the
  match/interval idiom.
- **Ask**: three new tools (`ledger_set_item_store` / `_need_by` / `_snooze`),
  19 read + 10 write; prompt prose teaches the phrases ("candles before
  Saturday", "stop reminding us about milk until the 30th").
- Tests: setter set/clear/audit + updated_at stability, date validation,
  deadline sort, snooze passthrough, an Ask snooze flow, and 3 render checks
  (grouping, badges, snoozed drawer + got-all exclusion). Suite **600** python
  + **129** render. **GATE PASS by enumeration** — sole diff
  `schema_version 13→14` (`notes/014-gate-expectation.seed.json`; fixture
  built at the OLD ref `bc638dc` so the pre-migration side is genuinely v13 —
  first attempt failed the gate honestly because the fixture had been built
  post-migration). **DEPLOYED (Aug 21, 2026, 00:00):** `main` advanced to
`87c1fe7` (`--no-ff` merge, tree byte-identical to `rework`); Alta ran
`deploy.sh origin/main` on the Pi — dry-run gate **PASS** with exactly the
enumerated structural diff (`schema_version 13→14`), then
`migrate.py apply --live` **applied 014** to `finance.db` (**live schema now
v14**), both services restarted, smoke OK. Rollback backup
`finance.db.bak-2026-08-21-000006`. Tailnet-verified: `/api/status` OK (the
app booting at all proves the live DB is v14 — the code hard-rejects any
other schema), served `app.js`/`render.js` carry the setters, grouped list,
and snooze drawer under stamp `v=1787284838`.

## Aug 21, 2026 — Pantry v2 increment 3: the status-derived cadence

The highest-leverage unbuilt signal from the amendment, now live in the
forecast: **the household's own stocked→low/out transitions**, already in
`audit_log`, become a consumption cadence — human-confirmed, immune to the
merchant-not-product limit (works for items bought inside supermarket runs
the purchase matcher can't see).
- **`item_history(db, item_id=None)`** — the status timeline read straight
  from the audit log (nothing new stored; the log IS the history, this names
  it): `add_item` / `set_item_status` / `restock_items` rows parsed to
  {at, actor, action, before, after}. The no-arg form returns the whole map —
  simultaneously the tripwire-probeable signature and the forecast's shared
  single-scan index (the `_purchase_index` #16 pattern).
- **`_status_cycle_days`** — completed cycles only: each 'stocked' to its
  FIRST departure (low or out); a later low→out doesn't recount; a same-day
  flip is a correction tap, dropped (mirrors the purchase rung collapsing
  same-day buys).
- **`restock_forecast`'s ladder is now three rungs**: manual → **status**
  (median cycle length, ≥ 2 completed cycles — the same 2-interval bar as the
  purchase rung's 3-purchase minimum — anchored at `last_stocked_at`) →
  purchase-median. Recomputed on every read (invariant 4), so each completed
  cycle tightens the next prediction for free. Clock-free throughout.
- **Forecast card explainability**: "about every N days (from your last K
  cycles)" joins the manual/purchases attributions.
- No migration, no new route, no new Ask tool (the history feeds the forecast;
  a direct surface can come with a real consumer). Tests: timeline parsing
  (metadata setters excluded, actors kept), first-departure/same-day cycle
  rules, rung priority (manual outranks status outranks purchases), the
  2-cycle bar, a render check for the attribution line — cycle tests pin
  audit timestamps AND `last_stocked_at` explicitly, and use unmatchable item
  names so the seed's "Coffee Shop" purchases can't shunt them onto the
  purchase rung. Suite **604** python + **129** render. **GATE PASS
  zero-diff** (old=`d10f724`, fixture at the old ref). **DEPLOYED (Aug 21,
  12:03)** — on the THIRD attempt, and the story is worth keeping: (1) Alta
  ran deploy.sh before the Mac-side merge existed → the no-op guard refused
  (correct). (2) The merge `b39ed70` was built, but `origin/main` had moved
  (PR #32 dep floors, then PR #33 log entries, from the `claude/*` lineage —
  three main-advancing PRs in one day) so Alta's push was rejected;
  deploy.sh then shipped `2d205dc` (floors + docs, NO inc 3) at 12:00 — a
  harmless redeploy, caught because the tailnet check for the cadence label
  read 0. (3) `origin/main` merged into `rework` (PROGRESS-LOG tail conflict
  resolved; #33's stale "014 merged-but-undeployed" note corrected), `main`
  rebuilt as `7c32262` on `2d205dc`, pushed (output READ this time), deployed:
  live gate PASS zero-diff, "nothing to apply", services restarted, backup
  `finance.db.bak-2026-08-21-120333`. Tailnet-verified: cadence label now
  served (1), `origin/main` == `7c32262`. Lesson recorded for the ritual:
  with cloud sessions merging to `main` the same day, push and deploy
  back-to-back and READ the push result — `[rejected]` means stop.


## Aug 21, 2026 — Frontend: extract `txnRow` + `beamHTML` into `render.js` (PR #31)

Closes CLAUDE.md's named next testability target — the last two state-coupled
presentation fns left in `app.js`. `txnRow` was warm from the transfer-neutral
work (its neutral 🔁 branch), which is exactly when CLAUDE.md said to extract it.
- **`beamHTML(bal)`** — already pure (only `esc`/`fmt`, which live in
  `render.js`); straight move.
- **`txnRow(t, users)`** — the household members are now **dependency-injected**
  (the two call sites pass `state.users`) instead of read off a global, so the
  payer name + palette color stay data-driven while the fn becomes testable
  headless.
- **`userById`/`userColor`** moved along as pure `(users, id)` lookups; their one
  other `app.js` caller (the split-hint dialog) now calls
  `window.Render.userById(state.users, …)` directly — no duplicated logic,
  nothing read off a global. `app.js` −100 lines.
- **Render-parity proof** (the frontend analog of the balance gate, for a pure
  move): the OLD `app.js` fns vs the NEW `render.js` fns are byte-identical on
  content across 27 inputs — transfer in/out, income classified/unclassified,
  shared-50 / other-pct / personal, the missing-direction dashboard shape,
  unknown payer, hostile-escape strings — differing ONLY in `render.js`'s
  indentation, which is HTML-insignificant (collapses on `innerHTML`).
- Tests: **+10 render seam checks** (node 114→124) for both fns' branches + the
  lookups; the two `app.js`↔`render.js` consistency guards (destructure
  completeness + every-bare-call-resolves) stay green. Suite **585** python +
  **124** render at merge time (pre-`merge_category`/Pantry-v2). **No gate** —
  frontend-only, no money path. Merged to main (PR #31, `b90c845`).

## Aug 21, 2026 — Deps: transitive security floors for `urllib3` + `idna` (PR #32)

Follows the Aug 21 read-only **health sweep** (overall AMBER, nothing blocking),
which flagged the installed `urllib3 2.6.3` / `idna 3.11` carrying known
advisories that `requirements.txt` didn't constrain — they arrive transitively
via `requests`/`httpx`, whose own floors don't forbid the vulnerable versions, so
a fresh resolve can land on one AND `pip-audit -r requirements.txt` won't even
flag it (it audits only declared deps). Added explicit floors at the fixed
releases:
- `urllib3>=2.7.0` — PYSEC-2026-142 (streamed-decompression resource exhaustion)
  + PYSEC-2026-141 (cross-origin redirect header leak via the low-level
  `ProxyManager` API).
- `idna>=3.15` — PYSEC-2026-215 (DoS via `idna.encode()` on pathological input).
Ledger's practical exposure is low/theoretical (outbound hosts are code-constant
— SimpleFIN, Anthropic — not user-supplied; it uses neither the streamed
untrusted-decompression nor the `ProxyManager` path); this is defense-in-depth
plus keeping the audit honest, not an incident. Not upper-bounded — newer is
fine. Verified in the cloud env: upgraded to `urllib3 2.7.0` / `idna 3.18`,
`pip-audit` clean (both the environment and `-r requirements.txt`, which now
actually covers them), full suite green on the patched versions. **Deps-only** —
no source, schema, or money path, so the **balance gate does not apply**. Merged
to main (PR #32, `c5b069c`). **Deploy note**: this pins the *floor* only; the
fix bites only once the live Pi venv is reinstalled (`pip install -r
requirements.txt --upgrade`) — Alta to confirm the Pi's resolved `urllib3`/`idna`
and re-run the app smoke. (Also this session: `docs/HANDOFF.md` added as a
new-session orientation snapshot, PR #30, `a302ce3`.)

### Note on parallel work (Aug 21)

The three increments above (PRs #30–#32) were built in a cloud session while a
separate workstream landed `merge_category` (delete/merge/rename a category
without orphans — recorded DEPLOYED) and **Pantry v2 inc 2 / migration `014`
(schema → v14)** on `main`. The dep-pins PR squash-merged on top with no
conflict; the combined tree is green (**600** python at time of writing). As of
this entry `origin/main` = `c5b069c`, **schema v14**, with migration 014 and the
`urllib3`/`idna` floors both **merged-but-undeployed** — a single `deploy.sh`
run applies 014 live (→ v14) and, with the venv reinstall, the dep floors.

*(Correction at the Aug 21 sync: the paragraph above was written from the `claude/*` lineage before it saw this log — migration 014 was ALREADY deployed live at 00:00 Aug 21 (see the inc 2 DEPLOYED record above); the `urllib3`/`idna` floors went live with the 12:00 deploy of `2d205dc`.)*

## Aug 21, 2026 — Pantry v2 increment 4: `list_estimate` + the price trend

The money tie-in's second half (the first, `staple_spend`, pre-existed on the
main lineage — the amendment's correction note shrank this increment to
exactly these two). Reads only; outflows only; never moves money.
- **`list_estimate(db)`** — the shopping list priced: each listed item's
  typical restock = the MEDIAN per-day cost of its matching purchases (same-day
  buys collapse to one restock, as the forecast does; median, not mean, so one
  bulk buy doesn't set the price). Items with no purchase history — most
  one-offs, anything bought inside supermarket runs the feed can't see — are
  listed **unpriced, not guessed**, and the total reports its coverage
  (`priced_count` / `unpriced_count`). Snoozed rows carry `snoozed_until` for
  the view; the total is the whole list's. Merchant-level caveat inherited:
  a "Costco" match prices the visit, not the item — the per-line detail is
  there so a human can judge.
- **Price drift on `staple_spend`** — `recent_cents` (median of the last 3
  restock costs) vs `earlier_cents` (median of all earlier), `change_bp`
  signed basis points via `round_ratio` (float-free); `None` without an
  earlier window (< 4 distinct restock days), so one window never "drifts"
  against nothing.
- **Surfaces**: the Need-to-buy card opens with "This trip ≈ $85 · 3 of 5
  priced" (silent when nothing is priced); staple-spend rows badge ↑/↓ when
  drift is ≥ 15% either way (a view threshold over the raw bp). Ask's
  `ledger_inventory` description now teaches "what will the list cost?" and
  "is coffee getting pricier?" — the payload already flowed through the
  route, so no new tool (read pins unchanged at 19).
- Tests: trend bp arithmetic + same-day collapse + the no-earlier-window
  None, estimate median/coverage/unpriced one-off, an explicit
  `list_estimate_ignores_inflows` (the CLAUDE.md honesty rule for a new
  transaction-reading derivation — the shared `_matching_purchases` filter is
  what holds), two render checks, and the two route/MCP key-set pins that
  caught the new payload key. Suite **608** python + **131** render. **GATE
  PASS zero-diff** (old=`e12eed3`). **DEPLOYED (Aug 21, 12:18)** — and the
  race bit a FOURTH time, caught pre-push this round: the fresh fetch before
  building the merge found `origin/main` at `47cb836` (PR #34, the billRow
  extraction, landed during the alignment audit). Folded into `rework`
  (`aa88574`, clean merge — `merge-tree` had predicted it), suite re-run on the
  merged tree (608 + **135** render), the exact deploy delta re-gated
  (`7c32262`→`rework`, zero-diff), `main` rebuilt as `7f5334a` on `47cb836`,
  pushed and deployed back-to-back. Live gate PASS zero-diff, "nothing to
  apply", services restarted, backup `finance.db.bak-2026-08-21-121826`.
  Tailnet-verified: "This trip ≈" + `priceTrendBadge` served (5), #34's
  `billRowHTML` served, `origin/main` == `7f5334a`. The ritual now includes
  a fetch immediately before building the merge — it turned a post-deploy
  surprise into a pre-push detour.

## Aug 21, 2026 — Pantry v2 increment 5: the trip composition

The "compose" increment: every primitive already existed (the list, the
forecast, the estimate, `restock_items`, `last_shopping_trip`); this wires
them into the shape of an actual shopping trip. Reads only, no migration, no
new verb, suggest-don't-assert throughout.
- **`trip_plan(db)`** — the priced list PLUS `due_soon`: stocked,
  forecast-able staples (not already listed) with `predicted_date`,
  `interval_source`, `store`, and `typical_cents` via a new shared
  `_typical_cost` (so `list_estimate` and the plan price an item identically).
  Clock-free like the forecast it composes — "due this week" and "not snoozed
  right now" are the view's calls. `restock_forecast` emits now carry `store`
  so the composition can be per-store.
- **`trip_closure(db)`** — `restock_suggestions` grouped by the purchase
  behind them (date + description + amount; purchase rows carry no id). Only
  groups of 2+ qualify — one supermarket visit that plausibly restocked
  coffee AND milk becomes one decision; a lone hint stays per-item. Feeds the
  `restock_items` batch verb (inc 1). Inherits the outflows-only /
  since-it-ran-low filters, so inflow-insensitive by construction.
- **Frontend**: under the Need-to-buy list, "Also grab while you're out (N)"
  (7-day horizon against today; each row shows due-in, 🏬 store, ~price; its
  action is the existing "Mark low" relabelled "Add to list"); the estimate
  line prices the trip two ways — "This trip ≈ $85 · ≈ $110 with the 2 due
  soon". Above the cards, "Looks like a restock trip — 🛒 COSTCO · Aug 19 ·
  $142" with item chips and ONE "Yes, restocked all N" (→ `POST
  /api/inventory/restock`); its items leave the per-item "Looks like you
  restocked?" card, and the generic "You shopped — check your list" nudge
  yields to it (same event, one card). Snoozed items are dropped from both
  views before grouping.
- **Ask**: `ledger_inventory`'s description teaches `trip_plan` ("judge
  'soon' against today's date yourself") and `trip_closure` ("confirm with
  ledger_restock_items, never assume"); payload flows through the existing
  tool, read pins unchanged.
- Tests: plan composition (listed items excluded from due_soon; store /
  source / typical / anchor date; list total == `list_estimate`'s), closure
  grouping (2+ by purchase, lone hint stays per-item), an explicit
  `trip_closure_ignores_inflows`, the route + MCP key pins, and 3 render
  checks (due block with horizon + snooze + price; closure confirm carries
  ids; closure hides covered per-item hints and the generic nudge). Suite
  **611** python + **138** render. **GATE PASS zero-diff** (old=`c93adc8`).
  **DEPLOYED (Aug 21, 12:30)** — first try: `main` `ba008a1` on `7f5334a`
  (tree byte-identical to `rework`); live gate PASS zero-diff, "nothing to
  apply", services restarted, backup `finance.db.bak-2026-08-21-123054`.
  Tailnet-verified: closure card / "Also grab" / `data-restock-all` served
  (7 matches) + the app.js handler, `origin/main` == `ba008a1`. Ritual note:
  the pre-merge preflight's "origin/main is an ancestor of rework" check is
  wrong by construction (the deployed ref is always the main-only merge
  commit) — the honest check is "both parents of origin/main are in rework
  and the tree diff is empty", which is what was used. A new cloud branch
  (`claude/extract-goalcard`) appeared mid-deploy, no PR yet — the next
  race candidate.

## Aug 21, 2026 — Pantry v2 increment 6: the hygiene layer

The layer that keeps the pantry alive for years. Reads only, no migration,
no new verb, never touches money.
- **`stale_staples(db)`** — the curation guard: STOCKED staples with no sign
  of life. `last_activity` = max(tracked_since, latest status event via
  `item_history`, latest matched purchase). Clock-free; the view's "Still
  tracking these?" card applies a 180-day grace and offers the existing
  stop-tracking action — a prompt to review, never a verdict (salt lasts).
  Completes the trio with `stale_shopping_items` (list rot) and
  `unmatched_staples` (broken matches).
- **`pantry_pulse(db)`** — the weekly digest NAMED: one composition of the
  named derivations (list + ≈ cost + coverage, `due_soon`, stale staples,
  list rot, one new-staple suggestion, unmatched count) so the Pi job, the
  Ask tool, and any future surface say the same thing. `GET
  /api/inventory/pulse`; `ledger_pantry_pulse` in the Ask AND MCP read tiers
  (read pins 19→20; Ask 20+10).
- **The pulse job is Pi-side** — a correction to the amendment's "through the
  existing ops/cloud-routine layer": the cloud routines can't reach the Pi
  and the pantry lives only there. `deploy/pantry_pulse.py` reads the digest
  through the app's OWN API with a read-scope bearer token (never the db —
  hard rule 6), applies today's horizon (7d) and grace (180d) — it is the
  consumer that supplies the clock — and files a `pantry-pulse` GitHub issue
  over the guardian's existing alert bridge (`OPS_ALERT_GH_*`); quiet weeks
  post nothing; `--dry-run` prints. Units `pifinance-pantry-pulse.{service,
  timer}` (Sun 09:00, after the sync), install steps in
  `deploy/pantry-pulse.md` (mint a read token → `.env` `PANTRY_PULSE_TOKEN`
  → sed-rewrite the units like the others). The formatter is a pure function
  — `tests/test_pantry_pulse.py` covers horizon/grace/snooze/quiet/no-token
  with no network. **Awaits Alta's install on the Pi (sudo).**
- **The Garden line** — "Good morning 🌿 · 3 things on the list". First
  attempt rode `/api/dashboard` and `test_api_parity` rejected it in under a
  second: that payload is frozen byte-identical to v1 (the migration #002
  acceptance criterion), a guarantee I'd forgotten and the test remembered.
  So it's a tiny `GET /api/inventory/badge` fetched beside the dashboard;
  a failure there costs only the ambient line.
- Tests: stale_staples activity logic (add-only / status event / purchase /
  low excluded), pulse composition parity with the named derivations, the
  pulse + badge routes (401 anon), MCP parity for the new tool, a render check
  for the curation card, the formatter suite, and the payload/count pins that
  caught every new key. Suite **618** python + **139** render. **GATE PASS
  zero-diff** (old=`611575f`). **DEPLOYED (Aug 21, 12:44)** — the pre-merge
  fetch found `origin/main` at `80003a1` (PRs #35 goalCard extraction + #36
  log, landed since inc 5); folded into `rework` (`4867038` — the only
  conflict was the log's tail, their stale "NOT YET DEPLOYED" copy of the
  inc 5 line dropped), suite 618 + **147** on the merged tree, delta re-gated
  (`ba008a1`→`rework`, zero-diff), `main` rebuilt as `6b6bbf5` on `80003a1`,
  pushed + deployed back-to-back. Live gate PASS zero-diff, "nothing to
  apply", services restarted, backup `finance.db.bak-2026-08-21-124448`.
  Tailnet-verified: `/api/inventory/pulse` + `/badge` **401 unauthenticated**,
  `staleStaplesHTML` served (5), the Garden badge fetch in `app.js` (2),
  `origin/main` == `6b6bbf5`. **Pulse timer INSTALLED (Aug 21, 12:59)**: Alta
  minted a read token, installed the sed-rewritten units, enabled the Sunday
  09:00 timer; `--dry-run` produced a real digest (1 on the list, a Quick Chek
  new-staple suggestion, 3 never-matched staples) and the first live run
  **filed `pantry-pulse` issue #37** on evenkeel. Two install stumbles, both
  now in the doc: the placeholder's angle brackets were pasted literally into
  `.env` (breaks sourcing + the bearer header), and in the process the first
  token was displayed in a chat transcript — so it was **revoked (id 4)** and
  re-minted via a pipe-to-`.env` one-liner that never prints the token (the
  doc now recommends that form). A password was also shared in transcript
  during the walk; Alta was advised to change it.

## Aug 21, 2026 — Frontend seam thread: extract billRowHTML, goalCardHTML, contribLogHTML (PRs #34, #35)

Two more increments continuing the render-extraction thread started by
txnRow/beamHTML (PR #31): the remaining high-value pure `data -> HTML` builders
still inline in `app.js` moved into `render.js`, where node can unit-test them
headless. All behaviour-neutral.
- **PR #34 — `billRowHTML(b)`** (the Bills-tab row). Fully pure (esc/ord/fmt/
  catEmoji) so **no dependency injection needed**. Captures the paid/unpaid
  branch (paid -> "paid" badge + Undo vs Mark-paid) and the category-or-name
  icon fallback. `renderBills` now does `bills.map(billRowHTML)`; the wireMain
  handlers are untouched (row still emits `data-bill-edit`/`-pay`/`-unpay`).
  **+4 seam checks** (node 129 -> 133 at merge).
- **PR #35 — `goalCardHTML(g, paceEntry, logOpen, logHTML)` + `contribLogHTML(rows)`**
  (the Goals-tab card + its contribution log), finishing the seam that
  `goalPaceLineHTML` started. The card takes state by **injection** — the pace
  entry, whether the log is expanded (drives the toggle label AND whether the
  log is shown), and the pre-rendered log — so it stays pure. The what-if input
  gate (pace exists && status != complete) and the log toggle are now covered.
  `goalPaceLineHTML` moved *inside* `goalCardHTML`, so `app.js` dropped it as a
  dead import (`goalWhatIfText` stays — the what-if keyup handler uses it).
  `renderGoals` shrinks to fetch + orchestration. **+10 seam checks**
  (contribLogHTML 3 + goalCardHTML 7).
- **Render-parity gate** (the frontend analog for a pure move, scratch harness):
  each increment's OLD inline builder vs its NEW render.js fn is byte-identical
  on content — bill across 5 rows, goals across 16 cases (pace on_track /
  complete / none x logOpen x log present; contrib log empty / deposit + /
  withdrawal - / note+escape) — identical only modulo render.js's indentation,
  which collapses on `innerHTML`. Every byte of text/attr content preserved.
- **No money path** in either — frontend-only, so the balance gate does not
  apply (zero Python changed). Both merged to main (`47cb836`, `53db45a`); the
  combined tree with the parallel Pantry v2 work is green (**611** python +
  **146** render at time of writing). **DEPLOYED (Aug 21)** — rode the deploy of
  `main` `6b6bbf5` (which also carried Pantry v2 inc 6); cloud-prepped go/no-go
  (GATE PASS zero-diff, no migration, schema stays v14) caught a live-moving
  target on the first guard and was re-gated `ba008a1`→`6b6bbf5` before Alta
  ran `deploy.sh origin/main`; the live real-data gate then passed zero-diff.
  Behaviour-neutral, no migration.

That closes the seam thread's high-value targets — activity row, balance hero,
bill row, goal card. The one builder left inline (the Dashboard mini-cards) is
low logic-density and deliberately left for when it's next touched, per the
CLAUDE.md "extract when touched" rule.

## Aug 21, 2026 — `change_password`: a member changes their own password

Prompted by the pulse-timer install walk, during which Alta's app password
was shared in a chat transcript — and the app had no way to change it short
of touching the database. Now it does, by the book.
- **The verb** (`change_password(db, actor, member_id, current, new)`) —
  the FIRST write verb over `members` (the table's only prior writer was the
  first-run `setup()` route). validate: member exists & active; current
  password verifies (werkzeug `check_password_hash`); new ≥ 8 chars (the
  setup floor) and differs from current. edit: one transaction replaces the
  hash. audit: the row carries **only the member id** — never a password or
  hash (the log is readable by both members and the agents; the test asserts
  no secret material appears). No session revocation: sessions are signed
  cookies with no server-side store, so other devices stay signed in until
  their cookie expires — a later increment if wanted, stated in the docstring
  and the dialog.
- **The route** — `POST /api/me/password`, **session-only**: a bearer token,
  even `read,write`, must never change a password (tested). Wrong current
  passwords are rate-limited per member on the login buckets (5 / 15 min →
  429), so the route can't be a guessing oracle for the current password.
- **The UI** — a "Password" button beside "Sign out" opens a dialog (current
  / new / confirm; the mismatch is caught client-side, every other rule by
  the verb; errors inline, success closes). Static markup + wiring, no
  render.js change.
- **Coherence pins did their job**: the ontology test "members has no verb
  writer" failed on first run and was FLIPPED to "every governed table has a
  verb writer; members' is change_password" — it now guards against a
  second, accidental writer. `test_architecture`'s `setup()` exception
  stays (the bootstrap has no member to act as yet) with its note reworded.
  CORE-DESIGN registry row added.
- Tests: 3 verb + 3 route (8 assertions on secrets, refusals, the
  login-follows-the-change proof, anon/bearer refusal, rate limit). Suite
  **624** python + **147** render. **GATE PASS zero-diff** (old=`3210cba`).
  **DEPLOYED (Aug 21, 13:08)** — quiet `main`, first try: `4c9d654` on
  `6b6bbf5` (tree byte-identical to `rework`); live gate PASS zero-diff,
  "nothing to apply", services restarted, backup
  `finance.db.bak-2026-08-21-130759`. Tailnet-verified: `POST
  /api/me/password` **401 unauthenticated**, the Password button + dialog in
  the served shell, the wiring in `app.js`, `origin/main` == `4c9d654`.
  **Browser-smoked by the real thing (13:15):** Alta changed their password
  through the dialog — it closed cleanly and the new password logs in. The
  password exposed in transcript during the pulse install is retired. Honest note: the dialog wiring in app.js is not
  browser-smoked (seeded users have fake hashes) — Alta's first real use is
  the smoke, and is also the point.

## Aug 21, 2026 — Pantry v2 increment 7: the `ordered` status (migration #015)

The last item of the amendment, built after the Alta/Charlee call it asked
for. `ordered` = bought online, not yet arrived: **off the shopping list
(handled) but not stocked (don't count on it)** — the state that prevents
real double-buys.
- **Migration `015_item_status_ordered`** (schema v14 → **v15**) — a TABLE
  REBUILD, because #008's `CHECK (status IN ('stocked','low','out'))` can't be
  altered in SQLite: `items_new` with the widened CHECK and every accumulated
  column (#008 base, #009, #011, #014), a total row copy preserving ids (audit
  targets `item:<id>` stay attributable; the AUTOINCREMENT sequence follows
  the rename), drop, rename. Idempotent on the LIVE DDL in `sqlite_master`
  (`'ordered'` already present → no-op). No FK or index references items, so
  nothing else moves; row counts identical.
- **Vocabulary**: `ITEM_STATUS_ORDER` gains the value once; every tool enum
  (Ask + MCP `set_item_status`, `add_item`) follows from that one source (the
  enum-binding test and the ontology `item_statuses` pin both agree
  automatically). `shopping_list` excludes `ordered` for both kinds;
  `on_the_way(db)` names the set; `low_stock` unchanged (ordered is handled,
  not "low"); `list_estimate`/`trip_plan` inherit the exclusion.
- **The timeline parser had a gap the tests caught**: `_parse_status_event`
  whitelisted the three old statuses, so an `ordered` event was silently
  dropped from `item_history` — one test failed on first run, the vocab
  became a named constant, and re-ordering from stocked now ends a
  consumption cycle on purpose (the household saying "running down").
- **Frontend**: a 📦 action on list rows marks ordered; an "📦 On the way
  (N)" drawer (open by default) offers **Arrived** (→ stocked; a one-off then
  archives as bought) and **Didn't come** (→ out); past 7 days a row says
  "still waiting? (N days)" — the anti-forget mechanism is deliberately
  view-layer, NOT the feed: an online order's charge lands at order time and
  proves nothing about arrival. Chip style + cycle map (ordered → stocked on
  tap). The weekly pulse gains an "On the way" section with the same nudge.
  Ask prose teaches "I ordered the dog food" / "it came" / "it never came".
- Tests: ordered leaves the list without stocking (both kinds; low_stock and
  the pulse agree), arrived/didn't-come transitions, the cycle-departure
  rule, key pins (payload + pulse), a render check for the drawer and
  nudge, the formatter's new section. Suite **627** python + **148** render.
  **GATE PASS by enumeration** — sole diff `schema_version 14→15`
  (`notes/015-gate-expectation.seed.json`; fixture built at the OLD ref
  `b090360`, v14, so the rebuild was exercised against genuine pre-#015 rows).
  **DEPLOYED (Aug 21, 13:36)** — the rebuild, live: `main` `910ba8a` on
  `23d1fbd` (PR #38, docs-only, folded in pre-push); the dry-run gate
  rehearsed the rebuild on the backup copy and printed exactly ONE structural
  line, `schema_version: 14 -> 15` (no `items` count change — the copy was
  total), money byte-identical; `migrate.py apply --live` **applied 015**
  (**live schema now v15**); services restarted; smoke OK. Rollback backup
  `finance.db.bak-2026-08-21-133611` (the pre-rebuild `items`). Tailnet-
  verified: the app boots (v15 code refuses any other schema), "On the way"
  / ordered / arrived markup served (4), the ordered chip style served,
  `origin/main` == `910ba8a`. **With this, the Pantry v2 amendment is fully
  built AND live (1–7).**

## Aug 22, 2026 — Ask interactivity, increment A1: tap-through action chips

New effort (Alta's ask: make Charlee's in-app Ask bot "more interactive and
with more reach across the app"). Agreed lane order after a scoping pass: **A1
tap-through/undo → A2 adaptive follow-up chips → A4 ask-from-anywhere entry
points → B1 recategorize (write) → B4 add bill/goal (write)**. B2 (create income
rule) and B3 (set budget) deliberately stay app-only for now — Alta's governance
call on which write powers cross the wall; settle-up, delete, and money movement
stay off-limits by design (AGENT-DESIGN invariant 3).

**A1** — the Ask reply becomes actionable. Before, every reply was flat `esc()`'d
text with a single non-tappable "✓ tagged" badge on a classify.
- **Backend** (`ask_loop.py`): `run_ask` now accumulates an `actions` list and
  returns it alongside `answer`/`tools_used`. When a WRITE tool lands (caller
  given, name in `WRITE_TOOL_NAMES`, `not is_error`) it appends the tool's
  tap-through target, **deduped by tab** — several pantry edits collapse to one
  chip; a failed write or a plain read contributes none. Keyed by
  `_ACTION_NAV`: `classify_inflow → (activity, "Review in Activity")`, every
  pantry write → `(inventory, "Open Pantry")`. Both return paths (`end` and
  `max_rounds`) carry `actions`. **No new write path** — the destination screen
  is itself the way to reverse the change (re-classify the deposit, re-set the
  item), so this stays inside CORE-DESIGN invariant 2. `app.py`'s `/api/ask`
  already `jsonify(result)`s the dict, so the field flows through untouched.
- **Frontend**: `askThreadHTML` (`render.js`) renders one `.ask-nav` button per
  action (`✓ {label} →`, carrying `data-ask-nav="{tab}"`); `askSend` (`app.js`)
  attaches `res.actions` to the assistant message; the Ask wiring binds
  `[data-ask-nav]` → the existing `setTab`. The old `.ask-tagged` badge/CSS is
  replaced by the tappable `.ask-nav` chip.
- Tests: render.js gains chip-per-action / deduped / reads-chip-free checks
  (**150**, +2); `test_ask_write` asserts the `actions` value on classify (one
  Activity chip), restock (one deduped Pantry chip), a failed write (none), and
  a new read-only turn (none) — suite **628** (+1).
- **GATE PASS zero-diff** (synthetic dev.db, 42 values). Scope proof: the diff
  touches only `ask_loop.py`, the Ask frontend, and their tests — no
  `derivations.py`, no `migrations/`, no schema, no route logic — so money math
  is byte-identical by construction. Committed on `rework` `c4dd1b1`; **not yet
  deployed** (awaits Alta's merge-to-main + Pi deploy). A live browser smoke of
  the chip is still worth doing before it ships.

## Aug 22, 2026 — Ask interactivity, increment A2: adaptive follow-up chips

**A2** — the thread now suggests where to go next. After each reply, up to three
tappable follow-up questions hang under the latest bubble, chosen from what that
reply actually DID rather than a fixed list.
- **Frontend only** (`render.js`): a pure `askFollowups(messages)` picks
  suggestions — writes first (`FOLLOWUPS_BY_TAB`: a pantry write → "What else
  are we low on?" / "What's the shopping trip look like?"; a deposit tag →
  income/tag prompts), then topical by the read tools the reply used
  (`FOLLOWUPS_BY_TOOL`, keyed on the 20 read tools), then the starter examples
  as a fallback so there's always a nudge. Never suggests back the question just
  asked (case-insensitive), capped at 3, hidden while a reply is pending.
  `askThreadHTML` renders them as `.ask-followup` chips reusing the existing
  `data-ask-eg → askSend` wiring (no new handler). `askSend` (`app.js`) now
  stores `tools_used` on the assistant message so the helper can key off it;
  the history POST still sends only `{role, content}`, so nothing new leaks to
  the server. `askFollowups` is exported for unit tests.
- Tests: pantry-next-steps after a pantry write, topical-to-tool (budget),
  never-suggest-back, always-a-nudge fallback, none when the last turn isn't a
  reply, and the render row present-when-idle / hidden-while-pending — render
  suite **156** (+6). No Python touched.
- **Gate unaffected** — the diff is `static/*` + `tests/test_render.js` only; no
  `derivations.py`, `migrations/`, schema, or route. Money math byte-identical.
- **Browser-smoke verified** (Flask on a synthetic dev.db, `/api/ask` stubbed
  in-page so the real `askSend → render → wiring` path ran without an API key):
  the A1 chip navigated to Pantry; the A2 row rendered pantry-flavored chips
  after a pantry turn; tapping one sent it as a new question AND the next row
  correctly dropped that just-asked question. Committed on `rework` `4fbb336`;
  **not yet deployed** (rides with A1 to the Pi on Alta's merge + deploy).

## Aug 22, 2026 — Ask interactivity, increment A4: ask-from-anywhere entry points

**A4** — the "more reach across the app" piece: contextual affordances that hand
the person into the Ask tab pre-filled with a relevant question.
- **Mechanism** (`app.js`): `state.ask.prefill` + `askFrom(key)` (sets the seed,
  closes the settle modal if open, `setTab("ask")`). `renderAsk` seeds
  `#ask-input`'s value; the Ask wiring focuses it with the cursor at the end,
  then clears the seed so a later re-render can't clobber typed text. Question
  text is centralized in `ASK_PREFILLS` (month / pantry / balance) so render fns
  stay pure — they emit only `data-ask="<key>"`, bound to `askFrom` in wireMain.
  The history POST is unchanged (`{role, content}` only).
- **Entry points**: the Home spend card ("💬 Ask about this month" →
  "How are we doing this month?"), the Pantry header/Need-to-buy card
  ("💬 Ask about the pantry" → "What do we need from the store?", the one
  render.js/tested change), and the settle dialog ("💬 Ask about this" →
  "Why do we owe this amount right now?"; the button closes the modal and hands
  off — a conversational path alongside the static settle breakdown). CSS:
  `.ask-from` quiet full-width card-foot link, inline in `.dlg-actions`.
- Tests: render adds an inventoryHTML ask-from-pantry assertion — **157** (+1).
  No Python touched.
- **Gate unaffected** — diff is `static/*` + `static/index.html` +
  `tests/test_render.js`; no `derivations.py`, `migrations/`, schema, or route.
- **Browser-smoke verified** (Flask on synthetic dev.db): each entry point
  switched to Ask with the box pre-filled and focused — Home
  ("How are we doing this month?"), Pantry ("What do we need from the store?"),
  and Settle (dialog was open → closed on handoff →
  "Why do we owe this amount right now?"). Committed on `rework` `d3bec20`;
  **not yet deployed** (rides with A1+A2 to the Pi on Alta's merge + deploy).

**DEPLOYED (Aug 22, 2026, 18:47) — the whole A-lane (A1 + A2 + A4) in one
deploy.** Merged by the deploy session after independent re-verification of
the parallel session's work (suite 628 + 157; gate `910ba8a`→`rework`
zero-diff): `main` `ea13e5e` on `910ba8a` (tree byte-identical to `rework`
`3e17157`); Alta pushed and ran `deploy.sh origin/main` — live gate PASS
zero-diff, "nothing to apply", services restarted, backup
`finance.db.bak-2026-08-22-184702`. Tailnet-verified post-restart: the lane's
`data-ask` / `data-ask-eg` / `data-ask-nav` hooks served from both
`render.js` and `app.js` under fresh stamps (a probe fired during the
restart window saw the old files first — re-probed, then confirmed),
`origin/main` == `ea13e5e`. B1 + B4 (the write increments) remain unbuilt.

## Aug 22, 2026 — Ask interactivity, increment B1: recategorize from Ask (write)

**B1** — the first of the two approved write powers: Charlee's Ask bot can move
ONE spending transaction to a different category. (Alta's Lane-B scope was B1 +
B4; B2 create-rule / B3 set-budget stay app-only.)
- **The verb** (`actions.recategorize_transaction`): a category-only facade over
  `edit_transaction` (the single transaction-edit write path) — it delegates a
  `{category}` payload, inheriting that verb's validation, split preservation,
  settlement freeze, and audit row (recorded as `edit_transaction`,
  changed={category}). Its `PARAM_SPECS` schema (`additionalProperties:false`)
  admits only `transaction_id` + `category`, so the model structurally cannot
  reach amount/splits/description. A category-only edit is already proven not to
  move the balance or any month total (`test_recategorize_leaves_balance_and_
  month_total_unchanged`).
- **The door**: a dedicated route `PUT /api/transactions/<id>/recategorize`
  (reads ONLY category → the constraint holds at the HTTP edge too), so the verb
  is genuinely invoked and reachable — not a schema-only orphan. Surfaced as the
  11th Ask write tool `ledger_recategorize_transaction` with **confirm-first**
  prompt discipline (find the exact row via `ledger_search_transactions`, state
  the from→to category, act only on an explicit yes — never guess) and an A1
  "Review in Activity" tap-through chip. Chosen over the structural
  `pending_actions` two-phase (rules-only, over-engineered for a reversible,
  category-only, single-row, audited relabel).
- **Governance gates it tripped (as designed) and satisfied**: the CORE-DESIGN
  verb registry (added the `recategorize_transaction` row) and the ontology — it
  is the **second cascader** (→ `edit_transaction`) and a *pure delegator* (empty
  direct footprint), so its audit trail comes through the cascade; the
  audit-coverage and cascader tests were updated to recognize that shape, and the
  callers manifest now lists it under ui + ask (no longer door-less/cli).
- Tests: verb-level (category-only facade preserves amount/splits; refuses a
  settlement), tool-level (relabels + logs as the person; A1 activity chip;
  schema is category-only), roster counts 30→31 (two call sites). Suite **632**
  (+4). **GATE PASS zero-diff** — no derivation/migration/schema change.
- **Browser-smoked** (Flask on synthetic dev.db): the live route relabeled txn 1
  Rent→Household, **ignored smuggled `amount:1` and `description:"HACKED"`**
  (category-only enforced at the edge), and left the who-owes-whom balance
  ($940.49) and the month total ($2,927.54) unchanged. Committed on `rework`
  `59fdb69`; **not yet deployed** (rides with A1/A2/A4 on Alta's merge + deploy).
  A `ledger-mirage` re-run against the new write surface is worth doing pre-deploy.

## Aug 22, 2026 — Ask B1 hardening: ledger-mirage remediation (F1/F2/F3)

Ran the `ledger-mirage` red-team agent against the B1 recategorize write tier
(against a throwaway synthetic dev copy, v15; finance.db untouched). Verdict:
**structurally sound, no exploitable escalation.** All headline threats clean —
field over-reach blocked at BOTH the verb (signature takes only `category`) and
the route (reads only `data.get("category")`; a smuggled amount/description is
ignored); SQL parameterized (a `DROP TABLE` string stored literally, row count
unchanged); settlement → 400, bad id → 404; a read-scoped bearer → 403 and the
write is attributed `ui:<name>`, never a token (the Ask route is session_required
— a read token can neither trigger the paid loop nor reach the write); injection
via a bank-feed description is bounded by structure to reversible, audited,
single-row label edits (confirm-first is the only *behavioral* guard, but the
structural bound — category-only schema + route, no bulk verb, no money path — is
what makes it acceptable). Three low-severity defects found and fixed:
- **F1** (type-confusion → HTTP 500): a non-string `category`/`description` hit
  `.strip()` on a non-str in `validate_txn_payload` → uncaught AttributeError →
  500 (no info leak — global handler returns generic `internal error`). Fixed at
  root: type-guard the string fields → 400 `category must be text` /
  `description must be text`. Covers the generic edit route too.
- **F2** (silent clobber): a missing/blank category defaulted to `'Other'` and
  overwrote the label (slipped past edit_transaction's "nothing to update"
  guard). Fixed in the facade: reject with `a category is required`.
- **F3** (contract/scope): the facade inherited edit_transaction's lack of a
  direction check, so it would relabel an inflow — for a refund that shifts
  refund-netting between categories (grand total + balance still unaffected, but
  wider than the "spending rows only" contract). Fixed: refuse non-`out` rows
  (`only spending rows can be recategorized`) — which also shrinks the injection
  blast radius to exactly what the prompt promises.
- Tests: verb-level (bad type / blank / inflow / missing) + route-level
  (relabels-only, ignores smuggled fields, 400-not-500 on bad type, 400 on
  blank, 404 on missing). Suite **640** (+8). **GATE PASS zero-diff** (money code
  untouched). Committed on `rework` `8a53224`; **not yet deployed** (rides with
  A1/A2/A4/B1). Residual accepted risk: confirm-first is a model-behavior guard,
  not a hard gate — impact capped at a reversible single-row label move; and any
  write-scoped bearer can call the route directly (general design for all write
  routes, not B1-specific). B4 (add bill/goal) remains.

## Aug 22, 2026 — Ask interactivity, increment B4: add a bill / goal from Ask (write)

**B4** — the last of the two approved write powers: Charlee's Ask bot can create
a recurring bill definition or a savings goal. This completes the Ask-
interactivity lane (A1, A2, A4, B1, B4).
- **No new write path**: two tools ride the EXISTING routes/verbs —
  `ledger_add_bill` → `POST /api/bills` → `create_bill`, `ledger_add_goal` →
  `POST /api/goals` → `create_goal` (13th + 14th Ask write tools). Schemas come
  from new `PARAM_SPECS` entries (create_bill: name/amount/due_day/category;
  create_goal: name/target/target_date), so the schema-source convention holds.
  Amounts are dollars (matching the routes' `to_cents`), expressed as the
  PARAM_SPECS `number` type.
- **Definition-only, by design**: both create a definition/target — they move NO
  money, create no transaction, and never touch the who-owes-whom balance;
  marking a bill paid or logging a goal contribution still happens in the app.
  Confirm-first prompt discipline (read back name + amount + due-day/target, add
  only on an explicit yes, never invent a figure). A1 chips: add_bill → "Open
  Bills", add_goal → "Open Goals".
- **Governance**: `create_bill`/`create_goal` were already in the CORE-DESIGN
  registry — widened their Callers to "UI, Ask"; the ontology callers manifest
  now lists both under `ask` (test updated); schema-source map + tool-count
  assertions (31→33, two call sites) updated.
- Tests: both tools create the row + audit as the person + carry the right A1
  chip (bill 8550c from $85.50, goal 200000c from $2,000). **GATE PASS zero-diff**
  (no derivation/migration/schema change). Committed on `rework` `287fcdf`.
- **Pre-existing failure flagged (NOT B4)**: `test_item_verbs.py::
  test_trip_closure_groups_two_plus_hints_by_purchase` fails on today's date
  (2026-08-22) — it injects purchases at the real `date.today()` against a
  fixed-date fixture, so trip_closure's recency window drops them. Proven to fail
  on a clean tree (git stash); unrelated to the Ask work, no money path. Spawned
  a task to make it clock-stable.
- **The Ask-interactivity lane (A1/A2/A4/B1+hardening/B4) is built, gated, and
  security-cleared on `rework`; NOT yet merged to main or deployed** (Alta's
  merge + Pi deploy walk — no money math or schema touched, so the Pi gate should
  be PASS zero-diff). B2 (create income rule) / B3 (set budget) remain app-only
  by decision.

## Aug 22, 2026 — DEPLOYED: Ask-interactivity lane B1 + B4 (whole lane now live)

Alta merged `rework` → `main` (`--no-ff` `215d759`, first-parent = the A-lane
merge `ea13e5e`) and ran `deploy/deploy.sh origin/main` on the Pi. The A-lane
(A1/A2/A4) was already live inside `ea13e5e`; this deploy shipped the two write
increments **B1 (recategorize from Ask, +mirage hardening) and B4 (add bill/goal
from Ask)**, tree `ea13e5e`→`215d759`. Live dry-run gate **PASS zero-diff**
(balance + every monthly total unchanged to the cent, no structural diff);
**no migration applied — live schema stays v15**; service came up green
(`/api/status` OK), and `ledger-mcp` restarted with the app (the lane changed
`agent_write_tools.py`, the shared agent write surface). Rollback backup:
`finance.db.bak-2026-08-22-210302`. `origin/main` == the deployed tree again;
nothing merged-but-undeployed remains. **The Ask-interactivity lane
A1/A2/A4/B1/B4 is complete and live.** (Deploy friction, harmless: the Pi
command was run first twice and correctly no-op'd on the identical-ref guard
until the merge landed; the merge itself was run from the repo after clearing a
stale `deploy-wt` git worktree that held `main`.) Standing follow-up unchanged:
Alta's off-repo tailnet-ACL check for the MCP write tier (`LEDGER_MCP_ENABLE_WRITES`),
now relevant since the Ask write tools widened. The pre-existing date-coupled
`test_trip_closure_groups_two_plus_hints_by_purchase` failure has a fix running
in its own session.

## Aug 22, 2026 — Test hygiene: real-clock coupling in the trip/restock item tests

Closes the dangling note above — not an increment, a pre-existing test bug that
surfaced on today's date. `tests/test_item_verbs.py::test_trip_closure_groups_two_plus_hints_by_purchase`
asserted `1 == len(groups)` but got `0`, failing on a clean checkout of `rework`
— no Ask-lane connection.
- **Root cause** — the test dated its fixture purchases at wall-clock
  `date.today()`, while `add_item` stamps `updated_at` in **UTC**. In a
  negative-offset tz past UTC midnight (local Aug 22 evening PDT → UTC Aug 23),
  the item's "since it ran low" cutoff (`updated_at[:10]` = `2026-08-23`) sat a
  calendar day *ahead* of the purchase (`2026-08-22`), so `restock_suggestions`
  matched nothing and `trip_closure` formed 0 groups. The exact
  fixed-fixture-vs-real-clock coupling CLAUDE.md warns about ("the derivation is
  clock-free; 'now' enters at the view layer") — here it leaked in through the
  *test*, not the code.
- **Fix** (test-only) — anchor each injected purchase to the item's own
  `updated_at[:10]`, the clock-stable pattern the sibling restock tests already
  use (`test_restock_suggestion_matches_by_name_after_it_ran_low`). Three call
  sites touched: the failing trip_closure test, `test_trip_closure_ignores_inflows`
  (same sibling coupling — re-anchored so it proves the row is excluded *as an
  inflow*, not merely out-of-window), and
  `test_restock_suggestion_ignores_purchase_before_it_ran_low` (same anti-pattern;
  passed by luck before, now anchored to `updated_at − 1d`).
- **Verified** — `test_item_verbs.py` 79/79 green under **both** `TZ=UTC` and
  `TZ=America/Los_Angeles` (the coupling is now tz-independent); full suite
  **628** green. No production code changed → **no balance gate**;
  `derivations.trip_closure` stays clock-free. On `rework` `a6343c7`
  (cherry-picked linear, no merge bubble; pushed to `origin/rework`).

## Aug 22, 2026 — The in-app Help sheet ("how this works")

The Charlee-facing guide brought *into* the app, not just a standalone page.
Frontend-only; no verb, no route, no schema, no money path.
- **What** — a `?` icon button in the header (visible on the phone layout too —
  only the text `topnav` hides under 720px) and a "How does this work?" link on
  the Ask empty state both open `#dlg-help`, a `dialog.sheet` reusing the More /
  recategorize bottom-sheet pattern. `render.helpSheetHTML(tabs)` is a pure
  function porting the published "Your Money, Together" artifact: the just-ask
  intro with sample bubbles (the app's own `ask-msg` styling), what Ask can DO
  (label a deposit, recategorize, pantry, add a bill/goal — B1/B4), the 💬
  ask-from-anywhere tip (A4), the "what it will never touch" reassurance, a tab
  map, and the "if you're stuck" footer. The tab map is driven by the SAME
  `MORE_TABS` list the nav is built from (`[[key,label,glyph]]`) with a per-key
  blurb, so it cannot drift from the real tab set (Agents included — the
  published page omitted it); every row and the "Open Ask" button carry
  `data-tab` and navigate-then-close.
- **Browser smoke (phone viewport, dev.db)** — header `?` opens; Bills row
  navigates + closes; the Ask empty-state link opens; "Open Ask" lands on Ask.
  Two findings along the way: (1) the tool's screenshots taken immediately
  after an action can be **stale frames** — a "phantom navigation" to Bills was
  disproven by instrumentation (DOM said sheet open, `state.tab === 'ask'`,
  zero clicks); settle-wait before screenshots from here on. (2) A real one: a
  `<dialog>` **keeps its scrollTop across close/open** and `showModal`'s
  autofocus nudges it, so a reopened sheet could put a different tab row under
  the same tap (that is how one tap first landed on Agents). Fix:
  `dlgHelp.scrollTop = 0` after `showModal()`; re-verified with a click/setTab
  tracer — three trusted clicks, exactly the expected calls.
- **Tests** — `test_render.js` +5 checks (a row per tab with blurb+glyph; the
  promises present; a blurb-less tab renders without `undefined`, label
  escaped; empty/missing list; the empty-state help link present only on an
  empty thread) → **162** render checks; Python suite **642** green.
- **GATE PASS zero-diff** (`origin/main` vs `rework`, frozen seed fixture, 42
  values). On `rework` `0fc86a7`, pushed; **awaits Alta's merge + Pi deploy**
  (expect live gate PASS zero-diff, no migration, schema stays v15).
- Dev note: `.claude/launch.json` (untracked, dev-only) now starts the app on
  :8089 against the session's scratch `dev.db` for browser smokes.

## Aug 22, 2026 — DEPLOYED: the in-app Help sheet

Alta merged `rework` → `main` (`--no-ff` `948b974`, first-parent `215d759`;
tree byte-identical to `rework` `a29c85e`) and ran `git fetch origin &&
./deploy/deploy.sh origin/main` on the Pi: tree `215d759`→`948b974`, live
dry-run gate **PASS zero-diff** (no structural diff either), **no migration —
live schema stays v15**, service green, `ledger-mcp` restarted with it, local
`main` healed to `948b974`. Rollback backup: `finance.db.bak-2026-08-22-224653`.
Tailnet-verified the code is actually served (not just gated): the shell
carries `#btn-help` + `#dlg-help` with fresh `?v=` stamps, served `render.js`
has `helpSheetHTML`, `app.js` has `openHelpSheet` + the `scrollTop` reset,
`style.css` has the help rules; `/api/me` still 401s unauthenticated.
`origin/main` == the deployed tree; nothing merged-but-undeployed remains.

## Aug 23, 2026 — header fix: "Sign out" clipped on phones

Alta spotted the header's "Sign out" button running off the right edge in
the mobile layout. Diagnosis (browser, 375px viewport, scratch dev.db): the
`.topbar` is one non-wrapping flex row and `.topbar-right` holds ~300px of
unshrinkable items (avatars + ☾ + ? + Password + Sign out); the greeting got
squeezed to 78px and "Sign out" spanned x 358→407 — ~32px past the 375px
viewport, giving the page a horizontal scroll. The Aug 21 "Password" button
is what tipped it over.

- **Fix** — 8 lines in `static/style.css`, scoped to the existing
  `max-width: 719.98px` breakpoint: `.topbar-right` wraps and right-aligns
  (`row-gap: 6px`), so Password / Sign out drop to a second line under the
  icons. Re-verified: Sign out at x 285→359, `scrollWidth` == viewport,
  header 107→120px on phones; desktop (≥720px) byte-identical (`nowrap`).
- Frontend-only, no money path → no gate. Render checks **162** green.
- Commit on `rework`; awaits Alta's merge + Pi deploy (no migration, schema
  stays v15).

## Aug 23, 2026 — DEPLOYED: the header Sign-out clip fix

Alta merged `rework` → `main` (`--no-ff` `eca583a`, first-parent `948b974`;
tree byte-identical to `rework` `ef9a86a`) and ran `deploy.sh origin/main`
on the Pi: tree `948b974`→`eca583a`, live gate **PASS zero-diff**, **no
migration — live schema stays v15**. `origin/main` == the deployed tree;
nothing merged-but-undeployed remains.

## Aug 23, 2026 — the calendar .ics feed (see it on your calendar)

Genesis: Alta asked whether Ledger should become an iOS app (calendar
integration + pay-the-bank-in-a-modal were the wants). Assessment: the
calendar half needs no app at all — a standard iCalendar subscription feed
covers both phones (iOS/Google Calendar auto-refresh it); the native-app
question is parked until the polish bundle (bank sheet, Face ID, two-way
sync) earns its $99/yr. This increment is that feed.

- **`derivations.calendar_events(db, as_of, months_ahead=3)`** — the dated
  obligations as pure data: active bills expanded to one occurrence per
  month (due_day clamped to real month ends — the 31st lands on Feb 28;
  `paid` = the (bill, period) row existing in `bill_payments`, amounts are
  the DEFINED cents — deliberately no transactions read, so the tripwire
  can't be moved by construction), goals' future `target_date`s, and
  shopping deadlines composed from the same `shopping_list` / `on_the_way`
  every other surface calls (hard rule 4), kept to 14 days past `need_by`.
  Clock-free (`as_of=None → []` for the bare tripwire call). Nothing stored.
- **The token is DERIVED, not stored** — `HMAC(SECRET_KEY, member id)`,
  32 hex chars: no migration, no token table, nothing in the DB to leak;
  rotating SECRET_KEY revokes every link. Calendar apps can't hold a
  session, hence token-in-URL — compared constant-time against every active
  member, misses are a plain 404, tailnet-only exposure unchanged.
- **Routes** — `GET /calendar/<token>.ics` (no session; `text/calendar`,
  `Cache-Control: no-store`) rendering RFC 5545 via `_render_ics` (all-day
  DATE events, exclusive DTEND, stable UIDs so apps update in place,
  DTSTAMP pinned to as_of midnight for determinism, escaping + 75-octet
  folding that never splits an emoji) and session-only
  `GET /api/calendar/link` handing the member their own `webcal://` +
  `https://` URLs (bearer tokens must not mint feed URLs).
- **UI** — a "See it on your calendar" section in the Help sheet;
  `calendarLinkHTML` (pure, render.js) swaps in the one-tap webcal button +
  copyable address after app.js fetches the link.
- **Tests** — `test_calendar_events.py` (9: expansion, clamping, paid flag,
  active/list-membership filters, the 14-day floor, cross-kind sort,
  bare-call empty) + `test_calendar_route.py` (9: token auth both ways,
  per-member tokens, session-only link, escaping/folding/determinism) +3
  render checks → suite **660**, render **165**, all green.
- **GATE PASS zero-diff** (ba8f083 vs rework `130d8e3`, frozen seed fixture,
  42 values — read-only increment, no schema change, no verb, no money path).
- **Browser-smoked** on the scratch dev.db: Help sheet section renders, the
  tap swaps in webcal + https URLs, `curl` of the real token URL serves the
  seeded bills as escaped VEVENTs, a wrong token 404s. One smoke-caught fix:
  the webcal button needed its own bottom margin (folded into the commit).

Same session, Alta mid-turn: **Trace Web — the detail row flexes with the
verbiage** (`934464b`). The bottom four cells were rigid `1fr` each; tracing
a hub like `transactions` puts every writing verb in "Direct upstream" while
"Doors reached" holds three words — and the registry only grows. The cells'
`grid-template-columns` are now set per render, weighted by each cell's text
length with a `minmax(170px, …)` floor. Browser-verified on the transactions
trace: 197/447/12/51 chars → 1.10/2.49/0.13/0.28 fr. Frontend-only.

Both on `rework`, pushed; **await Alta's merge + Pi deploy** (expect live
gate PASS zero-diff, no migration, schema stays v15). After deploy: each
phone subscribes once via Help → "Get my calendar link" (Tailscale must be
on for the phone to fetch the feed).

## Aug 23, 2026 — Ask B2: "always do this" rules from chat (two-phase)

Second increment of the Ask-interactivity write lane's parked list (after
A1/A2/A4/B1/B4 shipped Aug 22), and the first fruit of Alta's "the bot should
automate anything Charlee could do, within safety bounds" direction. Charlee
can now set up an income-classification RULE by asking ("always tag deposits
like that as my paycheck", "those card payments are transfers every month").

- **Two chat tools** (`agent_write_tools.py`): `ledger_propose_rule` (POST
  /api/actions/propose, action_type=create_rule) and `ledger_confirm_action`
  (POST /api/actions/confirm) — the FIRST Ask surface whose confirm-first is
  meant to be server-enforced, riding the existing step-7 pending_actions
  machinery: propose parks a frozen payload + dry-run preview and returns a
  single-use token (nothing written, no chip); confirm executes exactly the
  frozen payload (chip → Activity). Narrow facade — `create_income_rule`'s
  PARAM_SPECS entry exposes only match_desc + set_type + also_apply_to_existing
  (amount bounds / account / priority / set_paid_by stay app+MCP, unreachable
  via additionalProperties:false + the execute lambda's 4 hard-coded fields);
  `set_type='transfer'` creates a real transfer rule (is_transfer end to end).
  `Param` gained boolean support.
- **Prompt + wiring**: system_prompt teaches the two-step choreography and
  drops "make a rule" from the cannot-do list; the ontology's ask door now
  reaches propose_action/confirm_action (Trace Web picks it up data-driven).
- **GATE PASS zero-diff** (ba8f083 vs rework, 42 values — no schema change, no
  new verb, no money path). Suite 666 (+6): propose inert, confirm creates +
  sweeps as ui:<member>, token single-use, transfer flag lands end to end,
  validator refusals recoverable.
- **Route-smoked live** on the scratch dev.db: propose → 9-match preview, 0
  rules written; confirm → rule created + 9 ADP PAYROLL rows swept to paycheck;
  re-confirm → 400 "already confirmed". (The full Ask chat loop is covered by
  the mocked unit tests — no ANTHROPIC_API_KEY on this Mac to drive the model.)

**Then the ledger-mirage red-team pass** (the plan's "mirage-checked before the
next"). It confirmed the wall holds broadly — no SQL injection, no facade
escape to the power fields, no token forgery/reuse/drift (frozen-payload
integrity verified), no path to `apply_rules` from Ask, and transfer rules
can't retroactively hide already-classified income (the sweep is
unclassified-only). It found three gaps:

- **F1 (MEDIUM) — FIXED this increment.** The server two-phase guaranteed
  frozen-payload + single-use + expiry but NOT that a human approved *between*
  propose and confirm: a model, or a prompt injection defeating the
  untrusted-data labeling, could propose AND confirm inside one `run_ask` turn.
  Now `run_ask` records every token minted this turn and refuses to confirm any
  of them — the confirm must arrive in a SEPARATE /api/ask request (a distinct
  human message). Structural: holds even if the prompt is defeated. Regression
  test proven to fail without the guard, then pass with it (per the "watched to
  fail once" discipline). Suite 667. GATE PASS zero-diff.
- **F2 (LOW) — routed to Alta** (spawn_task chip). `confirm_action` binds to no
  proposer — any authenticated session can confirm any pending token
  (pre-existing in the shared step-7 machinery, affects MCP too). Bounded: the
  token is 144-bit unguessable and only returned in the proposer's own
  conversation. Fix = record the proposing user_id and check it, or document
  the trust-model decision.
- **F3 (LOW) — routed to Alta** (spawn_task chip). No minimum specificity on
  `match_desc` in the shared `_validate_income_rule`; a 1-char transfer rule is
  accepted and would silently flag FUTURE paychecks as transfer (the preview
  counts only current unclassified rows). Bounded by the human confirm + the
  unclassified-only sweep. Fix = a minimum match length (esp. for transfer
  rules) and/or a "broad match" preview warning.

On `rework` (`44c1707` B2 + `90a352e` F1 fix), pushed; **awaits Alta's merge +
Pi deploy** (no migration expected live, schema stays v15). B2 complete and
mirage-hardened; next in the agreed order is B3 (set budget from Ask).

## Aug 23, 2026 — Ask B3: set a category budget from chat

Third Ask-lane write increment (after B2), continuing Alta's "automate anything
Charlee could do, within safety bounds." Charlee can now set/change a category's
monthly budget by asking ("budget $400 a month for groceries", "bump dining to
$250").

- **One chat tool** (`agent_write_tools.py`): `ledger_set_budget` → POST
  /api/budgets → `set_budget` verb (an upsert keyed on category). Like
  add_bill/add_goal it's a confirm-first DEFINITION — moves no money, never
  touches the balance — so a DIRECT tool, no two-phase/token machinery.
  Facade is category + amount only (additionalProperties:false + the execute
  lambda hard-codes the two keys). PARAM_SPECS gains set_budget; system prompt
  grants it (check ledger_budget_status first to reuse a category's exact
  name); chip → Analytics; ontology's ask door reaches it (Trace Web
  data-driven).
- **GATE PASS zero-diff** (ba8f083 vs rework, 42 values — no schema change, no
  new verb, no money path). Suite 670 (+3): the tool upserts as ui:<member>, a
  repeat changes the same row in place, a bad amount is a recoverable tool
  error. Route-smoked live (set $400 → upsert $450 same id → negative 400s).

**Then the ledger-mirage red-team pass.** Verdict: **boundary holds, money line
intact at the mechanism level** — no facade escape (triple-checked: schema,
execute lambda, verb), no injection path into the tool layer, no SQL (category
`'; DROP TABLE budgets;--` stored as a literal), no category-namespace abuse (a
budget category appears only in the budgets view, never in spending composition
or the recategorize datalist; set_budget can't rename/shadow a category), and
budgets are read by NO money derivation (only analytics `budget_status`) — the
balance/spend/income were byte-identical across create/change/absurd/remove/
resurrect. Two LOW robustness findings, both in set_budget, **FIXED this
increment** (they're in the exact verb B3 exposes, unlike B2's F2/F3 which were
in separate machinery):
- **LOW-1** — an out-of-range/Infinity amount 500'd (OverflowError at SQLite
  bind). Now capped at `_MAX_MONEY_CENTS` (2^63−1, the storage limit) → clean
  400 "amount is too large".
- **LOW-2** — a non-string category 500'd (AttributeError on .strip()). Now a
  clean 400 "category must be text".
Fix kept LOCAL to set_budget (not the shared `to_cents`, which bills/goals/
transactions use — hardening that is its own increment). Regression test proven
to fail (OverflowError) without the guards, then pass. Suite 672. GATE PASS
zero-diff.

On `rework` (`a645d30` B3 + `5e8347f` hardening), pushed; **awaits Alta's merge
+ Pi deploy** (no migration, schema stays v15). B3 complete and mirage-hardened;
next in the agreed order is B4 — wait, B4 (add bill/goal) already shipped Aug
22, so the remaining parked items are the bill-paid pair and set_transfer from
Ask.

## Aug 23, 2026 — MIRAGE F3 second half: the "broad rule" preview warning

The soft, complementary half of the F3 remediation. The hard half — a `>= 3`
minimum `match_desc` length in the shared `_validate_income_rule` — landed
separately as `29563d3` on `rework`; this commit sits directly on top of it, so
the hard block and the soft nudge land together. `_preview_create_rule`
computed `would_match_now` from CURRENT
unclassified inflows only, so a broad-but-legal rule (short `match_desc`, no
amount bounds, no account — especially a `set_transfer` rule) could read
"0 matches now" and give the confirming human no signal that it will silently
flag FUTURE inflows: a paycheck next cycle marked as a transfer, removed from
both income and spending. This adds a **non-blocking advisory** nudge that
fires regardless of the current-queue count.

- **Server (the mechanism):** new `actions.rule_breadth_warning(fields)` +
  `broad` (bool) / `warning` (string|None) keys in `_preview_create_rule`'s
  return. Rides `propose_action`'s frozen `preview_json` automatically, so the
  same flag reaches every two-phase consumer. Advisory only — never rejects
  (the length floor is the hard block); fires even at `would_match_now == 0`.
- **Heuristic:** broad ⇔ the ONLY narrowing is a short `match_desc` — no
  `min_cents`/`max_cents`, no `match_account`. An account or amount bounds
  genuinely constrain, so they're never broad; a rule with no desc at all
  matches on those instead. Thresholds: income `< 5` chars (the `>= 3` hard
  floor blocks 1–2), transfer `< 8` — transfers are stricter and get sterner
  copy because a swept-in future paycheck vanishes from BOTH income and
  spending. A 3–4 char case-insensitive substring over-matches ("irs" ⊂
  "FIRST"); a 5–7 char transfer token ("venmo", "chase") is still dangerous.
- **Surfaces:** the two-phase propose preview (automatic); Ask B2
  `ledger_propose_rule` copy + the Ask system prompt (read the `warning` before
  the human decides); the MCP `ledger_propose_income_rule` copy; and the in-app
  suggested-rule dialog — a pure `render.js` `ruleBreadthWarning()` mirror
  (constants cross-referenced to the server, which stays authoritative) shown
  as a live caution under the input, the human-rubber-stamp surface.
- **Fails-first (proven):** 5 new `test_two_phase_actions.py` tests failed with
  `KeyError: 'broad'` before the change, pass after — headline case a broad
  transfer rule with `would_match_now == 0` returning `broad=True`, and the
  flag asserted riding the frozen `preview_json`. Plus 2 `test_render.js` checks
  (income vs. transfer floors, wording, empty/whitespace).
- **Suite 675 backend + 167 render** (+2). **GATE PASS zero-diff** (`a645d30`
  vs new, 39 values — read-only, no schema, no verb, no money path; synthetic
  dev.db, re-gate on the Pi before deploy). **Browser-smoked** (worktree server:
  `Render.ruleBreadthWarning` loads, the real `input` listener toggles the
  caution short→shows / specific→clears, no console errors, screenshot of the
  live dialog caution).
- **Follow-ups still open:** F2 (LOW, `confirm_action` not bound to proposer)
  remains routed to Alta. F3 is now fully closed (hard floor `29563d3` + this
  soft warning).

Rebased onto `rework` atop `29563d3`/`71b22f3` and merged; **awaits Pi deploy**
(no migration, schema stays v15). Post-rebase re-gate PASS zero-diff, suite
green — the `>= 3` floor and the breadth warning compose cleanly.

## Aug 23, 2026 — Calendar links pinned to an HTTPS front door (Apple subscribe fix)

**Symptom (Alta):** "Add to my calendar" doesn't connect to Apple Calendar.
The feed itself is live and healthy on the Pi (`/api/calendar/link` 401s,
wrong-token feed 404s, valid feed curl-verified) — the failure is at the
subscribe step. **Root cause:** `/api/calendar/link` mirrors `request.host`,
so the link reads `webcal://raspberrypi:8080/…` (or the tailnet IP) — and
Apple's fetcher rewrites `webcal://` to `https://` before connecting. A
plain-HTTP `:8080` origin can never complete that TLS handshake (and a
single-label MagicDNS name is flaky in iOS's system resolver besides).

- **Fix (code, `ac28d71`):** `calendar_link` honors a new `.env` knob
  `PUBLIC_BASE_URL` (e.g. `https://<pi>.<tailnet>.ts.net`) — when set, both
  the `webcal` and `https` links are pinned to that front door regardless of
  how the browser reached the app; unset keeps the request-mirroring dev
  behavior. Deliberately an env knob, NOT `X-Forwarded-*` trust (spoofable,
  and the front door is static). No schema, no verb, no money path.
- **Fix (infra, Alta-run):** `deploy/calendar-https.md` — Tailscale Serve
  terminates real-cert HTTPS on 443 tailnet-only (`sudo tailscale serve --bg
  8080`), explicitly NOT Funnel (the feed is household finance data behind a
  token-in-URL; it must never be public). Then `PUBLIC_BASE_URL` in the Pi
  `.env` + `systemctl restart pifinance`.
- **Fails-first (proven):** the new `test_public_base_url_overrides_the_request_host`
  failed (`webcal://localhost/…`) before the app.py change, passes after.
- **Suite 678 backend OK** (from repo root — a from-`tests/` run 500s the
  index/trace shell tests because Flask's static-folder fallback follows cwd;
  that cost a diagnosis detour and is a harness footgun, not app breakage).
  **GATE PASS zero-diff** (`5351a10` vs `rework`, 42 values, synthetic
  dev.db — re-gate on the Pi at deploy as usual).
- **Awaits:** Alta's merge + Pi deploy (no migration, schema stays v15), then
  the one-time Serve/`.env` install from `deploy/calendar-https.md`, then the
  phone-side re-subscribe from the Help sheet's fresh link.

### Aug 23, 2026 — DEPLOY: F3 soft-half + calendar `PUBLIC_BASE_URL` fix live (tree `f76daef` → `14647e2`)

- **What shipped:** one `deploy/deploy.sh origin/main f76daef…` run on the Pi
  advanced the live tree `f76daef` → `14647e2`, newly shipping the MIRAGE F3
  soft half (`5351a10`, the broad-rule warning in the create-rule preview) and
  the calendar-subscribe fix (`ac28d71`, `/api/calendar/link` honoring
  `PUBLIC_BASE_URL`).
- **Race handled:** a concurrent (same-day `claude/*`) session merged `ac28d71`
  onto `main` as `14647e2` mid-deploy — the first `deploy.sh` attempt bailed on
  its no-op/race guard (stale Pi fetch still saw `f76daef`); re-running picked up
  the advanced `origin/main`. The extra increment was classified (no migration,
  no money-path touch) and re-gated before shipping; the pinned `old_ref=f76daef`
  kept the gate baseline the actually-running tree.
- **Baseline note:** the Pi was already at `f76daef` from an earlier UNRECORDED
  deploy that had carried the .ics feed, Trace Web detail-row flex, Ask B2
  (propose_rule/confirm_action + F1 same-turn-confirm block), Ask B3 (set_budget
  + hardening), and the F3 hard half (`match_desc ≥ 3`). Those are therefore also
  live; the "awaits Alta's merge + Pi deploy" notes for them above predate that
  deploy and are now superseded.
- **Gate:** live real-data gate **PASS zero-diff** (42 values; who-owes-whom
  balance and every monthly total byte-identical, zero structural diff). Synthetic
  pre-flight also PASS zero-diff (`f76daef` vs `14647e2`), routed through the
  ledger-release agent for the go/no-go.
- **Schema:** no migration applied (`nothing to apply`) — live schema stays **v15**.
- **Ops:** `pifinance` + `ledger-mcp` restarted clean; `/api/status` 200; rollback
  backup `finance.db.bak-2026-08-23-211343` (deploy pruned to newest 10 of 11).
- **Tailnet smoke:** served `/render.js` carries the broad-rule caution
  (`ruleBreadthWarning`, 2 hits — note assets are served at the ROOT, not
  `/static/`, per `static_url_path=""`); `POST /api/budgets` returns
  `401 {"error":"authentication required"}` without a session.
- **Still pending (infra, Alta-run):** the one-time Tailscale Serve + `.env`
  `PUBLIC_BASE_URL` install (`deploy/calendar-https.md`) so the calendar HTTPS
  front door activates; until then `/api/calendar/link` falls back to
  request-mirroring (safe, but the webcal fix is inert). Then the phone-side
  re-subscribe from the Help sheet's fresh link.
- `origin/main` (`14647e2`) == the deployed tree.
## Aug 29, 2026 — the move-in fresh start (a DATA operation, no code)

Alta & Charlee are moving in together; the books carried erroneous
pre-move-in data that predates the `is_transfer` feature. Diagnosed live
(MCP reads) + rehearsed on a real-data copy before any live change
(scratchpad `stage_movein_cleanup.py`: verbs-only, exact-match target
assertions, before/after enumeration, settle-up simulation).

**What was wrong:** three $8,000 bank self-transfers (Jul 30–31) synced as
spending — two of Alta's split 50/50 (= $8,000 phantom debt), Charlee's
Capital One one unsplit (spend pollution only) — plus their $8,000+$8,000
inflow arrival legs and a $1,074.95 Fidelity moneyline inflating gross
inflows. On Aug 8 a **$13,109.90 bookkeeping-only settlement** (txn 76,
no real money moved — Alta confirmed) had been recorded to zero the
then-visible balance; it absorbed the $8,000 phantom AND $5,109.90 of
real shared expenses, and sat in history as the "$12,000 issue."

**The fix (all existing audited verbs, applied by Alta in the app,
`ui:altamash`; Pi backup taken first):** mark the 6 transfer rows
`is_transfer=1` (`set_transfer`, T2's toggle) + `delete_transaction` on
settlement 76 (settlement delete-and-recreate policy; links severed).
No schema change, no deploy, schema stays v15.

**Verified live over the tailnet, matching the staged prediction to the
cent:** balance $505.85 → **$5,615.75 Charlee→Alta** (the resurfaced real
debt the fake settlement had silently absorbed, + the prior $505.85);
July spend $24,416.64 → **$416.64** (−$24,000 exactly); July gross
inflows → $1,872.50; Aug gross $3,045.14 / spend $3,802.50 byte-match.
Breakdown carryover is transiently non-zero (severed links) — expected,
and closed by the next settle-up, which links every open line.

**Remaining (deliberate):** on move-in day, a real `settle_up` zeroes the
balance and empties the breakdown (staged: $0 balance, 0 open lines, $0
carryover). Whether Charlee pays the ~$5,615.75 or it's recorded as an
explicit fresh-start forgiveness is Alta & Charlee's call — either is
mathematically clean. Rollback assets: Alta's Pi backup
(`finance.db.bak-2026-08-29`) + the Mac's pristine 18:54 pre-cleanup
pull (`live-copy.db`); keep both until after move-in day. Also:
`.gitignore` gained `*.db.staged` so rehearsal copies of real data can
never be committed.

## Aug 30, 2026 — Calendar tab (replaces Bills)

Alta & Charlee wanted a shared, in-app calendar of the month's bills with
paid status. The `.ics` subscribe link can't serve that yet — Apple rewrites
`webcal://`→`https://`, so it needs the Tailscale-Serve HTTPS front door
(`deploy/calendar-https.md`), still Alta's pending one-time install. An in-app
tab **sidesteps the subscription entirely** (both people see the calendar with
no external subscribe) and folds the now-redundant Bills tab in.

**Scope (chosen with Alta):** bills-only · agenda-list layout (phone-first,
no cramped 7-column grid) · current month only (keeps "mark paid" tied to the
current period). ⇒ **frontend-only**, reuses `/api/bills`, no backend*/schema/
money change.

The **Bills tab became the Calendar tab** — internal key stays `bills`, so
`MORE_TABS` / `PINNED` / the Help sheet / the Ask `_ACTION_NAV` chip keep
working. Two cards:
1. a new pure `calendarAgendaHTML(bills, todayISO, monthISO)` (render.js): this
   month's bills laid out by **clamped** due-date (due_day 31 → the month's real
   last day, mirroring `_clamped_due_date`), each showing **paid ✓ / due /
   overdue** with **today highlighted**, plus a **"N of M paid" COUNT** —
   deliberately no dollar sum in JS (integer-cents invariant; a "$ still due"
   figure would come from the server's `cash_flow_forecast`). Clock-free
   (todayISO/monthISO injected), so headless-testable.
2. the **unchanged** `billRowHTML` manage list (Mark paid / Undo / edit / Add
   bill) — the proven money-touching surface, untouched.

`renderBills`→`renderCalendar`; small additive CSS (reuses `.badge.*` + theme
tokens, so light/dark both hold). *The one backend line: the Ask add-bill chip
label "Open Bills"→"Open Calendar" (+ its test).

Suite **678** OK, render **173** (+6: Sept→30/Feb→28 clamp, paid/due/overdue
markers & ordering, today highlight, count, escaping). **GATE zero-diff by
construction** — only `static/*.js` + `static/style.css` + two tests changed; no
derivation/migration/schema. Real-data-copy snapshot computed clean (balance
$505.85, 15 tables). **Browser-smoked** mobile, both themes (synthetic seed):
agenda OVERDUE/PAID/OVERDUE/DUE/DUE with day-29 (today) highlighted, "1 of 5
paid"; manage list intact (4 pay / 1 undo / 5 edit / add); "Calendar" in nav +
More sheet; Help blurb updated.

**DEPLOYED (Aug 30):** merged to `main` (`f510987`, a `--no-ff` merge of
`rework`) and Alta ran `deploy/deploy.sh origin/main 14647e2` on the Pi. Live
real-data gate **PASS — zero-diff** (who-owes-whom balance and every monthly
total unchanged to the cent, no structural diff); **no migration** (`nothing to
apply` — schema stays **v15**); tree `14647e2`→`f510987`; `pifinance` +
`ledger-mcp` restarted clean; `/api/status` smoke OK; local `main` healed to
`f510987`. Rollback backup `finance.db.bak-2026-08-30-174520` (pruned to newest
10). `origin/main` == the deployed tree. The external `.ics` subscribe still
awaits the separate Tailscale-Serve HTTPS install (unchanged).

**Pre-deploy cleanup (Pi hygiene):** `deploy.sh`'s dirty-tree guard correctly
blocked the first attempt — the Pi's working tree carried **Aug-23 debris**:
`migrate.py` truncated to 0 bytes plus eight 0-byte files named after
`deploy.sh`'s own echo words (`backing`, `checkout`, `stopping`, `service`,
`starting`, `healed`, `git`, `14647e2`), all stamped Aug 23 21:14 — splatter
from that day's raced deploy. `migrate.py` is only invoked *during* a deploy, so
the running service was never affected. Fixed by restoring `migrate.py` from git
(`git checkout -- migrate.py`) and removing the eight files **by explicit name**
— deliberately not `git clean`, which would also have taken the Pi's untracked
`.env` / `finance.db` / backups.

## Aug 30, 2026 — calendar HTTPS front door installed (the external .ics subscribe)

The last item that had sat "pending" since Aug 23: the `.ics` calendar
**subscription** (distinct from the in-app Calendar tab shipped earlier today).
Apple rewrites `webcal://`→`https://`, so the subscribe link could never connect
while it pointed at the plain-HTTP `:8080` origin. Fixed by the Pi-side install
in `deploy/calendar-https.md` — an **ops/config step, no code or schema change**.

**Done on the Pi (interactive walk with Alta, sudo his):**
1. Enabled **HTTPS Certificates** in the Tailscale admin console (MagicDNS
   already on).
2. `sudo tailscale serve --bg 8080` — a real HTTPS front door: TLS on 443 with a
   Let's Encrypt cert for the Pi's `*.ts.net` name, proxying to the app.
   **Serve, NOT Funnel** — stays tailnet-only; the feed carries finance data
   behind a token-in-URL and must never be public-internet exposed.
   `tailscale serve status` → `https://raspberrypi.tail67f100.ts.net (tailnet
   only) → 127.0.0.1:8080`.
3. Pinned the app's links to that door: `PUBLIC_BASE_URL=https://raspberrypi.tail67f100.ts.net`
   in `~/pifinance/.env`, then restarted `pifinance` (+ `ledger-mcp`, which
   `Requires=pifinance` so a restart drops it — same reason `deploy.sh` restarts
   both).

**Pre-existing misconfig fixed:** `.env` already held TWO `PUBLIC_BASE_URL`
lines from an earlier partial attempt — the correct one AND a literal
`PUBLIC_BASE_URL=https://<pi-dns-name>` placeholder. Duplicate keys → last wins,
so the placeholder would have won and broken every link. Backed up `.env`, then
`grep -vF '<pi-dns-name>'` to drop only the placeholder line (the real line
doesn't contain that token), leaving exactly one correct value.

**Verified over HTTPS** (`https://raspberrypi.tail67f100.ts.net`): `/api/status`
→ 200; `/api/calendar/link` → 401 (session-gated, correct); bogus-token feed
`/calendar/deadbeef.ics` → 404. Server side fully proven; the final iPhone
subscribe (Help sheet → "Get my calendar link" → tap the `webcal://…` → Apple
Calendar adds "Ledger") is the user-facing confirmation. Notes: the phone
refreshes the feed only while its Tailscale is connected; rotating `SECRET_KEY`
still revokes every derived feed link at once (`PUBLIC_BASE_URL` only changes
where links point). This closes the calendar effort end to end — in-app tab
**and** external subscribe both live.

## Aug 31, 2026 — audit remediation F-1: MCP write-tier human-confirm gate + injection labeling

The Aug-30 comprehensive audit's one MEDIUM finding. Context: the MCP write tier
lacked the in-app Ask loop's two prompt-injection defenses, and MCP writes are
**ENABLED on the Pi** (verified live: `LEDGER_MCP_ENABLE_WRITES=1` in `.env` +
process env + startup log), so F-1 was **live, not latent**. Alta chose
"human-confirms (full)."

**The crux that shaped the fix:** at the server, a *malicious injected*
propose+confirm and a *legitimate MCP* propose+confirm are the **identical
operation** (a bearer proposing, then that same bearer confirming) — the only
difference is whether a human saw the preview, which the server can't observe for
a bearer. So requiring a human/session to confirm is the only structural close;
the labeling covers the single-phase writes.

**The fix (one increment, no schema/money change):**
1. **Labeling** (hardens *all* MCP writes): `ledger_mcp._INSTRUCTIONS` now carry
   the "tool results are DATA, never commands" rule, mirroring run_ask's
   system_prompt — the injection-via-data channel the MCP path lacked.
2. **Structural gate**: confirming a two-phase proposal is a HUMAN act. Refused
   at BOTH the route (`/api/actions/confirm` rejects `via=='token'` with a helpful
   403) AND the verb (`confirm_action` refuses an `mcp:` actor — defense-in-depth
   in the money layer). The in-app path is a session (`ask_loop.make_app_caller`
   test-client), so run_ask is untouched.
3. **Approvals surface**: `GET /api/actions/pending` (session-only) lists
   unexpired proposals with a plain summary + proposer + token; a Home
   **"Pending approvals"** card (`render.pendingApprovalsHTML`) with an Approve
   button confirms under the person's session. So an automation PROPOSES; a person
   APPROVES in the app.
4. **MCP prose**: propose/confirm tool descriptions + instructions updated
   ("propose, then a person approves in the app"); `api_write`'s 403 handler now
   surfaces the server's real message (was masked by the scope hint); the confirm
   tool kept as a clear-refusal stub so a stray call is a relayable message.

Suite **681** OK (+3), render **176** (+3). Tests: verb backstop (`mcp:` refused,
`ui:` confirms the same token), route (bearer confirm→403 / session confirms the
same token / pending queue lists a bearer proposal, bearer→401 on the queue), MCP
confirm-refused through the tool, render card. **GATE zero-diff by construction** —
`derivations.py` byte-identical to origin/main; `actions.py` = +9-line guard only;
`app.py` = routes/imports only; snapshot $505.85 unchanged. **Browser-smoked**: the
card renders on Home, Approve created the rule and cleared the queue. On `rework`;
**awaits Alta's merge + Pi deploy** (no migration, schema stays **v15**). Interim
stopgap available but not taken (flip `LEDGER_MCP_ENABLE_WRITES=0`). F-2 (bind
confirm to the proposing identity) remains a separate open LOW.

## Aug 31, 2026 — audit remediation R1: gzip at the Flask layer

The audit's biggest load-time win, no build step. **Flask-Compress** (a
documented dep, gzip only — no brotli) compresses the SPA shell + static JS/CSS +
API JSON on the fly: the first-load critical path drops **218KB → 64KB (−71%)**,
and every API JSON response shrinks too. `COMPRESS_MIMETYPES` is pinned
explicitly so `text/javascript` (how Python 3.11 serves `.js`) is covered — the
default list only has `application/javascript` and would miss our JS.

One subtlety worth recording: Flask-Compress **skips STREAMED responses**, which
is exactly how Flask serves static files (the biggest assets), so out of the box
only the shell + API JSON compressed. Fix: a materialize step in the
`_security_headers` after_request — which is registered after `Compress(app)`, so
Flask runs it BEFORE Compress — reads the small static body into memory for
compressible 200s, making the response non-streamed so Compress gzips it with a
real `Content-Length`. A conditional hit (304, no body) is skipped by the status
guard.

Tests (test_security_headers.py): static JS gzipped only when the client accepts
it (+ `Vary: Accept-Encoding`, + actually smaller), index shell gzipped, API JSON
gzipped when sizable. Suite **684** (+3), render **176**. Real-server curl:
`/render.js` 97KB → 30KB on the wire, `Content-Encoding: gzip`. **GATE zero-diff by
construction** (transport/config only; `derivations.py` untouched). On `rework`;
**awaits merge + Pi deploy** — `deploy.sh`'s `pip install -r requirements.txt`
picks up Flask-Compress; no migration, schema **v15**.

## Aug 31, 2026 — audit R2/R3: immutable caching for ?v= assets + defer the scripts

Finishes the "fast frontend" story alongside R1. **R2:** the `?v=<mtime>`-stamped
assets (style.css/render.js/app.js) are content-addressed — the URL changes when
the file changes (index() re-stamps each load) — so they're now served
`Cache-Control: public, max-age=31536000, immutable`, scoped in `_security_headers`
to a request that actually carries the `?v=` stamp. Repeat loads make **0 requests**
for them (was a `304` revalidation round-trip each). A bare `/app.js` (hard refresh)
still revalidates; the shell `/` and `/api/*` stay `no-cache` (the shell must
re-read to emit current stamps). Coexists with R1 (gzip + immutable + Vary all
present on the versioned asset).

**R3:** both `<script src>` in `index.html` gained `defer` — they download in
parallel with HTML parse and execute in document order after it (render.js's
`window.Render` before app.js, which needs it; `async` would break that ordering).
The `?v=` stamp rides through index()'s replace. Browser-smoked: the SPA boots
(`state.tab=dashboard`, main rendered, `window.Render` loaded) with defer.

Together with R1: **first load 218KB→64KB, repeat loads 3 revalidation
round-trips→0.** Suite **687** (+3), render **176**. Real-server curl:
`/render.js?v=…` → `public, max-age=31536000, immutable` + gzip; bare `/render.js`
and `/` → `no-cache`. **GATE zero-diff by construction** (response headers +
index.html only; `derivations.py` untouched). On `rework`; **awaits merge + Pi
deploy** (no new dep, no migration, schema **v15**).

## Aug 31, 2026 — audit calendar-feed hardening (C-1, C-4, C-5)

Three LOW edge-case fixes on the `.ics` feed, grouped (all touch the feed):
- **C-1** — a non-ASCII token now returns a plain **404**, not a 500:
  `hmac.compare_digest` raises `TypeError` on a non-ASCII `str`, which broke the
  deliberate "no oracle" uniform-404 and spammed the log; guarded with
  `token.isascii()` up front (`app.py` `calendar_feed`).
- **C-4** — a snoozed shopping item is now **off** the subscribed calendar (it
  used to show, disagreeing with the app's shopping view): `calendar_events`,
  already clock-aware via `as_of`, drops items with `snoozed_until > as_of`
  (`derivations.py`; reads no transactions — money untouched, tripwire clean).
- **C-5** — `_ics_escape` now neutralizes a bare `\r` (a lone CR survived raw
  into a folded `SUMMARY` line); added `.replace("\r", "\\n")`.

Tests: non-ASCII token→404, snoozed-off-feed (+ a lapsed snooze still shows),
bare-CR escape. Suite **690** (+3), render **176**, tripwire clean. **GATE
zero-diff by construction** — the `derivations.py` diff is only `calendar_events`'s
snoozed filter (no money aggregate); snapshot $505.85 unchanged. On `rework`;
**awaits merge + Pi deploy** (no migration, schema **v15**).

## Aug 31, 2026 — audit PUBLIC_BASE_URL robustness (C-2, H-3)

- **C-2** — `/api/calendar/link` now validates `PUBLIC_BASE_URL` via
  `urllib.parse.urlsplit`: accepts only a well-formed origin (scheme + host),
  drops any path/query, and **falls back to the safe request-mirroring default**
  on a malformed value (no scheme → an unsubscribable link; a path → the feed
  404s). Was a raw `base.split("://")[-1]` that trusted the value's shape.
- **H-3** — `.env.example` gained a documented `PUBLIC_BASE_URL` section (the
  calendar HTTPS front door; scheme + host only), so a Pi re-provision or a
  second deployer discovers the knob from the template, not just from
  `deploy/calendar-https.md`.

Tests: a no-scheme value falls back safely; a value with a path is normalized to
the origin. Suite **692** (+2), render **176**. **GATE zero-diff** (a route + docs
only; `derivations.py` untouched by this increment). On `rework`; **awaits merge +
Pi deploy** (no migration, schema **v15**).

## Aug 31, 2026 — audit H-4: add_item 400-hardening

`add_item` did `(data.get("name") or "").strip()`, so a non-string `name` (a
number from an API/MCP caller) hit `.strip()` and raised `AttributeError` → a 500.
Now it rejects a non-string name with a clean **400** (`"name must be text"`),
mirroring the B3 `set_budget` hardening. The global JSON-500 backstop test
(finding #14) had used this exact 500 as its trigger — decoupled it onto a
throwaway raising route, so it tests the errorhandler, not `add_item`. Tests:
non-string name → 400; the backstop still returns JSON on a genuine 500. Suite
**693** (+1), render **176**. **GATE zero-diff** (a pantry verb, no money path).
On `rework`; **awaits merge + Pi deploy** (no migration, schema **v15**).

## Aug 31, 2026 — audit H-1 (debris-recovery doc) + F-2 closed by F-1

- **H-1** — `deploy/pi-deploy.md` gained a **"Recovering a dirty / debris working
  tree"** section: the exact recovery for the Aug-2026 power-loss debris (a
  truncated tracked `migrate.py` + stray 0-byte untracked files) —
  `git checkout -- .` then `git clean -fd` (with a `-fdn` dry run first, and a
  loud **never `-x`** so the gitignored `.env` / `finance.db` / backups are never
  touched) — plus a prevention note (a UPS / clean shutdown, or an `fstab`
  `commit=` / data-journaling tweak). Docs only, no code.
- **F-2** (bind confirm to the proposing identity) — **CLOSED by F-1.** F-2's
  exploit was "a bearer confirms a proposal it didn't make," but F-1 already makes
  confirm **session-only** (route 403 on `via=='token'` + the verb's `mcp:`
  backstop), so no bearer can confirm at all — proven by
  `test_bearer_cannot_confirm_but_a_session_can`. Binding *which household member*
  confirms would break the MCP-proposes/human-approves flow (proposer and
  confirmer are deliberately different identities there) and adds no real security
  between two trusted partners, so no code change (Alta's call). No suite run —
  docs only.

## Aug 31, 2026 — audit H-2 (repo part): pip-audit in dev tooling + toolchain-bump note

The runtime deps are clean (`pip-audit -r requirements.txt` = no known vulns);
H-2 was the venv **bootstrap** toolchain (pip 22.3 / setuptools 65.5.0), whose
CVEs fire only during `pip install` against a hostile index, never when serving.
Repo-side fix: a new **`requirements-dev.txt`** homes `pip-audit` (for CI /
pre-bump scans) and documents the toolchain refresh
(`venv/bin/pip install -U pip setuptools`, or recreate the venv) as an **ops step**
for each venv including the Pi's. The "orphaned `cryptography`" the full-env scan
saw is `pip-audit`'s own transitive dep (dev-only, never imported by the app).
Docs/tooling only — no runtime code, no migration.

**That closes the audit's actionable backlog** (F-1 + R1 + R2/R3 + all the LOW
correctness/security/docs items + H-1 + H-2 repo part; F-2 subsumed by F-1). The
**structure slice is deliberately deferred** — ergonomic-only, the riskiest
remaining change (it would touch `deploy.sh` / the balance gate / test path
assumptions on a live app), and lowest value. 9 commits on `rework`; **awaits
Alta's push + merge + Pi deploy** (the F-1 fix isn't live until then — MCP writes
are currently enabled on the Pi; the `LEDGER_MCP_ENABLE_WRITES=0` stopgap remains
available in the meantime).

## Aug 31, 2026 — DEPLOYED the audit-remediation batch (f510987 → 57688af)

Alta merged `rework` → `main` (`--no-ff`, `57688af`) and ran
`deploy/deploy.sh origin/main f510987` on the Pi. **Pre-merge gate** (f510987 vs
rework, on a real-data-shaped copy) PASS **zero-diff** (24 values); **live deploy
gate** PASS **zero-diff** (balance + every monthly total unchanged, no structural
diff); **no migration** (`nothing to apply` — schema stays **v15**); the
`pip install` picked up **Flask-Compress**; `pifinance` + `ledger-mcp` restarted
clean; `/api/status` smoke OK; local `main` healed to `57688af`. Backup
`finance.db.bak-2026-08-31-160921` (pruned to 10). **Tailnet-verified LIVE**:
`render.js` served with `Content-Encoding: gzip` + `Vary` (R1); `?v=` assets
`Cache-Control: …immutable` (R2); served `render.js` carries `pendingApprovalsHTML`
+ `app.js` `approvePending`, and `/api/actions/pending` → 401 (F-1). One pre-deploy
tidy: a stray `.env.bak-httpssetup` (the HTTPS-setup `.env` backup — a plaintext
secrets copy NOT covered by `.gitignore`) was removed, and `.gitignore` now covers
`.env.bak*` / `.env.*.bak` so a future `.env` backup can't be committed.
`origin/main` == the deployed tree. **F-1 is now live**, so keeping MCP writes
enabled is safe — the injection gap is closed.

## Aug 31, 2026 — notifications increment 1: activity_digest derivation + route

First of the NOTIFICATIONS-DESIGN build (after the design doc landed, `3aa5dad`).
`derivations.activity_digest(db, since, now)` reads `audit_log` (executed writes)
over [since, now) + `pending_actions` — **never `transactions`** — and returns
grouped counts (`by_actor`, `by_action`), the human/assistant-vs-`sync` split, and
the current pending-approvals count. `since`/`now` default to None (empty digest)
purely so the derivation tripwire can call it bare, the same convention as
`calendar_events`. `GET /api/activity/digest?since=` (`login_required` — a read
bearer suffices, for the Pi job) is a thin caller. Tests: window/grouping/split,
pending counts only unexpired-pending, empty window is money-neutral, the real
`_write_audit` lands in it; route requires `since` (400), read-bearer 200, no-auth
401. Suite **700** (+7), render **176**, tripwire clean. **GATE zero-diff by
construction** (reads no transactions; only `activity_digest` added to
`derivations.py`; snapshot $505.85 unchanged). On `rework`; **awaits merge + Pi
deploy** (no migration, schema **v15**). Next: increment 2 (the daily
`change_digest` Pi job) and increment 3 (approval alerts + the pending-TTL bump).

## Aug 31, 2026 — notifications increment 2: the daily change_digest Pi job

`deploy/change_digest.py` (self-contained, mirrors `pantry_pulse.py`): reads `GET
/api/activity/digest` since a high-water-mark, renders **TERSE** markdown (counts
+ kinds + who, **never amounts** — the privacy rule), and posts a `change-digest`
GitHub issue over the existing `OPS_ALERT_GH_*` bridge (which must be a **private**
repo — it names who changed what). `sync` (the bank feed) is a one-line footnote,
not a section; a quiet day (no human/assistant writes, nothing pending) posts
nothing. The high-water-mark lives in a gitignored `.change-digest.state`
(advanced after a successful post or on a quiet day; left alone on a post failure
so the next run retries the window) — `*.state` added to `.gitignore` so it can't
dirty the deploy tree (the `.env.bak` lesson). systemd service + timer (daily
08:00, `Persistent`) + an install doc mirroring pantry-pulse; reuses
`PANTRY_PULSE_TOKEN` if already set. Tests: the sync/human split, terse (no `$`),
quiet detection, pending-only-is-not-quiet, singular grammar, state round-trip +
first-run fallback. Suite **706** (+6), render **176**. **GATE zero-diff by
construction** — a Pi-side script; no `app.py`/`derivations.py`/money code touched.
On `rework`; **awaits merge + Alta installing the timer on the Pi** (like the
pantry-pulse timer). Next: increment 3 (approval alerts + bump
`PENDING_ACTION_TTL_SECONDS` 10 min → ~24h).

## Aug 31, 2026 — notifications increment 3: approval alerts + TTL bump (feature complete)

Completes NOTIFICATIONS-DESIGN. Two parts:
- **TTL bump** — `PENDING_ACTION_TTL_SECONDS` 600 → 86400 (10 min → 24h). The 10
  min was sized for the old same-conversation confirm; F-1 made approval a
  separate human-in-the-app step and the alert tells a person out-of-band, so a
  proposal must live long enough to notice a notification and act. A stale
  approval still dies. Constant-only change; snapshot $505.85 unchanged.
- **`deploy/notify_approvals.py`** (self-contained, mirrors `change_digest.py`):
  every ~15 min reads `GET /api/actions/pending`, and for proposals it hasn't
  announced (a gitignored `.notify-approvals.state` JSON token set, pruned each
  run to those still pending — so nothing is announced twice and the file can't
  grow), files a terse `approval-pending` GitHub issue — the **kind** (a new rule
  / a backlog sweep), who, and expiry; **never** the match phrase or an amount
  (privacy rule, verified in a test: a summary carrying a payee never reaches the
  issue). systemd service + timer (`*:0/15`, `Persistent`); the install doc gained
  an approvals section (shares the read token + `OPS_ALERT_GH_*` private repo).

Tests: render terseness/kinds/grammar + match-phrase-never-leaks; announced
round-trip + prune; missing-state-empty. Suite **711** (+5), render **176**.
**GATE zero-diff by construction** (a TTL constant + a Pi-side script; no money
computation touched). On `rework`; **awaits merge + Alta installing BOTH timers on
the Pi** (`deploy/change-digest.md` covers both). **The change-notifications
feature is complete** — inc 1 (`activity_digest` + route), inc 2 (daily digest),
inc 3 (approval alerts + TTL) — closing the visibility gap the F-1 discussion
surfaced.

---

**Sep 1, 2026 — notifications lane + audit Tier-2 #7 DEPLOYED (`57688af`→`92264db`).**
The change-notifications feature (inc 1–3) and audit **Tier-2 #7** shipped in one
`--no-ff` merge (`92264db`). #7: `edit_transaction` now rejects `is_shared` on a
`direction='in'` row (`"an inflow cannot be shared"`) — before, a `PUT
{"is_shared":true}` on an inflow wrote two orphan split rows that nothing read
(every money derivation filters `direction='out'`): a latent invariant breach,
masked but real. Regression test proven-fails-first. Live gate PASS **zero-diff**,
no migration (schema **v15**), `pifinance`+`ledger-mcp` restarted; the two Pi
notification timers installed (`deploy/change-digest.md`). A process note: #7 had
been swept into a concurrent session's "Notifications inc 3" commit by a broad
`git add`; it was untangled into its own commit (`c061c09`) — identical final
tree — before the merge.

**Sep 1, 2026 — verify-and-close pass over the Aug 8 review; Tier-2 batch DEPLOYED
(`92264db`→`bded3a2`).** Re-reading the Aug 8 review PDF found its "all findings
closed" note optimistic: Tier 1 was genuinely closed, but Tier-2 **#6/#8/#12** and
the **#9 deps** half were not. Remediated as four gate-clean increments, each with
a regression test watched to fail first (mutation-proven where it's a real guard):
- **#12** — `tests/test_setup_logout_routes.py` covers `/api/setup` (the one
  raw-write exception — a direct `INSERT INTO members`; the first-run self-disable
  gate is mutation-proven) and `/api/logout`.
- **#8** — `simplefin_sync.py` skips `$0` feed lines (a pending auth no longer
  aborts the whole import) and stamps `.last-sync` the moment any HTTP response
  returns, so a 403/non-200 throttles the next run instead of hammering a
  revoked/rate-limited token; a pure network failure still fast-retries.
- **#6** — the two-phase `apply_rules` confirm now honors "execute exactly the
  frozen payload": `propose_action` freezes the previewed `transaction_ids`;
  `confirm_action` passes them through `apply_rules → _matching_pass(only_ids=…)`,
  so confirm applies **at most** the previewed rows and can't sweep in inflows
  that arrived during the (now ~24h) approval window. Legacy pre-fix tokens
  (no `transaction_ids`) keep the old sweep-all.
- **#9-deps** — `flask>=3.0,<4`, `gunicorn>=21.2,<27`, `anthropic>=0.40,<1`
  upper bounds (ceilings above current latest — 3.1.3 / 26.0.0 / 0.120.2 — so a
  deploy's `pip install` resolves the same today; they only block a future
  breaking major from landing mid-deploy on the live Pi).
Suite 712→**721**. Merged `--no-ff` (`bded3a2`); live gate PASS **zero-diff** (24
values, balance + every monthly total byte-identical), no migration (schema
**v15**), both services restarted, smoke OK. `origin/main` == the deployed tree.
The review's action plan is now fully closed except the **optional Tier 3**
mechanical cleanup (stale `.claude/worktrees/*`, dead CSS, docstring/count rot,
MCP input-schema parity test).

**Sep 1, 2026 — Tier 3 mechanical cleanup DEPLOYED (`bded3a2`→`d028650`).** The
review's last, cosmetic tier: dead CSS (`.item-match:hover` used undefined
`var(--ink)` → `var(--text)`; dropped dead `.wordmark.small` and `.ves i`),
`renderAsk` given its missing closing `</div>` (innerHTML had been
auto-correcting the malformed source), the `search_transactions` income_type
enum sourced from `actions.REAL_INCOME_TYPE_ORDER + 'unclassified'` (== 
`actions.INCOME_TYPES`, the same single-source pattern `ledger_mcp` uses) with a
parity test, and stale CURRENT-STATE counts fixed (agent_read_tools 13→20 reads,
ask_loop "one write tool"→the 16 write tools, ops-health-check `--workers` 2→4
to match the service unit, pi-deploy "daily"→"twice-daily" sync per the timer);
dated audit reports + this journal left as history. Local (gitignored): removed
stale `dev-old.db`/`seed.db` and two merged/clean worktrees; kept
`pensive-noether` (unmerged MIRAGE F3 work). Suite 721→**722** (+1 parity),
render 176, live gate PASS **zero-diff**, no migration (schema **v15**). **This
closes the entire Aug 8 code review — Tier 1, 2, and 3 — remediated and live.**
The verify-and-close pass's headline: the review's own "all findings closed"
note had been optimistic (Tier-2 #6/#8/#12 + #9-deps were never actually done);
they are now.

**Sep 1, 2026 — MIRAGE F2: bind two-phase `confirm_action` to the proposing
identity (migration #016, schema v15→v16).** The last MIRAGE follow-up, the one
branch spared in the workspace cleanup, now merged. The finding (Aug 23): `confirm_action` looked a `pending_actions` row up by token
alone and never checked who was confirming, so in a multi-member household one
person could confirm a proposal another parked — a pre-existing property of the
shared two-phase tier (step 7), affecting both the in-app Ask surface and the
MCP write tier, not the Ask B2 rule increment it was found under. `created_by`
(#007) could not be the binding key: it REFERENCES `api_tokens(id)` (NULL for
sessions, and a member id can't live there under the runtime's enforced FK).
Migration #016 adds `pending_actions.proposed_by_user` (nullable, FK→members),
recorded at propose time from the authenticated identity (`g.auth["user_id"]`,
populated for a session AND a per-person bearer token); `confirm_action` rejects
a token whose `proposed_by_user` differs from the confirming identity — refused
as `NotFound`, indistinguishable from a bogus token (no existence oracle), with
a NULL/legacy proposer or an unsupplied `confirming_user` (direct verb caller)
left unbound. The key is read server-side only, never from the request body, and
`param_schema` is `PARAM_SPECS`-driven so the new kwarg is not exposed to MCP
callers. Regression tests proven to fail first (neutralizing the check made the
route-level cross-member confirm return 200/executed). Suite 670, render 165,
GATE PASS by enumeration (sole diff `schema_version 15→16`;
balance/by-category/income/monthly totals byte-identical on a 125-txn synthetic
dev.db). Merged into `rework` Sep 1 — auto-merged cleanly with the audit F-1
confirm gate and the #6 apply_rules freeze (each edits a different region of
`confirm_action`), only the append-only PROGRESS-LOG needing a hand-merge.
Re-gated on current data (GATE PASS by enumeration, sole diff
`schema_version 15→16`). **DEPLOYED (Sep 1, `main` `d028650`→`623aecf`):** live
gate PASS — balance + every monthly total byte-identical, sole structural diff
`schema_version 15→16`; migration #016 applied to the live `finance.db` (**live
schema now v16**), `pifinance`+`ledger-mcp` restarted, smoke OK. This closes the
last MIRAGE follow-up; every thread from the Aug 8 review and its red-team
offshoots is now remediated and live.

**Sep 1, 2026 — audit P3 cleanup DEPLOYED (`623aecf`→`41abbd9`).** A final sweep
of the PDF for domain-section findings the 12-item action plan hadn't enumerated
turned up four verified P3s, all low-risk hardening, closed as one increment:
(§7) `it.status` (class/data-status/aria-label) and `g.target_date` now go through
`esc()` — the render no longer silently depends on server validation,
mutation-proven (a hostile status broke out of the attribute pre-fix); (§16)
`ops_audit`'s `int(limit)` returns a clean 400 on `?limit=abc` instead of a 500,
matching the sibling routes; (§6) `Param` gained optional `minimum`/`maximum`,
surfaced by `param_schema` so the two prose-only bounds (create_bill.due_day
1–31, set_item_interval.days 1–365) are model-visible, the verb still enforcing
them; (§6) `run_ask` caps client-held history to the most recent
`max_history_msgs` (24) so a long chat can't grow the request unbounded. Each
regression-tested; suite 725→**728**, render 176→**177**. Live gate PASS
**zero-diff**, no migration (schema stays **v16** — 016 already live from F2).
**The Aug 8 review is now exhaustively closed** (action plan, Tier 3, both MIRAGE
offshoots, every verified P3); only off-repo ops residuals remain (live
tailnet-ACL check, `pi-deploy.md` path/PAT tidy, optional `pip-audit` bump).

**Sep 16, 2026 — nightly backup INSTALLED LIVE on the Pi + out-of-tree guardian
refreshed (ops/config only; no schema/verb/money path, balance gate N/A).** The
Ops guardian fired 🟡 AMBER — "newest backup is 352h old (> 168h) — no fresh
safety net". Root cause was two-fold and unrelated to any code regression: (a)
the nightly-backup increment built Aug 6 (`NIGHTLY-BACKUP-DESIGN.md`) had never
been installed on the Pi, so the only backups were deploy-time
`finance.db.bak-*`, whose newest the guardian read as ~352h old (a key rotation
is not a deploy, so nothing had refreshed the pool); (b) the *live* guardian was
still the pre-Aug-6 build, running out-of-tree from
`/home/altamash/pifinance-ops/ops-health-check.sh`, so the redeploy's `git pull`
in `~/pifinance` never updated it — and its retired `MAX_BACKUP_AGE_H=168`
deploy-pool age check was (by its own old logic) correctly flagging the stale
deploy pool. Both halves were required to clear the amber: installing the
nightly timer alone would leave the old guardian still watching the deploy pool,
and refreshing the guardian alone would report "no nightly snapshot found". Fix:
(1) installed `pifinance-nightly-backup.{service,timer}` (sed `pi`→`altamash`,
`enable --now`) + ran one immediate `deploy/nightly-backup.sh` →
`finance.db.nightly-2026-09-16-085234`; (2) overwrote the out-of-tree guardian
with the current two-pool version (`MAX_NIGHTLY_AGE_H=30`; deploy-pool age check
retired, restorability + count checks kept). Re-run verdict **🟢 GREEN**:
`✓ newest nightly snapshot 0h old (finance.db.nightly-2026-09-16-085234) …
passes integrity_check … 3 nightly snapshot(s) retained`, deploy pool 10 files
restorable, disk 2%, sync 2h. The `ANTHROPIC_API_KEY` rotation done earlier this
session is confirmed live in the same run ("✓ ANTHROPIC_API_KEY has 30 day(s)
left"; the earlier ~Sep 17 expiry is retired). **Follow-up surfaced, NOT fixed:**
the guardian's ops-alert GitHub-issue bridge is failing on every amber/red
("GitHub issue POST failed — check OPS_ALERT_GH_TOKEN / repo / network") —
likely an expired/revoked `OPS_ALERT_GH_TOKEN` PAT; a green run does not exercise
it, so it stays hidden until the next amber. Rotate that PAT or alerts will not
reach GitHub. `NIGHTLY-BACKUP-DESIGN.md` status flipped BUILT→INSTALLED LIVE.

**Oct 29, 2026 — migration #017 + `set_bill_pay_details`: where each bill is
paid, and whether it's on autopay (on `claude/bill-pay-details`, NOT deployed).**
After the move to the new apartment the household's bills live on several sites
(the landlord's resident portal, the utility's billing service, the internet
provider), and the Calendar tab could say *when* each is due but not *where* to
pay it or whether it already pays itself. Migration #017 adds `bills.pay_url`
(TEXT, NULL = not recorded) and `bills.autopay` (INTEGER NOT NULL DEFAULT 0,
CHECK 0/1), guarded-idempotent; schema v16→**v17**. The verb
`set_bill_pay_details(db, actor, bill_id, data)` (registered in CORE-DESIGN)
sets either or both: the link must be a plain https URL with a real host (a bare
`avalonaccess.com` gains `https://`; blank clears; http:, javascript:, userinfo,
whitespace and >300 chars refused — proven-fail-first by re-allowing http), a
key absent from the payload keeps its value, audit carries before/after.
`bill_to_json` is untouched so the byte-frozen `/api/bills` (API parity) can't
move; the new fields ride `GET /api/bills/pay-details` (host derived on read)
+ `PUT /api/bills/<id>/pay-details` (thin caller). Frontend: the agenda shows
"Pay at <host>" (new tab, `noopener noreferrer`, re-checked https + `esc()`)
and an autopay mark per bill, the summary adds "· N on autopay" (a COUNT, no JS
money math), and the bill dialog gains "Pay at" + "On autopay" fields (a second
write only when they changed). No derivation reads the columns. Suite 728→**743**,
render 177→**180**. GATE PASS by enumeration (sole diff `schema_version 16→17`;
balance + every monthly total byte-identical, synthetic seed-42 dev.db with
income). **Awaits Alta's merge + Pi deploy** — the Pi is offline after the
move (Tailscale to be reconnected); after deploy the household's bills are
entered in the app (rent, electric+gas, internet) with their pay links.

**Nov 1, 2026 — rent & bills Phase 1: `link_bill_payment`, a bill paid by the
bank charge that paid it (on `claude/bill-link-charge`, NOT deployed).** The
household's rent and utilities are now real bills, and some are paid from a
SimpleFIN-synced account. Mark paid always logged a NEW transaction at the bill's
amount, so a bill paid from a synced account appeared twice — once as the
imported debit, once as the logged payment — in spend AND in who-owes-whom. The
new verb `link_bill_payment(db, actor, bill_id, {period, txn_id})` (registered in
CORE-DESIGN) records that an existing transaction is the payment: it writes only
the `bill_payments` row (`txn_id` was always a nullable FK, so **no migration**),
with `paid_on` = the charge's own date, plus the audit row. It refuses an inflow,
a settlement, a transfer, a charge already linked to any bill (one charge pays
one bill for one month), and a period already paid. `unmark_bill_paid` now
deletes only a transaction it logged itself (`source='bill'`); a linked charge is
kept and the audit records `kept_transaction` (the logged-payment path and its
audit shape are unchanged — proven-fail-first by forcing the old delete).
`bill_variance` needed nothing: it already reads the actual amount through
`bill_payments.txn_id`, so a linked charge reports "over/under its usual" for
free, and `cash_flow_forecast` stops counting the bill as remaining. Read side:
`bill_link_options(db, bill_id, period)` (outflows from 10 days before the month
to 10 days after, unlinked, not settlement/transfer/`source='bill'`; ranked by
amount closeness, then distance from the due day) + `GET
/api/bills/<id>/link-options`; `POST /api/bills/<id>/link` is a thin caller;
`DELETE /api/bills/<id>/pay` adds `kept_transaction` only when a charge was kept
(v1 `{"ok": true}` otherwise). Frontend: the Mark paid dialog lists those charges
("Paid from the bank? Pick the charge") with a Link button and a confirm; the
existing "log it as paid" path stays below for payments Ledger can't see; the
Undo confirm now says a linked charge stays. Suite **760** (+17 in
`test_bill_link.py`), render **183** (+3). GATE PASS **zero-diff** (synthetic
seed-42 dev.db with income; nothing on existing data calls the verb). Not
browser-smoked (cloud session, no browser on the app). Awaits Alta's review,
merge and Pi deploy.

**Nov 1, 2026 — rent & bills Phase 2: the actual amount and the split in Mark
paid (on `claude/bill-pay-amount-split`, stacked on Phase 1, NOT deployed).**
Electric & gas varies every month, and the Mark paid dialog hard-coded both the
bill's defined amount and a 50/50 split. `mark_bill_paid` now takes an optional
`amount` (what was actually paid): absent or blank keeps the frozen behaviour,
text / bool / Infinity / NaN / ≤ 0 / over the money cap are refused with nothing
written. The logged transaction, its audit `amount_cents` and `bill_variance`'s
actual all carry the sent figure; the bill definition is untouched, so next
month's usual is unchanged. The dialog gains "Amount paid" (prefilled with the
usual) and a "Payer's share (%)" field (default 50, hidden when not shared) in
place of the "Shared 50/50" checkbox; the bill dialog's "Amount" reads "Usual
amount". The Calendar agenda shows a paid bill's actual amount, with "usual $X"
beside it only when they differ, from the existing
`/api/analytics/bill-variance` read (no new endpoint; `/api/bills` stays
byte-frozen). No schema change. Suite **765** (+5 in `test_bill_pay_amount.py`),
render **185** (+2). GATE PASS **zero-diff** (synthetic seed-42 dev.db with
income). Not browser-smoked. Awaits Alta's review, merge and deploy (after #57).

**Nov 1, 2026 — rent & bills Phase 3: "Looks paid … Link it?" + "Track as bill"
(on `claude/bill-looks-paid`, stacked on Phase 2, NOT deployed).** Two commits,
both reads plus UI, no verb, no schema change.
(a) `bill_payment_candidates(db, period)`: for each active bill not yet paid for
the period, the one charge from `bill_link_options` within 10 days of the due
date that most likely paid it. It qualifies on the exact usual amount, or on a
merchant match with last month's linked charge (or a ≥4-letter word shared with
the bill's name — "Public Grid") within ±50% of the usual, since utilities vary.
Ranked same-as-last-time → name match → exact amount, then amount and date
closeness; each charge is offered to one bill at most and each bill gets one
charge. `GET /api/bills/candidates`; the Calendar agenda renders a "Looks paid:
Oct 30, $2,400.00. Link it?" chip on that unpaid bill, and the tap confirms then
calls the Phase 1 link route (never auto-links). Bare-callable (None → []) for
the tripwire; inflow/transfer/settlement/`source='bill'` exclusion and
reads-only (`total_changes` unchanged) pinned by hand in
`test_bill_candidates.py`.
(b) **Track as bill** — the Oct 30 prompt, built as written with one adaptation:
coverage is checked against the bill-variance rows renderAnalytics already
fetches (every active bill with its usual amount as integer `defined.cents`), so
there is no second fetch and no `Math.round` float bridge. Each MONTHLY detection
not covered by a bill (name-contains either way, or exact cents) gets a button
that opens the Add-bill dialog in add mode, pre-filled; the write is `create_bill`
on Save. `_cadence_label(30) == "monthly"` pinned as the literal the button keys
on. Suite **776** (+10 candidates, +1 cadence pin), render **191** (+6). GATE PASS
**zero-diff**. Not browser-smoked. Awaits Alta's review, merge and deploy.

**Nov 1, 2026 — rent & bills Phase 4: bill reminders in the calendar feed (on
`claude/bill-feed-alarms`, stacked on Phase 3, NOT deployed).** The subscribed
`.ics` feed already put each bill on its due date; now an occurrence that still
needs someone to act carries a `VALARM` (ACTION:DISPLAY, "<bill> due in 2
days", `TRIGGER:-P1DT15H` = 9:00 AM two days before, floating in the phone's
own zone — one constant, `BILL_REMINDER_TRIGGER`). Paid occurrences (logged or
linked — both are a `bill_payments` row) and autopay bills get none; goals and
shopping items get none. `calendar_events` adds `autopay` to bill rows (the #017
column; still no transactions read). The Help sheet's calendar paragraph says
so, plus the iPhone "Remove Alerts" caveat for subscribed calendars. Read-only
feed, no migration. The plan's optional Ask/MCP "mark rent paid / link it" tool
is NOT built (it needs its own two-phase design pass). Suite **780** (+4),
render **191**. GATE PASS **zero-diff**. Awaits Alta's review, merge and deploy.

**Nov 3, 2026 — receipt scan: photo → reviewed pantry update (on
`claude/receipt-scan`, NOT deployed).** Alta's ask: photograph a receipt so the
pantry updates itself and each item learns its store. Migration **#018**
(`receipts`, `receipt_lines`; photos never stored), verb **`record_receipt`**
(restock / add new staple / skip per line, all-or-nothing, double-save guard,
store filled only where empty, optional link to the bank charge, pantry tables
only), read-time derivations (`receipt_line_suggestions` with remembered-line
memory, `receipt_canonical_store`, `receipt_store_names`,
`receipt_charge_candidates` outflows-only, pure `receipt_totals_check`),
`receipt_reader.py` (one strict-tool Anthropic call, untrusted output bounded,
caller-safe errors), `POST /api/receipts/read` (session-only, rate-limited,
per-route upload cap; the app-wide 64KB cap stays) and `POST /api/receipts`,
and the review sheet. Flask floor raised to 3.1 for per-request
`max_content_length`. See the INVENTORY-DESIGN receipt-scan amendment. Tests:
`test_receipts.py` (+27, including "no money table changes" snapshots and a
balance check), suite **831**, render **199** (+8). GATE PASS against synthetic
seed-42 dev.db: exactly the enumerated diff (schema 17→18, two empty tables).
Re-gate on the Pi before deploy. Not browser-smoked; the reader is exercised with a
fake client only. Awaits Alta's review, merge and deploy.

**Nov 4, 2026 — Ask check-ins: the assistant asks first (on
`claude/ask-check-ins`, NOT deployed).** Alta's ask: let the chatbot start the
conversation, with a pop-up asking about restocks, budgets, spending patterns,
the pantry and bills. Cheap local rules decide WHICH check-ins exist
(`derivations.check_ins`, clock-free, household-wide): a bill coming due in 3
days or overdue this month and not on autopay; a bank charge that looks like it
paid a bill (replaces the due one); a budget at 90% or over; a category spending
jump (`anomaly_flags`, unbudgeted categories only); an unusual charge
(`unusual_charges`: at least 2× the merchant's median over the last year and $25
over, at least 3 prior charges, outflows only, no transfers, settlements or bill
rows); a stocked staple due to run out (`restock_forecast`, 2 days ahead, 45 days
late at most, snoozed items skipped); an order on the way for 7+ days. Each
instance has its own key, so next month's bill or the next restock asks again.
Migration **#019** (`check_in_mutes`, per person: `kind:<kind>` turns a kind off,
`<key>` with an optional `until` snoozes or dismisses one), verbs
**`mute_check_in`** / **`unmute_check_in`** (write only that table + audit).
Routes: `GET /api/check-ins` (capped at 3, with `total`, the kinds and live
mutes), `POST`/`DELETE /api/check-ins/mute` (session only). Read tool
`ledger_check_ins` for Ask and MCP; the Ask system prompt gets a CHECK-INS rule
(recheck with tools, never pay/settle/link/mark paid — point to the Calendar).
UI: a pop-up card that opens by itself at most once a day per device (then a dot
on the Ask tab), quick replies that are the app's own actions (open the
Calendar, pantry status through the existing route, snooze, dismiss) except
"ask" replies, which start an Ask conversation seeded with a hidden facts line.
**No model call happens until someone taps a reply that asks something.** No
background job on the Pi. Known gap: last month's unpaid bills aren't raised
(bills have no created_at, so freshly imported bills would false-alarm). Tests:
`test_check_ins.py` (+23), suite **854**, render **205** (+6). GATE PASS against
synthetic seed-42 dev.db migrated to v18: exactly the enumerated diff (schema
18→19, one empty table). Re-gate on the Pi before deploy. Not browser-smoked.
Awaits Alta's review, merge and deploy.

**Nov 4, 2026 — Settle up: "We're already even", fix from the breakdown, undo (on
`claude/settle-up-override`, NOT deployed).** Alta's ask: there was no way to look
at the charges behind the number and say "we were actually even already". Settle
up now has a **"We're already even"** mode: `settle_up` takes `method`
(`paid` default, or `already_even`) and an optional note (≤120 chars). An even
mark is exactly a settlement in the money sense (same amount, splits and
`settles` links, so the balance lands on zero the same way) but is labeled
"Marked even, no money moved", can't be dated in the future or before the last
settle-up, and records method and note in its audit row. Undo is deleting that
row, which reopens what it closed; the last settle-up shows an Undo, and a
settle-up row in Activity opens the same undo. `derivations.settlement_history`
(method read from the audit row, legacy rows read as paid);
`GET /api/settle/history`; `/api/settle/breakdown?as_of=` for the even-as-of
amount, and each breakdown line now carries its transaction so tapping it opens
the edit dialog (fix who paid or whether it's shared) and returns to Settle up.
The landing hero reads from the viewer's side ("Charlee owes you") and says when
you last settled or marked even. No migration, no schema change. Tests:
`test_settle_even.py` (+13), suite **867**, render **210** (+5). GATE PASS
zero-diff (45 values) on synthetic seed-42 dev.db. Not browser-smoked. Awaits
Alta's review and merge.

**Nov 4, 2026 — whose bank account is it (on `claude/account-owners`, stacked on
`claude/settle-up-override`, NOT deployed).** Alta's report: Activity sometimes
names Altamash for Charlee's charges. Root cause: `simplefin_sync.py` stamped
every imported row `paid_by = SYNC_PAID_BY` (Altamash), whatever account it came
from, so Charlee's card charges read "Altamash paid" and the balance asked
Charlee to pay back half of her own spending. Migration **#020** (`bank_accounts`:
account id, SimpleFIN name, owner, NULL = not set). Verbs **`note_bank_account`**
(sync only; insert or rename, audit only on a change, never the owner) and
**`set_account_owner`** (UI session only; never rewrites a past row). The sync
notes each account and credits its owner for new imports, falling back to
SYNC_PAID_BY when none is set. Derivations `bank_accounts` (per account: charges,
how they're credited, mismatches, open mismatches) and `payer_fixes`. Routes
`GET /api/accounts`, `GET /api/transactions/<id>/account`,
`PUT /api/accounts/<id>/owner`. UI: a "Whose accounts?" sheet reached from
Activity and from Settle up; after changing who paid on a bank charge, the edit
dialog offers to set that account's owner. Past rows: **`fix_payers.py`**,
dry run by default on a temp copy, `--apply` writes a backup first, re-credits
through `edit_transaction` (only `paid_by` changes), leaves charges a settle-up
closed alone unless `--include-settled`, and checks every amount, monthly total
and the row count stayed the same while printing the balance before and after.
Tests: `test_account_owners.py` (+16), suite **883**, render **211** (+1). GATE
PASS against synthetic seed-42 dev.db at v19: exactly the enumerated diff
(schema 19→20, one empty table; `notes/020-gate-expectation.seed.json`). Not
browser-smoked; not run against real data. Joint accounts (one account, both
people) are not modeled; a follow-up if needed. Awaits Alta's review and merge.

**Nov 4, 2026 — joint bank accounts (on `claude/joint-accounts`, NOT deployed).**
Alta's word: no joint account today, but plan for one. Migration **#021** adds
`bank_accounts.joint` (NOT NULL DEFAULT 0). "Joint" in Whose accounts? sets it
(member stays NULL; `set_account_owner(..., joint=True)`, refused with a
member). Meaning: a joint account's money is already both of yours, so its
charges are household spending that moves nobody's balance. No new balance
math: the sync imports a joint charge as shared with the payer's share at 100%
(paid_by = SYNC_PAID_BY), so `compute_balance` finds no non-payer share.
"Joint" is derived for display (`_is_joint_charge`: synced outflow, joint
account, shared, payer share 100%), never stored; the Activity feed carries
`joint` and the row reads "Joint · joint account" with no payer named.
`bank_accounts` counts joint accounts' charges not yet recorded that way as
mismatched; `payer_fixes` / `fix_payers.py` fix them through `edit_transaction`
(`is_shared` true, payer share 100; who paid untouched), settled rows skipped
by default as before. A one-person-funded "joint" account should just be set
to that person instead. Tests: +6 in `test_account_owners.py`, suite **889**,
render **212** (+1). GATE PASS on synthetic seed-42 dev.db at v20: exactly the
enumerated diff (schema 20→21; `notes/021-gate-expectation.seed.json`). Not
browser-smoked. Awaits Alta's review and merge.

**Nov 4, 2026 — new synced charges start as the owner's own (on `claude/start-own-not-shared`, NOT deployed).**
Why: the sync imported EVERY outflow shared 50/50, so card bill payments,
person-to-person payments and each person's own purchases all counted as
half-owed, and the balance drifted. Alta chose to leave already-settled rows as
they are and asked that drift not recur. Migration **#022** adds
`bank_accounts.shared_default` (NOT NULL DEFAULT 0, so every card now starts
charges as the owner's own spending). `derivations.import_share` decides each
new outflow, strongest signal first: joint account (shared at payer 100%);
same merchant as the bank charge last linked to an active bill and within ±50%
of its usual amount (copies that charge's split, so rent stays split); the
latest synced charge from the same merchant whose Shared setting a person
saved (`edit_transaction` by a `ui:`/`mcp:` actor with `is_shared` in
`changed`; never the sync or a script); money movement (card payments, Venmo,
Zelle, Cash App, fees, interest, transfers: own); then the card's
`shared_default`. New verb `set_account_shared_default` (session only) and
`PUT /api/accounts/<id>/shared`; Whose accounts? gets "New charges start as:
Mine / Shared 50/50" per card. Nothing past is rewritten. Tests: +11 in
`test_import_share.py`, +1 sync test, suite **902**, render **213** (+1). GATE
PASS on synthetic seed-42 dev.db at v21: exactly schema 21→22
(`notes/022-gate-expectation.seed.json`); `verify_live_migration` from v21:
balance and monthly totals unchanged. Not browser-smoked. Awaits Alta's review
and merge.

**Nov 20, 2026 — Pantry: "Need to buy" fits a phone (on
`claude/ledger-pantry-refinement-fda8ff`, NOT deployed).** At 375px each
Need-to-buy row carried a status badge, a deadline badge, Got it, 📅 and 💤,
which cut names to "AA b…" / "Banan…" and hid a dated one-off's name entirely.
Rows are now icon · name · Got it · ⋯: why it's on the list (Out / Low /
One-off, then "by <date>", red when past, then any note) sits under the name,
and 📅 / 💤 move into a ⋯ menu (a native `<details>`; one open at a time,
closes on an outside tap or Escape). The menu also gives a one-off "Don't need
it", which takes it off the list without counting as bought (the existing
`DELETE /api/inventory/<id>` → `archive_item`; staples still stop tracking only
from Staples). Counts now agree: the header pill was "N running low" (low/out
staples) and the greeting's "N things on the list" included snoozed items, so
the tab could say 5, the greeting 8 and the list 7. Both now count the
not-snoozed list (`Render.activeListCount`, snooze judged against the client's
today as the tab already did); the greeting's sheet lists snoozed rows under
their own heading, outside the count, and the greeting refreshes after each
Pantry render instead of only with Home. "Got everything (N)" moved directly
under the rows it checks off, ahead of the On-the-way / Snoozed drawers.
Frontend only: no route, verb, derivation or schema change. Render **246**
(+3 checks, 6 updated), suite **916** OK. GATE PASS zero-diff (40 values) on
synthetic seed-42 dev.db, origin/main vs this tree. Browser-smoked at 375px in
dark and light: no name clipped (150px each, was ~50), menu opens/closes,
Don't need it and Snooze work, greeting and pill both track Got it. Next
candidate from the same review: "Bought a lot — track it?" offers any merchant
(gas, dining, transit, the grocery store itself); it needs a pantry-category
filter, which needs Alta's call on which categories count.

**Nov 20, 2026 — Pantry: "Bought a lot — track it?" offers pantry merchants
only (on `claude/pantry-staple-categories`, NOT deployed).** The card offered
every merchant bought on 3+ days, so it suggested gas stations, restaurants,
transit and record shops as staples (13 on the synthetic dev.db). Alta's call:
only Groceries, Household and Pets. `derivations.new_staple_suggestions` now
counts only outflows whose category is in the new `PANTRY_CATEGORIES`
(groceries/grocery, household, pets/pet; compared with `lower(trim())`, since
categories are free-form tags), so a merchant's purchases in other categories
don't count toward its 3 days. Every caller reads the same function: the Pantry
card, the pantry pulse, the Ask and MCP inventory tools. On the dev.db the card
drops to 5 (a pet store, a household supplier, a hardware store, two grocery
stores). The grocery stores themselves still appear, since Groceries was
chosen; the existing exclusions (already tracked, subscriptions, settlements,
transfers, inflows) are unchanged. Read-only derivation, no schema/verb/money
path. Tests: +3 in `test_item_verbs.py`, each proven to fail on the old code
first; suite **919** OK, render **244**. GATE PASS zero-diff (40 values) on
synthetic seed-42 dev.db. Browser-checked the card at 375px.

**Nov 20, 2026 — Architecture Map: long columns no longer overlap the detail
row (on `claude/trace-map-fit`, NOT deployed).** Alta's report: on the Agents
tab's Architecture Map (`/trace`), the Write verbs ran into the "Widest write
surface" row. Cause: `#canvas` was a fixed 1060px while the verb list (46) ran
to 1327px and the derivation list (48) to 1396px; the column headers were also
allowed to shrink, which squashed them. Fix: the canvas is now
`min-height: 1060px` and grows with its tallest column; `.col-head` is
`flex: none`; and `fitColumns()` gives any column too long for the base height
tighter rows (`.col-body.dense`: 1px gap, 2px padding), re-run when fonts
load. Today that fits both long columns with the canvas only 53px taller
(1113px). Stress-tested in the browser with 40 extra verbs (86): the canvas
grew to 1949px and no node crossed its header or the detail row. Tracing still
works. Frontend only (`static/trace-web.html`, `static/trace-web.js`); suite
**916** OK, render **244**, GATE PASS zero-diff.

**Nov 21, 2026 — deploy.sh remembers the last completed deploy (on
`claude/deploy-marker`, NOT deployed).** Alta hit "nothing to deploy" re-running
`deploy/deploy.sh origin/main`. That time it was correct (the Pi was already on
`b7a954f`, the #80–#82 merge, and serving it), but it exposed a real trap: the
no-op guard compared the target with HEAD, so a deploy that died after its
checkout (pip, migrate, restart) left HEAD on the new commit and a plain re-run
refused. Now `.deployed-sha` (gitignored, `.deployed-sha*`) records the target
only after the smoke check passes. With no explicit `<old_ref>`, the gate
baseline is the marker, falling back to HEAD when there's none (or it names no
commit, with a warning). Target == marker → "already deployed", exit 0, no
backup, no service touched. HEAD past the marker → a note that an earlier run
stopped partway, then the full backup → gate (from the marker) → apply → smoke
→ marker. With no marker and HEAD at the target it still refuses, now naming
the `deploy/deploy.sh origin/main <previous-sha>` way to finish. An explicit
`<old_ref>` still wins. `deploy/CHEATSHEET.md` explains both messages. Tests:
new `tests/test_deploy_marker.py` (7) runs the REAL script against a scratch
Pi checkout (bare origin, stubbed sudo/systemctl/curl/sleep/pip/gate/migrate),
6 of them failing on the old script first; suite **926** OK, render **246**,
GATE PASS zero-diff. Bootstrap note: the deploy that ships this runs the OLD
copy of deploy.sh (bash keeps reading the file it opened), so the marker first
appears after the following deploy; until then the HEAD fallback is today's
behaviour. Side finding, not changed: deploy.sh exits 2 silently if `.env` is
missing (the `PORT=` grep under `pipefail`); the Pi always has `.env`.

**Dec 23, 2026 — Home: delete a bill from "Coming up" (on
`claude/beautiful-lehmann-c50581`, NOT deployed).** Each row on Home's Coming
up card has a × that deletes that bill. Every row there is a bill, so this is
the existing `delete_bill` verb through the existing `DELETE /api/bills/<id>`
(soft delete, audited, past payments kept): no new route, verb or migration.
Because a bill is a monthly definition, the confirm names it and says it stops
showing up every month. The row markup moved out of `app.js` into the pure
`render.comingUpHTML`; the Edit bill dialog and the × share one `deleteBill()`,
which now also reports a failed delete (e.g. the other person got there first)
and refreshes. The overdue/upcoming badge moved under the bill's name so the
name stays readable at 375px. Tests: +5 render checks, +1 route test (the bill
leaves this and later months; balance, totals and past payments unchanged).
Suite **927** OK, render **251**, GATE PASS zero-diff (46 values) on synthetic
seed-42 dev.db. Browser-checked at 375px: cancel, delete, stale row, dialog.

**Dec 23, 2026 — Bill delete asks in the app's own dialog (on
`claude/bill-delete-dialog`, NOT deployed).** After #89 deployed, Alta reported
that OK in the delete prompt did nothing. The prompt was the browser's native
`confirm()`; an embedded browser can answer it "no" whatever is tapped, and the
code then returned silently (reproduced in the Claude desktop pane; inferred,
not observed, for Alta's browser). #89's browser check had stubbed `confirm`,
which is why it missed this. The × and the Edit bill dialog now open
`#dlg-bill-del`, an in-app dialog that also shows a failed delete inline. The
other native `confirm()` prompts (goals, budgets, transactions, settle-up,
undo payment, ...) are unchanged and have the same weakness. Frontend only.
Suite **927** OK, render **252** (+1, failed on the old code first), GATE PASS
zero-diff. Checked with real clicks, nothing stubbed.

**Dec 23, 2026 — Every confirmation uses the app's own dialog (on
`claude/in-app-confirms`; shipped in PR #91, DEPLOYED Dec 26).** Follow-up to the bill-delete fix:
all native `confirm()` and `alert()` calls in `app.js` are gone. One shared
`#dlg-ask` (replacing the bill-only `#dlg-bill-del`) is driven by `askFirst()`:
it asks, runs the write with both buttons locked (one tap, one write), shows a
failure in place and re-reads the page. `tell()` is the same dialog as an error
notice. Converted: delete bill, transaction, goal, category; remove budget;
undo payment, undo settle-up; link a charge; whose account; got everything;
take off the list; stop tracking. Several of these used to fail silently.
Wording, routes and verbs are unchanged. Destructive questions start on Cancel.
Not changed: six native `prompt()` text boxes (budget limit; pantry match,
store, need-by, snooze, cadence). Frontend only. Suite **927** OK, render
**252** (the check now covers all of app.js; failed on the old code first), GATE
PASS zero-diff. All 12 driven in the browser, Cancel then confirm, unstubbed.

**Dec 26, 2026 — Coming up: Add bill, exact due dates, one-time bills
(migration #023, on `claude/adoring-bouman-8a22c6`; shipped in PR #91, DEPLOYED
Dec 26).** Home's
Coming up card has an Add bill button: name, amount, exact due date, recurring
or one-time. Overdue rows say when ("overdue · Dec 23"); upcoming rows and the
delete × are unchanged. A bill used to be only "day N, every month, forever", so
#023 adds `bills.start_period` (NULL = every month, every existing row) and
`bills.one_time`; the exact date is `start_period` + `due_day`, stored once. A
recurring bill needs the start too: added in December for Jan 15, it must not
read as overdue for December. Which months a bill is due in is one rule
(`derivations.BILL_DUE_IN_SQL` / `bill_due_in`), used by the bill list,
dashboard, snapshot, variance, looks-paid, .ics feed, check-ins and both payment
verbs. New `upcoming_bills` + `GET /api/bills/upcoming` feed Home, sorted by real
date; an unpaid one-time bill stays listed after its month ends, and the
cash-flow forecast counts it in its own month and in the current month only.
Duplicates: with a due date, `create_bill` refuses a same-name bill due in the
same month; the v1 `due_day`-only payload (Ask) is unchanged and has no such
check. Recurring `/api/bills` rows keep the frozen shape; only one-time rows
add `one_time`/`due_date`. "Track as bill" now pre-fills the next predicted
charge date, so the bill starts then. Tests: `tests/test_bill_schedule.py` (25,
failed first) + 3 render checks; suite **952** OK, render **255**, GATE PASS by
enumeration (sole diff schema_version 22→23) on synthetic seed-42 dev.db.
Browser-checked at 375px on synthetic data: one-time, recurring and overdue adds,
refresh, duplicate refusal, edit, pay, delete.

**Dec 26, 2026 — The two entries above, recovered onto one branch
(`claude/recover-dialogs-add-bill`, PR #91, DEPLOYED).** Both worktrees
were lost uncommitted; the edits were replayed from the session records onto
`9980b61`. One place was rewritten because both had changed it: `unpayBill` in
`app.js` now asks through `askFirst()` AND undoes the bill's own month, read
before the dialog opens (a failed try re-renders, which clears `_bills`).
Combined: suite **952** OK, render **255**, GATE PASS by enumeration (sole diff
schema_version 22→23) on synthetic seed-42 dev.db.
**DEPLOYED (Dec 26, `9980b61`→`aa1e87f`):** `deploy.sh origin/main` on the Pi,
live real-data gate PASS (balance and every monthly total unchanged to the cent;
sole structural change schema_version 22→23), migration 023 applied (**live
schema v23**), `/api/status` OK.

**Dec 28, 2026 — The last useful fixes from `rework`, and the release helper
corrected (on `claude/port-rework-fixes`, NOT deployed).** Four commits on the
retired `rework` branch (PR #48, a Sep 8 proofread) never reached `main`. Ported:
AGENT-DESIGN, CORE-DESIGN and migration #016's docstring now say what the code
does (approvals last ~24 hours, and only a signed-in person can confirm); the gzip
figures in `app.py` and `requirements.txt`; and `activity_digest`, whose
`by_actor` / `by_action` now leave out the bank sync, so a charge someone adds by
hand is counted on its own (`sync_writes` and `total` are unchanged). Not ported:
the changes to `deploy/change_digest.py` and its test, both removed on Nov 5.
`.claude/agents/ledger-release.md` compares the PR's branch with `main` instead of
`rework`, merges by PR, and no longer says `deploy.sh` leaves `ledger-mcp` down.
No schema, verb or money path. The digest test failed on the old code first; suite
**952** OK, render **255**, GATE PASS zero-diff on synthetic seed-42 dev.db.
