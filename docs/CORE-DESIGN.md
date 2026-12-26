# Design: The Core Grammar

The constitution for Ledger's rework: the target architecture (nouns,
verbs, policies, derivations) and the ordered migration path that reaches
it without the app having a single broken day.
Status: **ratified — this document governs the rework branch.**

## What this document is

INCOME-DESIGN.md specs a feature. AGENT-DESIGN.md specs a surface. This
document is the parent both hang off: it defines what the data *means*,
how it is allowed to *change*, and the pipeline by which the running app
becomes the redesigned app. New ideas get checked against this doc.
Increments on the rework branch get reviewed against it. Where this
document and a feature doc disagree, this document wins and the feature
doc gets amended (amendments to both are listed at the end).

## The core claim

Two claims, actually.

**A rewrite is a migration sequence, not a greenfield.** Ledger is live,
holds real financial history, and has a second user who did not sign up
for downtime. So the rework is not "Ledger v2" — it is a target grammar
plus an ordered list of small steps, where the app is deployable after
every step, every step is rehearsed on a copy of the real database first,
and no step merges without proving the numbers didn't move. The most
dangerous event in a working app's life is its owner rewriting it to
honor a theory; the pipeline below exists to make that event boring.

**Versatility comes from grammar, not engine.** The lesson taken from
studying Palantir's Ontology, scaled to a Pi: a system stays cheap to
extend when it has typed nouns (every row's meaning is explicit), governed
verbs (every write is a named, validated, audited action), policy at one
chokepoint (not scattered through queries), and aggregates derived on
read. Adding a use case must never reopen the question of what the data
means. Everything in this document serves that property; everything that
serves only scale we don't have is refused at the bottom.

## The invariants (not up for debate)

1. **Every write is a named action.** One verb per kind of change,
   defined once in `actions.py`: validate → edit → side effects → audit.
   Flask routes, the sync script, and MCP tools are thin callers. No
   caller writes SQL against mutating tables directly.
2. **The household is the tenant.** One SQLite database is one household,
   forever. No query crosses households because no query ever could.
   Per-household data stays small permanently, which is why invariant 6
   is safe permanently.
3. **Member count is data, never schema.** A household has 1..N members
   stored as rows. No code and no column may assume N=2. Features that
   only make sense for some N gate themselves with submission criteria
   (a check inside the verb), not with forks in the codebase.
4. **Every aggregate declares which types it counts.** `true_income` is
   paychecks only; spending is outflows net of refunds; transfers count
   nowhere. An aggregate whose inputs can't be stated in one sentence
   doesn't ship. (This is INCOME-DESIGN's thesis, promoted to a system
   rule.)
5. **Links are additive and reversible.** Relationships between
   transactions — refund to purchase, settlement to what it settles —
   live in the `links` table. Creating a link mutates nothing; deleting
   one reverts everything. (Bill-to-payment linkage is not a link: the
   `bill_payments` table already is that relationship — hardening
   disposition 3.)
6. **Nothing derived is stored.** Balance, totals, summaries, savings
   rate: computed on read by named functions, and every surface (SPA,
   MCP, future anything) calls the same function. At household scale this
   is correct forever, not a placeholder for a cache.
7. **Schema changes ship only as numbered, idempotent migrations** run by
   the migration runner, in order, recorded in `schema_version`. No
   ad-hoc ALTER statements, ever, including on dev copies.
8. **`main` is always deployable.** Nothing merges without passing the
   balance gate against a copy of the real database. The Pi only ever
   runs merged, gated code.

## Settled decisions

Formerly open questions, now closed. Recorded here so they stay closed.

**Income visibility: full transparency.** Both members see all rows,
income included — matching how the rest of the app works. One courtesy to
the future: consolidated reads pass through a single
`visible_to(row, member) -> bool` that returns `True`. It costs one
function and means any future household wanting a different answer
changes one place instead of excavating every query. (Closes
INCOME-DESIGN open question #1, which was blocking the income build.)

**One repo, one lineage.** The current deployed state gets tagged `v1.0`
before any rework commit lands. The rework happens on a branch and merges
back in small gated increments. There is no second project, no long-lived
mega-branch, no big-bang cutover. Products fork only when they are
genuinely different software (a hosted control plane, someday, maybe);
the core app never forks.

**Architect for N, ship for ≤2.** The schema stops encoding two-ness
(members and splits, below). The settlement *feature* keeps a N≤2
submission criterion until real households with more members ask for it —
N>2 settlement is a debt-graph product with its own UX questions and gets
its own design doc if that day comes. A household of one is fully
supported: the sharing layer simply lies dormant (no split rows, balance
hidden, settle-up unavailable), and the personal core — transactions,
income, rules, bills, goals, agent — is identical at every N.

**Split semantics normalized at migration time.** The deployed split
column and its interpretation ambiguity (payer's share vs. a fixed
person's share) are resolved once, during migration #002, by converting
every shared transaction into explicit per-member split rows. After #002
there is exactly one representation and the old column is dropped. The
ambiguity does not survive into the new grammar with a compatibility
flag.

**Hardening dispositions (July 2026).** Four questions raised by the
rework-hardening review (docs/REWORK-HARDENING-BRIEF.md), settled:
(1) *N-member*: the schema is N-ready; routes, sync, setup, and the
balance presentation remain explicitly two-person as a named, bounded
transition state that ends as verbs land with submission criteria.
(2) *Floats*: all money computation is integer cents (`derivations.py`
guarantees it); dollars-as-floats persist only at the JSON presentation
edge until a deliberate API-versioning increment retires them.
(3) *bill_payment link*: dropped from the link vocabulary — the
`bill_payments` table already is the bill-to-transaction relationship,
which a transaction-to-transaction link cannot express.
(4) *Atomic audit*: a verb's audit row commits in the same SQLite
transaction as its edit, from the first verb extracted.

## Nouns

Conventions unchanged: integer cents, ISO-8601 text timestamps. As in
AGENT-DESIGN.md, where deployed `schema.sql` spellings differ from names
used here, the deployed spelling wins; roles are what matter.

### New and changed tables

```sql
-- Migration bookkeeping. Created by migration #001, which also creates
-- the runner that reads it.
CREATE TABLE schema_version (
    version     INTEGER PRIMARY KEY,     -- migration number
    applied_at  TEXT NOT NULL,
    description TEXT NOT NULL
);

-- The household's people. Generalizes `users`: same auth role, no
-- hardcoded count. Members are never deleted — `active=0` handles
-- departures, so history stays attributable.
CREATE TABLE members (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    -- existing auth columns migrate over unchanged
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);

-- How a shared transaction divides. Basis points, not floats; rows, not
-- a percentage column — a percentage can only split between exactly two
-- parties, which is precisely the assumption being retired.
CREATE TABLE splits (
    transaction_id INTEGER NOT NULL REFERENCES transactions(id),
    member_id      INTEGER NOT NULL REFERENCES members(id),
    share_bp       INTEGER NOT NULL CHECK (share_bp BETWEEN 0 AND 10000),
    PRIMARY KEY (transaction_id, member_id)
);
-- Invariant (enforced by the verbs, verified by the gate): for a shared
-- transaction, share_bp sums to 10000. Unshared transactions have no
-- split rows at all.

-- Typed relationships between transactions. Additive metadata: creating
-- one changes no row; deleting one reverts everything.
CREATE TABLE links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    link_type   TEXT NOT NULL,   -- 'refund_of' | 'transfer_pair'
                                 -- | 'reimburses' | 'settles'
    from_id     INTEGER NOT NULL REFERENCES transactions(id),
    to_id       INTEGER NOT NULL REFERENCES transactions(id),
    created_by  TEXT NOT NULL,   -- actor string, same vocabulary as audit
    created_at  TEXT NOT NULL,
    UNIQUE(link_type, from_id, to_id)
);
```

`transactions` changes shape in two migrations, not one. #002:
`paid_by` becomes a member id (payer for outflows; for inflows it means
*owner*, per INCOME-DESIGN), the split column is exploded into `splits`
rows and dropped. Later, the income build adds `direction` and
`income_type` plus the `income_rules` table exactly as INCOME-DESIGN
specifies — that design is unamended except that its people-references
are now member ids.

`audit_log`, `api_tokens`, `pending_actions` are as specified in
AGENT-DESIGN.md, with one amendment: `api_tokens.user_id` references
`members`, and `audit_log` receives rows from *every* write path — UI
and sync included — not only the agent's. A log that covers one actor
can't answer "why does this row look like this," which is the only
question it exists to answer.

### Why members replaces users rather than sitting beside it

Same table, honest name, no count assumption. Keeping `users` as "the
two people who log in" next to `members` as "the people money is about"
would mean every person exists twice and the tables drift. One table,
one row per human, `active` for lifecycle. The N=1→2 transition — or
2→3, or a roommate leaving — becomes an INSERT or an UPDATE, never a
migration. Household composition is data.

## Verbs

The action registry. Each verb lives in `actions.py` with the same
four-part contract: **validate** (including submission criteria),
**edit** (one SQLite transaction), **side effects** (after commit:
notifications, rule runs), **audit** (one row, always). Actor vocabulary
is shared with AGENT-DESIGN: `ui:<member>` | `sync` | `mcp:<token-label>`.

| Verb | Callers | Submission criteria (beyond validation) | Notes |
|---|---|---|---|
| `record_transaction` | sync, UI | — | Sync's insert path becomes a call to this; dedupe stays inside it |
| `edit_transaction` / `delete_transaction` | UI only | — | Deliberately absent from MCP (AGENT-DESIGN invariant 3) |
| `recategorize_transaction` | UI, Ask | delegates to `edit_transaction` (settlement freeze inherited) | Category-only facade over `edit_transaction` — the single narrow transaction-edit the in-app Ask tier may call (B1). Its schema (`PARAM_SPECS`, `additionalProperties:false`) admits only `transaction_id` + `category`, so it structurally cannot reach amount/splits/description; a category-only edit is proven not to move the balance or any month total. Confirm-first in the Ask prompt; reversible; audited as `edit_transaction` |
| `set_splits` | UI | shared rows only; shares sum to 10000 | Replaces direct split edits |
| `settle_up` | UI only | **requires exactly 2 active members during the bounded transition**; outstanding balance as of date | Server derives amount, ower, and zero-share split; client values are stale-state assertions; writes `settles` links to covered rows |
| `mark_bill_paid` | UI | optional `amount` positive, finite, ≤ the money cap | Creates the transaction and its `bill_payments` row in one edit. Amount = the optional `amount` (what was actually paid; utilities vary), else the bill's usual amount (the frozen default); `payer_share_pct` (default 50) sets the split. The bill definition is untouched, so `bill_variance` reports actual vs usual |
| `unmark_bill_paid` | UI | — | Removes the payment. If its transaction is the one `mark_bill_paid` logged (`source='bill'`), that transaction, its splits, and any links to it go too; a charge `link_bill_payment` attached stays untouched (a synced transaction is never deleted by an unmark) |
| `link_bill_payment` | UI | active bill exists; period YYYY-MM; `txn_id` an integer; no payment for the period; the transaction exists, is `direction='out'`, not a settlement, not `is_transfer`, and isn't already linked to any bill | "This bank charge is that bill." Writes only the `bill_payments` row (`paid_on` = the charge's date) + audit, creating no transaction, so the balance and every month total are unchanged by construction — the fix for a bill counted twice when SimpleFIN also imported its debit. Choices come from the read-only `bill_link_options` derivation |
| `create_bill` | UI, Ask | `one_time` boolean and needs `due_date`; with a `due_date`, no active bill of the same name is due in the same month | Creates the bill definition row; audit carries the created shape. Migration #023: `due_date` (YYYY-MM-DD) is stored as `start_period` + `due_day`, due once if `one_time`, else monthly from that month. The v1 `due_day`-only payload (Ask) still means every month, unchanged. Which months a bill is due in is one rule, `derivations.BILL_DUE_IN_SQL` |
| `update_bill` | UI | a new `due_date` leaves no payment on a month the bill would no longer be due in | Edits name/amount/due day/category, or a one-time bill's exact date; one-time vs recurring is fixed at creation; audit records the before-image and changed fields |
| `delete_bill` | UI | — | Soft delete (`active=0`) during the bounded transition, matching `delete_goal`'s posture; history (past payments) is untouched |
| `set_bill_pay_details` | UI | active bill exists; at least one of `pay_url` / `autopay` sent; `pay_url` a plain https link (bare host gains `https://`, blank clears, no userinfo/whitespace, ≤ 300 chars); `autopay` boolean | Migration #017. Where a bill is paid + whether it pays itself — the Calendar tab's "pay at …" link and autopay mark. Definition metadata only (no derivation reads it, never touches money); served by its own `GET /api/bills/pay-details` so the byte-frozen `/api/bills` shape is unchanged; audit before/after |
| `classify_inflow` | UI, MCP direct | row must be `direction='in'` | Lands with the income build |
| `set_transfer` | UI | row exists; not a settlement | Marks/unmarks a transaction as a transfer between the household's own accounts (`is_transfer` flag, migration #012). A transfer is neither income nor spend and isn't part of who-owes-whom — every money derivation excludes `is_transfer=1`. Corrects a SimpleFIN mis-sign (a credit-card "Payment Thank You" posting positive → read as income). Flag-only (no split mutation), so fully reversible; audit before/after |
| `create_income_rule` | UI, MCP two-phase | conflict check against existing rules | Two-phase via `pending_actions` when the caller is an agent |
| `set_rule_enabled` | UI, MCP direct | — | No delete; disabled rules keep history |
| `apply_rules` | UI, MCP two-phase | — | Dry-run preview first, per AGENT-DESIGN |
| `propose_action` | MCP two-phase | `action_type` ∈ {`create_rule`, `apply_rules`}; the underlying verb's validation must pass at propose time | AGENT-DESIGN step 4. Parks a frozen payload + computed preview in `pending_actions`; writes no audit row — nothing is executed yet. Records the proposing member (`proposed_by_user`, migration #016) from the authenticated identity. Returns a single-use confirmation token with a ~10-minute expiry |
| `confirm_action` | MCP two-phase | token exists, `status='pending'`, not past `expires_at`, **and the confirming identity is the proposer** (`proposed_by_user`, migration #016 — mismatch refused as not-found so it can't be told from a bogus token; a NULL/legacy proposer is unbound) | AGENT-DESIGN step 4. Marks the pending row `confirmed`, then dispatches the frozen payload to the underlying verb (whose own audit row is the executed-write record). Single-use; a re-confirm is refused by the status check |
| `link_transactions` / `unlink_transactions` | UI, later MCP | typed; both rows must exist; type-specific checks (e.g. `transfer_pair` needs opposite directions) | The tag-a-link workflow that makes refund/transfer/ reimbursement matching non-destructive |
| `create_goal` | UI, Ask | — | Creates the goal row; audit carries the created shape |
| `delete_goal` | UI | — | Hard delete during the bounded transition; audit captures the goal summary, contribution count, and saved total before the cascade |
| `contribute_to_goal` | UI | amount positive | Signed event row; the verb name carries intent |
| `withdraw_from_goal` | UI | amount positive | Stores the negative contribution row; intent lives in the verb name, not a sign the reader must infer (correction-pass disposition). `archive_goal`/`restore_goal` deferred to their own migration increment |
| `create_api_token` | UI (session only) | label required; `user_id` an active member; scopes ∈ {`read`, `read,write`} | AGENT-DESIGN step 1. Stores only the SHA-256 hash; returns the plaintext once. Token mint is browser-session-only — a bearer token can't mint more |
| `revoke_api_token` | UI (session only) | token exists | No delete; a revoked row keeps its audit trail and stops matching immediately |
| `add_item` | UI, MCP, Ask | name non-empty; `kind` ∈ {`staple`,`oneoff`}; `status` ∈ {`stocked`,`low`,`out`}; category optional | INVENTORY-DESIGN MVP. Creates a household staple or a one-off shopping need; audit carries the created shape. Never touches money |
| `set_item_status` | UI, MCP, Ask | item exists & active; `status` ∈ vocab (`stocked`/`low`/`out`, + `ordered` since #015 = bought, not arrived) | The routine interaction (mark low/out/stocked/ordered) — a direct write in the agent tiers (logged, reversible), like `classify_inflow`. A `oneoff` set `stocked` archives itself (bought → off the list) |
| `restock_items` | UI, Ask | `item_ids` a non-empty list (≤ 100, duplicates collapse); EVERY item exists & active before anything changes (all-or-nothing) | The trip verb (Pantry v2 inc 1): one action marks a bought set `stocked` — each item gets `set_item_status`'s exact edit (shared helper) and its OWN audit row, so the log stays per-item attributable. Never touches money |
| `record_receipt` | UI (session only) | `store` non-empty (≤ 60); `purchased_on` `YYYY-MM-DD` or blank; `total_cents` integer ≥ 0 or null; 1..150 `lines`, each `action` ∈ {`item`,`new`,`skip`} (`item` needs an active `item_id`, `new` a name); optional `txn_id` must be an outflow purchase within 3 days of the receipt, on no other receipt; ALL validated before any edit; a same store + date + total + line-count receipt is refused as a double-save | Receipt-scan amendment (migration #018). Saves a receipt a person reviewed line by line: matched items restock through `set_item_status`'s shared edit (own audit row each), `new` lines become stocked staples carrying the receipt's store (an existing same-name item is reused, never twinned), an item with no store gets this one, and every line is stored with the item it became — the memory the next review sheet reads. Writes `receipts`, `receipt_lines`, `items`, `audit_log` only. Never touches money |
| `set_item_store` / `set_item_need_by` / `set_item_snooze` | UI, Ask | item exists & active; store ≤ 60 chars; dates are `YYYY-MM-DD`; blank clears (NULL = the pre-#014 behavior) | Pantry v2 inc 2 metadata setters (migration #014): where it's bought (the store-grouped list), a deadline (urgency sort), a pause-until date (view-layer snooze — derivations stay clock-free). Deliberately do NOT bump `updated_at` (it's restock inference's since-bound; metadata is not a stock event). Never touch money |
| `rename_item` | UI (session; the PUT route is shared, but no Ask/MCP tool sends `name`) | item exists & active; name is text, trimmed, non-empty, ≤ 100 chars; no OTHER active item has it, ignoring case (a case-only change to its own name is fine); same text = no-op | Rename a pantry item from the Staples ✎ (Nov 14, 2026). The row keeps its id, so receipt mapping memory (`receipt_lines.item_id`), status, store, cadence, the shopping list and `item:<id>` history all follow with no rewrite. The one name-keyed read is `restock_suggestions`' fallback (no `restock_match` → match on the name), which follows the new name. Like the #014 setters it does NOT bump `updated_at`. No schema change. Never touches money |
| `change_password` | UI (session only) | member exists & active; current password verifies; new ≥ 8 chars and differs | The first write verb over `members`. Replaces the werkzeug hash; the audit row carries only the member id — never a password or hash. Route rate-limits wrong current passwords (5 / 15 min). No session revocation (signed cookies; later increment if wanted) |
| `merge_category` | UI | both names non-empty (into normalized: strip, ≤ 60); `from` ≠ `into`; neither is `Settlement`; `from` referenced somewhere | Categories are emergent tags, so "delete" = relabel every reference atomically (transactions all months, bills, pantry items; a budget follows the merge or retires if `into` has its own) — the caller must name a destination, which is what prevents orphans. Rename = merge into a fresh name. A relabel changes no money number |
| `rename_item` / `set_item_note` | UI | item exists | Small edits; audit records before/after |
| `set_item_match` | UI | staple exists & active | Sets/clears the OPTIONAL restock-match phrase (purchase-feed suggestions, INVENTORY-DESIGN step 5); blank clears it → detection falls back to the item name; audit before/after. Never touches money |
| `set_item_interval` | UI | staple exists & active; `days` is None (clear) or an integer 1..365 | Sets/clears a staple's manual restock cadence ("remind me every N days", INVENTORY-DESIGN step 5); when set, `restock_forecast` counts N days from `last_stocked_at` instead of inferring the median from purchase history; None clears it → back to the inferred cadence; audit before/after. Never touches money |
| `archive_item` | UI, MCP | item exists | Soft delete (`active=0`), matching `delete_goal`/`delete_bill`'s bounded posture; history untouched |
| `set_budget` | UI | category non-empty; amount positive (integer cents) | Analytics Tier C (BUDGETS-DESIGN). Upserts one category's monthly spending limit (`INSERT … ON CONFLICT(category) DO UPDATE`, reactivating a removed one); audit records before/after. A budget is a category limit, not a transaction — never touches money |
| `remove_budget` | UI | budget exists | Soft delete (`active=0`), matching `delete_bill`/`archive_item`'s bounded posture; the audit history is untouched. Never touches money |
| `mute_check_in` | UI (session only) | member exists & active; `key` is `kind:<kind>` or `<kind>:<subject>` with a real kind (`derivations.CHECK_IN_KINDS`), ≤ 120 printable chars; `until` `YYYY-MM-DD` or blank | Ask check-ins (migration #019). One person's "stop asking": dismiss one check-in (until NULL), snooze it to a date, or turn a whole kind off (`kind:<kind>`). Upserts one `check_in_mutes` row per (member, key); audit carries key + before/after until. Which check-ins exist is derived on read (`check_ins`), never stored. Never touches money |
| `unmute_check_in` | UI (session only) | member exists & active; the (member, key) row exists | Turns a muted check-in or kind back on — deletes the preference row (the audit row keeps the before-image). Never touches money |
| `note_bank_account` | Sync only | well-formed account id; name text ≤120 | Records a bank account the sync saw and its name; no-op and no audit when unchanged. Never sets the owner or touches transactions |
| `set_account_owner` | UI (session only) | account seen; member active or null; joint only with no member | Says whose bank account it is (migration #020), or that it's joint (#021: the sync imports its charges shared with the payer's share at 100%, so they move nobody's balance); the sync credits that person for future imports. Never rewrites past rows (fix_payers.py does that, through edit_transaction) |
| `set_account_shared_default` | UI (session only) | account seen; shared is true/false | Says whether new charges the sync imports from this account start shared 50/50 or as the owner's own spending (migration #022, default own). derivations.import_share applies stronger signals first: joint, the charge linked to a bill last time, a merchant a person already decided, money movement. Never rewrites past rows |
| `reset_money` | CLI only (Pi maintenance) | confirm phrase must equal `reset all money rows` exactly | The fresh-start wipe (Aug 2026): clears `transactions`, `splits`, `links`, `bill_payments`, `goal_contributions`, `pending_actions` and zeroes `income_rules.hit_count`, in one transaction, keeping every configured structure (members, bills, goals, budgets, rules, items, tokens) untouched. Deliberately has NO route — unreachable from the UI, MCP, or Ask; run by hand on the Pi against a fresh backup. `audit_log` is kept, and the reset writes its own audit row carrying per-table before-counts |

The table grows as features land (scenario verbs arrive with the
scenarios build), but growth means *adding rows here first* — a write
path that isn't in this registry doesn't exist.

Submission criteria are how member count gates features without forking
code: `settle_up` in a household of one isn't an error state, it's a
verb whose criteria are never met, so the UI hides it and the agent's
docstring explains it. Same pattern Palantir uses to make an action
invalid in a context; same pattern the two-phase agent writes already
use. One mechanism, every gate.

**Settlement-history edit policy.** A generic transaction edit may not
rewrite a row whose `source='settlement'`; correction is delete and recreate.
Editing a covered ordinary transaction removes its incoming `settles` links
inside the edit verb and records those removals in the audit detail, reopening
the row for the next settlement. Deleting any transaction removes every link
that references it; deleting a settlement therefore reopens what it covered.

## Policies

**Identity.** Every actor resolves to a member or to `sync`. Sessions
map to members; `api_tokens.user_id` maps agent tokens to the member
whose agent it is (AGENT-DESIGN decision #2, per-person tokens, stands).
An audit row's `actor` is therefore always a person or the feed — which
is what makes the log meaningful.

**Visibility.** `visible_to(row, member)` returns `True`, called from
the consolidated read path. It is the single place a future answer would
live; it is not an invitation to build one now.

**Scopes.** Token scopes (`read` | `read,write`) as designed. The read
tier of the agent can exist against any schema state; write tools appear
only as their verbs land.

## Derivations

All read-time, all named functions, all consumed by every surface:

- `compute_balance()` — who-owes-whom from split rows. For N=2 this is
  the current closed-form number. The function signature already returns
  pairwise nets so an eventual N>2 implementation changes the inside,
  not the callers. N=1 returns empty.
- `spending_summary(month, months_back)` — outflows only, net of
  refunds, per INCOME-DESIGN.
- `income_summary(month, months_back)` — `gross_inflows`, `true_income`,
  `net_cash_flow`, `savings_rate`, `unclassified_count`, per
  INCOME-DESIGN.

The MCP read tools and dashboard cards are presentations of these three
plus simple listings. If a number appears anywhere in the product, one
of these functions computed it.

## The pipeline

### Repo mechanics

```
main  ──o──────o────o────o────o──►   ← live on the Pi, always gated
        │tag  ▲    ▲    ▲    ▲
        │v1.0 │merge (small, gated)
        └──o──o─o──o─o──o─o──o──►    ← rework branch
```

Tag `v1.0` at the deployed state before the first rework commit. Branch.
Merge one increment at a time — one migration or one verb extraction —
never a batch.

### The per-increment loop

1. **Build** the increment on the rework branch.
2. **Stage**: `cp finance.db dev.db` (the entire staging environment is
   one file copy; real data is the only test fixture that matters).
3. **Gate** (below) against `dev.db`.
4. **Apply**: `cp finance.db finance.db.bak-<date>` on the Pi (the
   backup *is* the rollback), run the migration/deploy, re-verify the
   gate numbers on the live database.
5. **Merge** to `main`. Repeat.

### The balance gate

Before any merge, old code and new code run side by side against
`dev.db` and must agree on: the who-owes-whom balance **to the cent**,
monthly spend totals for every month in the data, and per-table row
counts. An increment that intends to change a number (e.g. a backfill)
must enumerate the expected diff in its notes, and only the enumerated
diff is accepted. The balance is the app's crown jewel — the number two
people trust each other with — and it is the one place a silent
regression costs more than correctness.

## Migration sequence

Ordered; the app works after every step; no step depends on a later one.

0. Deploy current code to the Pi; live sync; **tag `v1.0`**. Nothing
   below happens before this exists. (Every day the Pi runs before the
   rework starts, `finance.db` becomes a better test fixture.)
1. **#001 — the runner.** Numbered idempotent migration files, applied
   in order in a transaction, recorded in `schema_version`. Migration
   infrastructure is itself migration one because everything else rides
   on it — and because fleet-upgradability is the entire cost of the
   someday-distribution future, bought here for pennies.
2. **#002 — members + splits.** `users` → `members`; backfill both
   people; explode the split column into per-member rows (two rows
   summing to 10000 bp per shared transaction — isomorphic to today, so
   the gate must show zero balance change); drop the old column and its
   ambiguity permanently.
3. **#003 — links.** Create the table. Wire `settles` link creation
   into its verb going forward; historic backfill is forward-only (see
   refusals).
4. **Audit everywhere.** Extend `audit_log` writes to UI and sync paths
   (mechanically: this lands as each verb is extracted, since the verb
   contract includes the audit row).
5. **Verb extraction**, one route at a time, strangler-style:
   `settle_up` first (it's what the gate protects), then bills, goals,
   transaction edits, and the sync insert path (`record_transaction`)
   last — positioned deliberately just before the income build touches
   sync anyway.
6. **The income build** — INCOME-DESIGN steps 1–3, unamended, now built
   *inside* the grammar: its classification verbs enter the registry,
   its aggregates are derivations, its rules run as side effects of
   `record_transaction`. Income is the first feature born in the new
   grammar, and deliberately so: it exercises every part of this
   document, and if the grammar fights it, better to learn on feature
   one.
7. **Agent write tier** (AGENT-DESIGN step 4) — the write tools wrap
   verbs that now exist.

Steps 1–3 are days, not weeks. Step 5 is background-pace work — one
verb per session — and the loop gets faster each time.

## The scaling horizon (context, not commitments)

Recorded so the rewrite remembers why certain choices were made; none of
this is being built now. If Ledger ever grows beyond this household, the
unit of scale is the household and the problem is a *fleet* problem, not
a data problem — per-household data stays tiny forever. Path A
(distribute the self-hosted app: Docker, versioned migrations,
Apollo-style delivery to machines we'll never touch) ships first and is
~5% of the work of hosting; Path C (hosted control plane orchestrating
one isolated per-household database) preserves every invariant here if
demand ever justifies a company. Path B (conventional multi-tenant SaaS)
is understood and declined. The hedges those futures require are already
in this document as invariants 1, 2, 6, and 7 — that's why they're
invariants.

## Deliberately refused

- **Event sourcing.** The verbs-and-audit design begs for it; no. Tables
  hold state, the audit log tells the story, and the bank feed is
  already the external source of truth for most rows. Replay machinery
  is enormous ceremony for N households of tiny data.
- **ORM, framework migration, plugin architecture.** Flask + sqlite3 +
  SQL strings survived contact with reality; the rework changes the
  grammar, not the stack.
- **Palantir's engine.** No microservices, indexing layers,
  materializations, CDC, or branching infrastructure. The grammar is the
  import; the engine solves scale this app is architected never to need.
- **N>2 settlement UX.** The schema is ready; the debt-graph feature
  waits for a real household to want it, and gets its own design doc.
- **Historic link backfill.** `settles` links are created going
  forward. Reconstructing which past transactions a past settlement
  covered is archaeology with little payoff; forward-only keeps #003
  trivial.
- **A second repo, a mega-branch, a big-bang cutover.** Covered above;
  listed here so it stays refused.

## Amendments to the other design docs

- **INCOME-DESIGN.md**: open question #1 (visibility) closed — full
  transparency via the `visible_to` stub; the build is unblocked.
  People-references (`set_paid_by`, inflow ownership) are member ids.
  Otherwise stands as written; builds at sequence step 6.
- **AGENT-DESIGN.md**: `api_tokens.user_id` references `members`;
  `audit_log` scope widened to all writes; the action registry here is
  the single write path its invariant 2 requires. Otherwise stands;
  write tier builds at sequence step 7.
- **PLACES-DESIGN.md** (scenarios): untouched. Scenario verbs join the
  registry when that feature builds.

## Open questions

Only two, neither blocking anything in the sequence:

1. **Member auth mechanics beyond two.** Sessions for two people who
   share a home work fine; invites/passwords for a hypothetical third
   member get decided if a third member ever exists.
2. **When the income build lands relative to verb extraction.** The
   sequence says after; if the income feature gets urgent, steps 5 and 6
   can interleave — the only hard rule is that income's write paths are
   born as verbs, not extracted later.
