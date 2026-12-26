/* Ledger — pure presentation helpers, no DOM, no globals, no build step.
   Split out of app.js so they can be unit-tested in plain node (see
   tests/test_render.js). Loaded before app.js in index.html; app.js pulls
   these off window.Render. Everything here is a pure function of its
   arguments — same input, same string out — which is the whole point. */
"use strict";
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;  // node (tests)
  else root.Render = api;                                                  // browser (app.js)
})(typeof self !== "undefined" ? self : globalThis, function () {

  // US currency, two decimals. A negative renders with the minus BEFORE the
  // symbol (−$353.51), not after ($-353.51) — matching money_display on the
  // server and the − already used in the income card. Reachable since a
  // month's Spent can go negative when a refund exceeds that month's spend.
  const fmt = (n) => {
    const v = Number(n);
    const body = "$" + Math.abs(v).toLocaleString(
      "en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return v < 0 ? "−" + body : body;
  };

  // Escape &, <, >, and BOTH quote forms for safe interpolation into HTML —
  // text nodes AND double-quoted attributes. esc()-ed values land in aria-label
  // attributes (pantry/budget buttons), so a bare " would break out and inject
  // an event handler; escaping quotes closes that (CODE-REVIEW-2026-08-07 P0).
  // &quot;/&#39; render as "/' in text and decode correctly through dataset, so
  // there's no display regression. Ampersand first, so the entities we add
  // aren't themselves re-escaped.
  function esc(s) {
    return (s == null ? "" : String(s))
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function ord(n) {
    const s = ["th", "st", "nd", "rd"], v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  }

  function monthName(ym) {
    const [y, m] = ym.split("-").map(Number);
    return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  }

  // The tag-me nudge, subject-verb correct for count. Shared by the
  // dashboard income card and the Activity feed banner so the grammar
  // lives (and is tested) in exactly one place.
  function nudgeText(n) {
    return `${n} inflow${n === 1 ? " still needs" : "s still need"} tagging`;
  }

  // The "make this a rule?" prompt line, shown after the 2nd same-type
  // tag. setType is a real income type ('paycheck', 'gift', …), capitalized
  // for display — all six types are single words that capitalize cleanly.
  // Pure + tested so the one wording lives in exactly one place.
  // The transfer-rule nudge copy — a transfer isn't income, so it reads
  // differently from ruleSuggestionText's income wording.
  function transferRuleText() {
    return "You've marked two of these as transfers. " +
           "Auto-mark future transactions that match?";
  }

  function ruleSuggestionText(setType) {
    const label = setType.charAt(0).toUpperCase() + setType.slice(1);
    return `You've tagged two as ${label}. Auto-tag future income that matches?`;
  }

  // Advisory (F3): a caution when the phrase the human is about to save is
  // BROAD — short, with nothing else narrowing it — so it will also catch
  // FUTURE deposits, not just the one in front of them. Returns a string to
  // show under the input, or "" when the phrase is specific enough. Mirrors
  // actions.rule_breadth_warning (the server's authoritative check on the
  // propose path); the in-app dialog only ever carries match_desc + transfer,
  // so those are the only inputs here. Non-blocking — the save still works.
  const BROAD_MATCH_MIN_LEN = 5;           // income: a lone phrase shorter than this
  const BROAD_TRANSFER_MATCH_MIN_LEN = 8;  // transfer: hides money both ways
  function ruleBreadthWarning(matchDesc, isTransfer) {
    const desc = (matchDesc || "").trim();
    if (!desc) return "";
    const floor = isTransfer ? BROAD_TRANSFER_MATCH_MIN_LEN : BROAD_MATCH_MIN_LEN;
    if (desc.length >= floor) return "";
    return isTransfer
      ? `Heads up: “${desc}” is short, so this will also mark FUTURE ` +
        "deposits that contain it — including a paycheck — as transfers, " +
        "hiding them from income and spending. A longer phrase is safer."
      : `Heads up: “${desc}” is short, so this will also tag FUTURE ` +
        "deposits whose description contains it. A longer phrase is safer.";
  }

  // A small emoji for a spending category or bill/merchant name — the icon in
  // each list row's tile. Keyword-matched on the lowercased text; 💳 as the
  // catch-all. (Income rows use 💵, set at the call site.)
  const CAT_EMOJI = [
    [/grocer|market|whole foods|trader/, "🛒"],
    [/restaur|dining|dinner|lunch|takeout|food|pizza|burger/, "🍽️"],
    [/coffee|cafe|starbucks|espresso|tea/, "☕"],
    [/gas|fuel|uber|lyft|transit|transport|parking|\bcar\b|auto/, "🚗"],
    [/rent|mortgage|\bhome\b|housing|hoa/, "🏠"],
    [/electric|power|utilit|energy/, "⚡"],
    [/internet|wifi|\bphone\b|mobile|cable/, "🌐"],
    [/water/, "💧"],
    [/health|pharmac|doctor|medical|dental|gym|fitness/, "💊"],
    [/entertain|movie|stream|netflix|spotify|music|game/, "🎬"],
    [/travel|flight|hotel|airbnb|\btrip\b/, "✈️"],
    [/shop|amazon|cloth|store|retail/, "🛍️"],
    [/insur/, "🛡️"],
    [/subscrib|membership/, "🔁"],
    // household staples — so pantry rows get a real icon, not the card fallback
    [/paper|towel|napkin|tissue|toilet/, "🧻"],
    [/soap|detergent|cleaner|cleaning|dish/, "🧴"],
    [/trash|garbage|\bbag\b/, "🗑️"],
    [/toothpaste|shampoo|toiletr|razor|deodorant/, "🧼"],
  ];
  function catEmoji(s) {
    const t = (s || "").toLowerCase();
    for (const [re, e] of CAT_EMOJI) if (re.test(t)) return e;
    return "💳";
  }
  // Inventory rows want a homey fallback (a basket), not the money card glyph.
  function itemIcon(it) {
    const e = catEmoji(it.category || it.name);
    return e === "💳" ? "🧺" : e;
  }

  // The "vs last month" pill for the Spent card, from an income-trend series
  // (…, prev, current). Returns {dir, text} or null when there's no usable
  // baseline (fewer than 2 months, or last month had no spend). Spending MORE
  // is "up" (bad → clay); spending LESS is "down" (good → green).
  function vsLastMonth(series) {
    if (!series || series.length < 2) return null;
    const cur = series[series.length - 1];
    const prev = series[series.length - 2];
    if (!prev || prev.month_spend <= 0) return null;
    const pct = Math.round(((cur.month_spend - prev.month_spend) / prev.month_spend) * 100);
    if (pct === 0) return { dir: "flat", text: `— vs ${shortMonth(prev.month)}` };
    const dir = pct > 0 ? "up" : "down";
    return { dir, text: `${pct > 0 ? "▲" : "▼"} ${Math.abs(pct)}% vs ${shortMonth(prev.month)}` };
  }

  function incomeCardHTML(inc, month) {
    // No inflows yet (the state until sync imports income, or an empty
    // month): a muted empty state, not a wall of zeros — same grammar as the
    // bills/goals/recent cards.
    if (inc.gross_inflows === 0) {
      return `
      <div class="card">
        <p class="eyebrow">Income in ${monthName(month)}</p>
        <p class="empty">No income recorded this month.</p>
      </div>`;
    }
    const net = inc.net_cash_flow;
    const netCls = net >= 0 ? "pos" : "neg";
    const netStr = (net >= 0 ? "+" : "−") + fmt(Math.abs(net));
    // savings_rate is a ratio or null (no paycheck income to divide by). The
    // ring fills 0..100% of the rate; a negative rate shows red, empty ring.
    const hasRate = inc.savings_rate != null;
    const ratePct = hasRate ? Math.round(inc.savings_rate * 100) : 0;
    const rate = hasRate ? ratePct + "%" : "—";
    const ringFill = Math.max(0, Math.min(100, ratePct));
    const ringCls = hasRate && ratePct < 0 ? "neg" : "";
    // Total-in row only when gross differs from true income (i.e. there's
    // non-paycheck money in — refunds, gifts — worth distinguishing).
    const grossRow = inc.gross_inflows !== inc.true_income
      ? `<div class="income-sub">
         <span>Total money in</span>
         <span class="amount">${fmt(inc.gross_inflows)}</span>
       </div>`
      : "";
    const n = inc.unclassified_count;
    const nudge = n > 0 ? `<p class="income-nudge">${nudgeText(n)}</p>` : "";
    return `
    <div class="card">
      <p class="eyebrow">Income in ${monthName(month)}</p>
      <div class="income">
        <div class="figs">
          <p class="income-amt">${fmt(inc.true_income)}</p>
          <p class="income-label">earned · net <b class="${netCls}">${netStr}</b></p>
        </div>
        <div class="ring ${ringCls}" style="--p:${ringFill}"><span><b>${rate}</b>saved</span></div>
      </div>
      ${grossRow}
      ${nudge}
    </div>`;
  }

  // Short month label for a chart axis: "2026-07" -> "Jul".
  function shortMonth(ym) {
    const [y, m] = ym.split("-").map(Number);
    return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "short" });
  }

  // Window aggregate for the income-vs-spend chart headline. income sums the
  // paycheck income, spend sums NET spend (refund-netted, so it can dip),
  // saved = income - spend; rate is null when there's no income to divide by.
  function trendSummary(series) {
    const income = series.reduce((s, e) => s + Math.max(0, e.true_income), 0);
    const spend = series.reduce((s, e) => s + e.month_spend, 0);
    const saved = income - spend;
    return { income, spend, saved, rate: income > 0 ? saved / income : null };
  }

  // Pure geometry for the income-vs-spend chart. Given the trend series
  // (dollars, from /api/income/trend) and pixel dims, returns the y-domain
  // max and one stacked bar per month in SVG coordinates (y grows downward):
  //   spent = min(income, spend)      — neutral base, the money that went out
  //   saved = max(0, income - spend)  — green cap, the shaded gap you kept
  //   over  = max(0, spend - income)  — red cap above the income line (deficit)
  // The three always tile to max(income, spend), so every sign case (surplus,
  // deficit, and a refund month whose net spend is negative -> all-saved)
  // renders correctly. Kept separate from the SVG string so the scaling math
  // is unit-tested directly.
  function trendBars(series, dims) {
    const { w, h, padL, padR, padT, padB } = dims;
    const plotB = h - padB, plotH = plotB - padT, plotL = padL;
    const plotW = w - padL - padR;
    const n = series.length;
    const max = Math.max(1, ...series.map((e) =>
      Math.max(0, e.true_income, e.month_spend)));
    const band = n ? plotW / n : plotW;
    const barW = band * 0.54;
    const scale = (v) => (Math.max(0, v) / max) * plotH;
    const bars = series.map((e, i) => {
      const income = Math.max(0, e.true_income);
      const spend = Math.max(0, e.month_spend);
      const baseH = scale(Math.min(income, spend));
      const savedH = scale(Math.max(0, income - spend));
      const overH = scale(Math.max(0, spend - income));
      const x = plotL + band * i + (band - barW) / 2;
      return {
        month: e.month, x, w: barW,
        spent: { y: plotB - baseH, h: baseH },
        saved: { y: plotB - baseH - savedH, h: savedH },
        over: { y: plotB - baseH - overH, h: overH },
      };
    });
    return { max, baselineY: plotB, bars };
  }

  function incomeTrendChartHTML(series, dims) {
    const hasData = series.some((e) => e.true_income > 0 || e.month_spend !== 0);
    if (!series.length || !hasData) {
      return `
      <div class="card">
        <p class="eyebrow">Income vs. spending</p>
        <p class="empty">No income or spending in this range yet.</p>
      </div>`;
    }
    const W = 320, H = 176;
    const d = dims || { w: W, h: H, padL: 6, padR: 6, padT: 16, padB: 20 };
    const { max, baselineY, bars } = trendBars(series, d);
    const r = (v) => Math.round(v * 10) / 10;
    const rect = (seg, x, bw, cls) => seg.h > 0.5
      ? `<rect class="${cls}" x="${r(x)}" y="${r(seg.y)}" width="${r(bw)}" height="${r(seg.h)}" rx="1.5"/>`
      : "";
    const barsSvg = bars.map((b) =>
      rect(b.spent, b.x, b.w, "bar-spent") +
      rect(b.saved, b.x, b.w, "bar-saved") +
      rect(b.over, b.x, b.w, "bar-over")).join("");
    const labels = bars.map((b) =>
      `<text class="chart-x" x="${r(b.x + b.w / 2)}" y="${d.h - 6}" text-anchor="middle">${shortMonth(b.month)}</text>`
    ).join("");
    const svg = `
      <svg class="chart-svg" viewBox="0 0 ${d.w} ${d.h}" role="img"
           aria-label="Income versus spending by month">
        <line class="chart-grid" x1="${d.padL}" y1="${r(baselineY)}" x2="${d.w - d.padR}" y2="${r(baselineY)}"/>
        <text class="chart-axis" x="${d.padL}" y="11">${fmt(max)}</text>
        ${barsSvg}
        ${labels}
      </svg>`;
    const sum = trendSummary(series);
    const rate = sum.rate == null ? "—" : Math.round(sum.rate * 100) + "%";
    const rateCls = sum.saved >= 0 ? "pos" : "neg";
    return `
    <div class="card chart-card">
      <p class="eyebrow">Income vs. spending — last ${series.length} months</p>
      <p class="chart-headline"><span class="${rateCls}">${rate}</span> saved</p>
      <p class="chart-sub">kept ${fmt(sum.saved)} of ${fmt(sum.income)} earned</p>
      ${svg}
      <div class="chart-legend">
        <span><i class="sw sw-saved"></i>Saved</span>
        <span><i class="sw sw-spent"></i>Spent</span>
      </div>
    </div>`;
  }

  /* ===== analytics tab (Tier A reads) =====
     Each is a pure function of one endpoint's JSON. The composition, member
     and bill endpoints speak the {cents, display} money shape (`amt` below);
     income/category trends predate it and speak plain dollars (`fmt`). */

  const amt = (m) => fmt((m && m.cents != null ? m.cents : 0) / 100);
  // Signed dollars from cents, with an explicit +/− and the minus before $.
  const signedCents = (c) => (c > 0 ? "+" : c < 0 ? "−" : "") + fmt(Math.abs(c) / 100);

  // Spending composition (#10): category mix (reusing the dashboard's cat-bar)
  // plus the top-merchants list. Net of refunds, outflows only.
  function spendingCompositionHTML(comp) {
    const cats = comp.by_category || [];
    const merchants = comp.top_merchants || [];
    const monthLbl = monthName(comp.month);
    if (!cats.length) {
      return `<div class="card"><p class="eyebrow">Where the money went — ${monthLbl}</p>
        <p class="empty">Nothing spent this month.</p></div>`;
    }
    const maxCat = Math.max(1, ...cats.map((c) => Math.abs(c.amount.cents)));
    const catRows = cats.map((c) => `
      <div class="cat-row">
        <span class="cat-name">${esc(c.category)}</span>
        <span class="cat-bar"><i style="width:${(Math.abs(c.amount.cents) / maxCat) * 100}%"></i></span>
        <span class="amt amount">${amt(c.amount)}</span>
      </div>`).join("");
    const merchCard = merchants.length ? `
      <div class="card">
        <p class="eyebrow">Paid the most — ${monthLbl}</p>
        <ul class="list">${merchants.map((m) => `
          <li>
            <div class="grow"><div class="title">${esc(m.description)}</div>
              <div class="sub">${m.count} charge${m.count === 1 ? "" : "s"}</div></div>
            <span class="amt amount">${amt(m.amount)}</span>
          </li>`).join("")}</ul>
      </div>` : "";
    return `
      <div class="card">
        <p class="eyebrow">Where the money went — ${monthLbl}</p>
        <p class="stat-big">${amt(comp.total)}</p>
        <div style="margin-top:12px">${catRows}</div>
      </div>
      ${merchCard}`;
  }

  // Per-member breakdown (#11): paid (fronted) vs owed (fair share) vs net.
  // Nets sum to zero; net colored (up = green, down = red). Shared outflows.
  function memberBreakdownHTML(mb) {
    const members = mb.members || [];
    const any = members.some((m) => m.paid.cents || m.owed.cents);
    if (!members.length || !any) {
      return `<div class="card"><p class="eyebrow">Who paid what — ${monthName(mb.month)}</p>
        <p class="empty">No shared spending this month.</p></div>`;
    }
    const rows = members.map((m) => {
      const net = m.net.cents;
      const cls = net > 0 ? "pos" : net < 0 ? "neg" : "";
      return `<div class="mb-row">
        <span class="mb-name">${esc(m.name)}</span>
        <span class="mb-fig"><b class="amount">${amt(m.paid)}</b><small>paid</small></span>
        <span class="mb-fig"><b class="amount">${amt(m.owed)}</b><small>owed</small></span>
        <span class="mb-fig ${cls}"><b class="amount">${net === 0 ? fmt(0) : signedCents(net)}</b><small>net</small></span>
      </div>`;
    }).join("");
    return `<div class="card">
      <p class="eyebrow">Who paid what — ${monthName(mb.month)}</p>
      ${rows}
      <p class="chart-sub">Net is how much each person is up (+) or down (−) on shared costs this month.</p>
    </div>`;
  }

  // Bill variance (#12): defined vs actual per bill; over = red badge, under =
  // green, unpaid = neutral. Reuses the existing badge palette.
  function billVarianceHTML(bv) {
    const bills = bv.bills || [];
    if (!bills.length) {
      return `<div class="card"><p class="eyebrow">Bills — planned vs actual</p>
        <p class="empty">No bills set up.</p></div>`;
    }
    const rows = bills.map((b) => {
      if (!b.paid || b.actual == null) {
        return `<li>
          <div class="grow"><div class="title">${esc(b.name)}</div>
            <div class="sub">${amt(b.defined)} planned</div></div>
          <span class="badge due">unpaid</span>
        </li>`;
      }
      const v = b.variance.cents;
      const label = v === 0 ? "on budget"
        : (v > 0 ? "+" : "−") + fmt(Math.abs(v) / 100) + (v > 0 ? " over" : " under");
      return `<li>
        <div class="grow"><div class="title">${esc(b.name)}</div>
          <div class="sub">${amt(b.defined)} planned</div></div>
        <span class="badge ${v > 0 ? "overdue" : "paid"}">${label}</span>
        <span class="amt amount">${amt(b.actual)}</span>
      </li>`;
    }).join("");
    return `<div class="card"><p class="eyebrow">Bills — planned vs actual</p>
      <ul class="list">${rows}</ul></div>`;
  }

  /* ===== "Budgets" — category limits vs actual net spend (Analytics Tier C) =====
     Pure function of /api/analytics/budget-status ({ period, budgets:[{category,
     budgeted, actual, remaining, over, pct}], unbudgeted_spend }) + the category
     list (the add form's datalist). Each budget is a progress bar (green under,
     red over — capped at 100% width) with "actual of limit · pct%" and a
     remaining/over badge; ✎ edits the amount, ✕ removes. An "Unbudgeted spend"
     line so nothing hides, and a small set-a-budget form. budget_status is
     category-keyed (no id); the action buttons carry the ARRAY INDEX and the
     handlers read the row out of window._budgetStatus (and resolve category→id
     for remove via window._budgets), so no user content lands in an attribute. */
  function budgetStatusHTML(data, categories) {
    const budgets = (data && data.budgets) || [];
    const opts = (categories || []).map((c) => `<option value="${esc(c)}">`).join("");
    const rows = budgets.map((b, i) => {
      const pct = b.pct == null ? 0 : b.pct;
      const badge = b.over
        ? `<span class="badge overdue">${fmt(Math.abs(b.remaining.cents) / 100)} over</span>`
        : `<span class="badge paid">${amt(b.remaining)} left</span>`;
      return `<li class="cat-row">
        <div class="grow">
          <div class="title">${esc(b.category)}</div>
          <div class="sub">${amt(b.actual)} of ${amt(b.budgeted)}${b.pct == null ? "" : ` · ${b.pct}%`}</div>
          <span class="cat-bar budget-bar"><i class="${b.over ? "over" : ""}" style="width:${Math.min(pct, 100)}%"></i></span>
        </div>
        ${badge}
        <button class="item-x" data-budget-edit="${i}" aria-label="Edit ${esc(b.category)} budget">✎</button>
        <button class="item-x" data-budget-remove="${i}" aria-label="Remove ${esc(b.category)} budget">✕</button>
      </li>`;
    }).join("");
    const unbudgeted = data && data.unbudgeted_spend && data.unbudgeted_spend.cents
      ? `<p class="sub" style="margin:8px 2px 0">Unbudgeted spend: ${amt(data.unbudgeted_spend)}</p>` : "";
    const body = budgets.length
      ? `<ul class="list">${rows}</ul>${unbudgeted}`
      : `<p class="empty">No budgets yet — set a monthly limit for a category.</p>`;
    return `<div class="card"><p class="eyebrow">Budgets</p>${body}
        <form class="inv-add" id="budget-add" autocomplete="off">
          <input name="category" list="budget-cats" maxlength="60" placeholder="Category">
          <input name="amount" type="number" min="0" step="0.01" placeholder="Monthly $">
          <button class="btn small primary" type="submit">Set</button>
        </form>
        <datalist id="budget-cats">${opts}</datalist>
      </div>`;
  }

  // Savings-rate trend (#9): the trailing 3-month rolling rate per month, as a
  // strip of month cells (ratios, not money), with the latest as the headline.
  function savingsRateTrendHTML(data) {
    const series = data.series || [];
    const rated = series.filter((e) => e.rolling_savings_rate != null);
    if (!rated.length) {
      return `<div class="card"><p class="eyebrow">Savings rate</p>
        <p class="empty">Not enough income yet to show a rate.</p></div>`;
    }
    const latest = rated[rated.length - 1].rolling_savings_rate;
    const cells = series.map((e) => {
      const r = e.rolling_savings_rate;
      const cls = r == null ? "" : r >= 0 ? "pos" : "neg";
      return `<div class="sr-cell">
        <span class="sr-pct ${cls}">${r == null ? "—" : Math.round(r * 100) + "%"}</span>
        <span class="sr-mo">${shortMonth(e.month)}</span>
      </div>`;
    }).join("");
    return `<div class="card">
      <p class="eyebrow">Savings rate — rolling 3-month</p>
      <p class="chart-headline"><span class="${latest >= 0 ? "pos" : "neg"}">${Math.round(latest * 100)}%</span></p>
      <p class="chart-sub">Share of paycheck income kept, smoothed over 3 months.</p>
      <div class="sr-strip">${cells}</div>
    </div>`;
  }

  // Category trend (#8): monthly NET spend for one category (dollars, not the
  // {cents} shape), as horizontal bars, with the latest MoM delta. Returns ""
  // when the category had no activity in the window (caller omits the card).
  function categoryTrendHTML(data) {
    const series = data.series || [];
    if (!series.length || !series.some((e) => e.spend !== 0)) return "";
    const max = Math.max(1, ...series.map((e) => Math.abs(e.spend)));
    const rows = series.map((e) => `
      <div class="cat-row">
        <span class="cat-name">${shortMonth(e.month)}</span>
        <span class="cat-bar"><i style="width:${(Math.abs(e.spend) / max) * 100}%"></i></span>
        <span class="amt amount">${fmt(e.spend)}</span>
      </div>`).join("");
    const last = series[series.length - 1];
    const sub = last.mom_delta == null ? ""
      : `<p class="chart-sub">${last.mom_delta > 0 ? "+" : "−"}${fmt(Math.abs(last.mom_delta))} vs the month before</p>`;
    return `<div class="card">
      <p class="eyebrow">${esc(data.category)} — last ${series.length} months</p>
      ${sub}
      <div style="margin-top:12px">${rows}</div>
    </div>`;
  }

  // Cash-flow forecast (#14): projected month-end NET — a conservative floor
  // (no unlanded paycheck assumed). Headline is projected_net (green/red); the
  // sub shows net-so-far and bills still due; then the remaining-bills list.
  function cashFlowForecastHTML(f) {
    const proj = f.projected_net || { cents: 0 };
    const bills = f.bills_remaining || [];
    const billRows = bills.length
      ? `<ul class="list">${bills.map((b) => `
          <li><div class="grow"><div class="title">${esc(b.name)}</div>
            <div class="sub">${b.due_date && !b.due_date.startsWith(f.period)
              ? `due ${shortDate(b.due_date)}` : `due day ${b.due_day}`}</div></div>
            <span class="amt amount">${amt(b.amount)}</span></li>`).join("")}</ul>`
      : `<p class="empty">No bills left to pay this month.</p>`;
    return `<div class="card">
      <p class="eyebrow">Cash flow — ${monthName(f.period)}</p>
      <p class="chart-headline"><span class="${proj.cents >= 0 ? "pos" : "neg"}">${amt(proj)}</span></p>
      <p class="chart-sub">projected month-end floor · ${amt(f.net_so_far)} net so far, ${amt(f.bills_remaining_total)} in bills still due</p>
      ${billRows}
    </div>`;
  }

  // Anomaly flags (#15): categories spending well over their trailing 3-month
  // average this month. Passive heads-up; empty when nothing's unusual.
  function anomaliesHTML(data) {
    const flags = data.anomalies || [];
    if (!flags.length) {
      return `<div class="card"><p class="eyebrow">Spending spikes — ${monthName(data.month)}</p>
        <p class="empty">Nothing unusual this month 🌿</p></div>`;
    }
    const rows = flags.map((a) => `
      <li><div class="grow"><div class="title">${esc(a.category)}</div>
        <div class="sub">vs ${amt(a.baseline)} avg</div></div>
        <span class="badge overdue">${a.pct_over}% over</span>
        <span class="amt amount">${amt(a.current)}</span></li>`).join("");
    return `<div class="card"><p class="eyebrow">Spending spikes — ${monthName(data.month)}</p>
      <ul class="list">${rows}</ul></div>`;
  }

  // Recurring / subscriptions (#13): detected repeat charges (same merchant +
  // amount on a regular cadence). Sparse until a few months of history.
  // With `bills` (the bill-variance rows: every ACTIVE bill with its usual
  // amount as integer `defined.cents`), each MONTHLY detection not already
  // covered by a bill gets a "Track as bill" action, index-addressed
  // (data-bill-from-recurring = the row's index in data.recurring; app.js
  // stashes the same array as window._recurring). Suppression is deliberately
  // conservative: name-contains either way (case-insensitive) or exact cents.
  function billCoversCharge(bill, r) {
    const bn = (bill.name || "").toLowerCase();
    const mn = (r.merchant || "").toLowerCase();
    const nameHit = !!(bn && mn && (bn.includes(mn) || mn.includes(bn)));
    const centsHit = !!(r.amount && r.amount.cents != null && bill.defined &&
      bill.defined.cents === r.amount.cents);
    return nameHit || centsHit;
  }

  function recurringChargesHTML(data, bills) {
    const rec = data.recurring || [];
    if (!rec.length) {
      return `<div class="card"><p class="eyebrow">Recurring & subscriptions</p>
        <p class="empty">None detected yet — needs a few months of history.</p></div>`;
    }
    const rows = rec.map((r, i) => {
      // `monthly` is derivations._cadence_label's literal (pinned in
      // test_recurring_charges): bills.due_day is monthly-shaped, so only a
      // monthly rhythm can become a bill.
      const track = bills && r.cadence === "monthly" &&
                    !bills.some((b) => billCoversCharge(b, r))
        ? `<button class="btn ghost small" data-bill-from-recurring="${i}">Track as bill</button>`
        : "";
      return `
      <li><div class="grow"><div class="title">${esc(r.merchant)}</div>
        <div class="sub">${esc(r.cadence)} · next ~${esc(shortDate(r.predicted_next))}</div></div>
        ${track}
        <span class="amt amount">${amt(r.amount)}</span></li>`;
    }).join("");
    return `<div class="card"><p class="eyebrow">Recurring & subscriptions</p>
      <ul class="list">${rows}</ul></div>`;
  }

  // Goal pace (#16): each goal's saved/target, a status chip vs its target
  // date, and the projected finish date. Reuses the badge palette.
  const GOAL_STATUS = {
    complete: ["done", "paid"], on_track: ["on track", "paid"],
    behind: ["behind", "overdue"], projected: ["projected", "due"],
    no_pace: ["no pace yet", "due"],
  };
  function goalPaceHTML(data) {
    const goals = data.goals || [];
    if (!goals.length) {
      return `<div class="card"><p class="eyebrow">Goal pace</p>
        <p class="empty">No goals yet.</p></div>`;
    }
    const rows = goals.map((g) => {
      const [label, cls] = GOAL_STATUS[g.status] || ["", "due"];
      const when = g.projected_date ? ` · ~${esc(shortDate(g.projected_date))}` : "";
      return `<li><div class="grow"><div class="title">${esc(g.name)}</div>
        <div class="sub">${amt(g.saved)} of ${amt(g.target)}${when}</div></div>
        <span class="badge ${cls}">${label}</span></li>`;
    }).join("");
    return `<div class="card"><p class="eyebrow">Goal pace</p>
      <ul class="list">${rows}</ul></div>`;
  }

  /* ===== Goals tab: pace line + per-goal what-if =====
     Pure helpers over one /api/analytics/goal-pace entry. The server projects
     at the goal's lifetime-average rate; the what-if is the user's own number,
     computed client-side and never stored. */

  // Months to cover `remaining_cents` at `monthly_cents` per month — ceiling
  // division in integer cents. 0 when nothing remains; null when the rate can
  // never get there (missing, zero, or negative).
  function goalWhatIf(remaining_cents, monthly_cents) {
    if (remaining_cents <= 0) return 0;
    if (!monthly_cents || monthly_cents <= 0) return null;
    return Math.ceil(remaining_cents / monthly_cents);
  }

  // 'YYYY-MM' + n months, the same months-since-year-zero integer walk the
  // backend's _month_window uses, so year boundaries can't drift.
  function addMonths(ym, n) {
    const [y, m] = ym.split("-").map(Number);
    const idx = y * 12 + (m - 1) + n;
    return `${String(Math.floor(idx / 12)).padStart(4, "0")}-${String((idx % 12) + 1).padStart(2, "0")}`;
  }

  // The what-if readout. anchorYM is the month to count from — the view
  // layer's "now" (derivations stay clock-free; today enters here, like the
  // pantry's forecast framing). "" until a usable amount is typed.
  function goalWhatIfText(remaining_cents, monthly_cents, anchorYM) {
    const months = goalWhatIf(remaining_cents, monthly_cents);
    if (months == null) return "";
    if (months === 0) return "already funded";
    return `≈ ${months} mo — around ${monthName(addMonths(anchorYM, months))}`;
  }

  // The per-goal pace sentence under the progress bar, prose form of the
  // analytics card's status chips.
  function goalPaceLineHTML(p) {
    if (!p) return "";
    if (p.status === "complete")
      return `<p class="goal-pace">funded 🎉</p>`;
    if (p.status === "no_pace" || !p.monthly_rate || !p.projected_date)
      return `<p class="goal-pace">no pace yet — log contributions to project a finish</p>`;
    const when = monthName(p.projected_date.slice(0, 7));
    const chip = p.status === "behind" ? " — behind target"
               : p.status === "on_track" ? " — on track" : "";
    return `<p class="goal-pace">at ~${amt(p.monthly_rate)}/mo, done around ${when}${chip}</p>`;
  }

  // The Ask tab's chat thread. Pure function of the client-held messages
  // ([{role:'user'|'assistant', content}]) plus a pending flag. Content is
  // escaped and rendered as plain text (newlines preserved by CSS white-space);
  // an empty thread shows a friendly starter with example questions.
  const ASK_EXAMPLES = ["How are we doing this month?", "Did my paycheck land?",
                        "What do we need from the store?", "Who owes who right now?"];

  // A2: adaptive follow-up prompts. After each reply we offer up to three
  // tappable next questions, chosen from what the reply just DID — the tab a
  // write landed on, and the read tools it used — so the suggestions track the
  // conversation instead of being the same four forever. Pure/client-side (no
  // model call, no cost); the chips reuse the `data-ask-eg` wiring.
  const FOLLOWUPS_BY_TAB = {
    inventory: ["What else are we low on?", "What's the shopping trip look like?"],
    activity: ["How's our income this month?", "Any other deposits to tag?"],
  };
  const FOLLOWUPS_BY_TOOL = {
    ledger_household_snapshot: ["Who owes who right now?", "How's our income this month?"],
    ledger_balance: ["Why is it that amount?", "When did we last settle up?"],
    ledger_spending_composition: ["What did we spend most on?", "How's that vs last month?"],
    ledger_category_trend: ["How's that vs last month?", "What did we spend most on?"],
    ledger_budget_status: ["Which budget am I closest to?", "Where can we cut back?"],
    ledger_income_summary: ["Any deposits still to tag?", "How's our savings rate?"],
    ledger_income_trend: ["How's our savings rate?"],
    ledger_savings_rate_trend: ["How's our income this month?"],
    ledger_member_breakdown: ["Who owes who right now?"],
    ledger_bill_variance: ["What bills are coming up?", "Any charge creeping up?"],
    ledger_recurring_charges: ["Any charge creeping up?", "What bills are coming up?"],
    ledger_cash_flow_forecast: ["Can we afford a big purchase?"],
    ledger_goal_pace: ["How are our goals doing?"],
    ledger_unclassified_inflows: ["What deposits are unlabeled?", "Tag my paycheck"],
    ledger_inventory: ["What's running low?", "What's the shopping trip look like?"],
    ledger_pantry_pulse: ["What's coming due?", "Anything gone quiet?"],
    ledger_search_transactions: ["Break that down by category"],
  };

  // Suggestions for the LAST reply: writes first (the natural next thing to do),
  // then topical by the read tools it used, then a generic fallback so there's
  // always a nudge. Never suggests back the question just asked; capped at 3.
  function askFollowups(messages) {
    if (!Array.isArray(messages) || !messages.length) return [];
    const last = messages[messages.length - 1];
    if (!last || last.role !== "assistant") return [];
    if (last.chips) return [];   // a check-in opener brings its own replies
    let lastQ = "";
    for (let i = messages.length - 2; i >= 0; i--) {
      if (messages[i].role === "user") { lastQ = (messages[i].content || "").trim(); break; }
    }
    const out = [];
    const add = (arr) => (arr || []).forEach((q) => {
      if (out.length < 3 && !out.includes(q) &&
          q.toLowerCase() !== lastQ.toLowerCase()) out.push(q);
    });
    const tabs = new Set((last.actions || []).map((a) => a.tab));
    if (tabs.has("inventory")) add(FOLLOWUPS_BY_TAB.inventory);
    if (tabs.has("activity")) add(FOLLOWUPS_BY_TAB.activity);
    (last.tools_used || []).forEach((t) => add(FOLLOWUPS_BY_TOOL[t]));
    if (!out.length) add(ASK_EXAMPLES);
    return out;
  }

  function askThreadHTML(messages, pending) {
    if (!messages.length && !pending) {
      return `
      <div class="ask-empty">
        <p class="ask-empty-title">Ask about your money</p>
        <p class="ask-empty-sub">Plain questions, plain answers. It reads the
          same numbers the app shows — and can tag a deposit or keep your
          pantry list when you tell it.</p>
        <div class="ask-examples">
          ${ASK_EXAMPLES.map((q) =>
            `<button type="button" class="ask-eg" data-ask-eg="${esc(q)}">${esc(q)}</button>`
          ).join("")}
        </div>
        <button type="button" class="ask-help-link" data-help>How does this work?</button>
      </div>`;
    }
    const shown = messages.filter((m) => !m.hidden);
    const bubbles = shown.map((m, i) => {
      // A1: when the assistant actually changed something, its reply carries
      // tap-through chips — one per destination tab (deduped server-side) — so
      // a write reads differently from a plain answer AND jumps you to where
      // the change lives to see or adjust it. Reads carry none.
      const acts = (m.role === "assistant" && Array.isArray(m.actions)) ? m.actions : [];
      const chips = acts.map((a) =>
        `<button type="button" class="ask-nav" data-ask-nav="${esc(a.tab)}">✓ ${esc(a.label)} →</button>`
      ).join("");
      // A check-in opener carries its quick replies, live only while it's the
      // latest message (an answered one shouldn't stay tappable).
      const ciChips = (m.chips && i === shown.length - 1 && !pending)
        ? checkInChipsHTML(m.chips, "data-ci-thread-chip") : "";
      return `<div class="ask-msg ${m.role === "user" ? "ask-you" : "ask-bot"}">${esc(m.content)}${chips}</div>${ciChips}`;
    }).join("");
    const thinking = pending
      ? `<div class="ask-msg ask-bot ask-thinking"><span></span><span></span><span></span></div>`
      : "";
    // A2: follow-up chips hang under the latest reply (never mid-think). They
    // reuse the example-chip wiring (data-ask-eg → askSend).
    const followups = pending ? [] : askFollowups(messages);
    const fuHTML = followups.length
      ? `<div class="ask-followups">${followups.map((q) =>
          `<button type="button" class="ask-eg ask-followup" data-ask-eg="${esc(q)}">${esc(q)}</button>`
        ).join("")}</div>`
      : "";
    return bubbles + thinking + fuHTML;
  }

  // A purchase date (ISO "YYYY-MM-DD") as a friendly "Aug 1". Used by the
  // restock-suggestion evidence line.
  function shortDate(iso) {
    const [y, m, d] = (iso || "").split("-").map(Number);
    if (!y) return iso || "";
    return new Date(y, m - 1, d).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }

  // Settle-up breakdown: why the balance is the number it is, told from the
  // viewer's side (meId). Pure function of the /api/settle/breakdown payload
  // plus who's looking. The server already reconciled the signed lines to the
  // balance to the cent; this only presents them. `owed.cents` per line is
  // signed (+ = the SECOND member owes the first), and `owed_to_first/second`
  // are the two directional subtotals — remapped here into "owed to you" vs
  // "you owe" so each user reads their own perspective.
  function settleBreakdownHTML(bd, meId) {
    const members = bd.members || [];
    const lines = bd.lines || [];
    const other = members.find((m) => m.id !== meId) || members[1] || { name: "them" };
    if (bd.state !== "owing") {
      return `<p class="settle-net">Nothing outstanding — you're square.</p>`;
    }
    // Headline is authoritative (from compute_balance via ower/owed/amount),
    // so it always matches the settle-up figure even when a carryover exists.
    const iAmOwer = bd.ower && bd.ower.id === meId;
    const netLine = iAmOwer
      ? `<b class="neg">You owe ${esc(other.name)} ${bd.amount.display}</b>`
      : `<b class="pos">${esc(other.name)} owes you ${bd.amount.display}</b>`;
    // Open-line subtotals, mapped to the viewer's side.
    const first = members[0];
    const meIsFirst = first && meId === first.id;
    const owedToMe = meIsFirst ? bd.owed_to_first.cents : bd.owed_to_second.cents;
    const iOwe = meIsFirst ? bd.owed_to_second.cents : bd.owed_to_first.cents;
    const rows = lines.map((ln) => {
      const mine = ln.paid_by && ln.paid_by.id === meId;   // I paid => they owe me
      const amt = Math.abs((ln.owed && ln.owed.cents) || 0) / 100;
      const tag = mine
        ? `<span class="amt amount pos">+${fmt(amt)}</span>`
        : `<span class="amt amount neg">−${fmt(amt)}</span>`;
      // share_pct is the NON-payer's share; say it from that person's side.
      const nonPayer = members.find((m) => !ln.paid_by || m.id !== ln.paid_by.id);
      const who = nonPayer ? (nonPayer.id === meId ? "your" : `${esc(nonPayer.name)}'s`) : "their";
      const split = ln.share_pct === 50 ? "split 50/50" : `${who} share ${ln.share_pct}%`;
      // Each line opens the charge itself (data-settle-fix), so a wrong payer
      // or a charge that was never shared is fixed right where it shows up.
      const fix = ln.transaction_id != null ? ` data-settle-fix="${esc(String(ln.transaction_id))}"` : "";
      return `<li class="tap"${fix}>
        <div class="grow"><div class="title">${esc(ln.description)}</div>
          <div class="sub">${esc(shortDate((ln.date || "").slice(0, 10)))} · ${esc(ln.paid_by ? ln.paid_by.name : "?")} paid ${esc(ln.amount.display)} · ${split}</div></div>
        ${tag}</li>`;
    }).join("");
    // The carryover line only appears when history the settle-links don't
    // cover exists — it keeps the itemization honest instead of over-counting.
    const carry = (bd.carryover && bd.carryover.cents) || 0;
    const carryRow = carry === 0 ? "" : `<li class="settle-carry">
        <div class="grow"><div class="title">Earlier balance</div>
          <div class="sub">from before your last recorded settle-up</div></div>
        <span class="amt amount">${bd.carryover.display}</span></li>`;
    const ledger = lines.length || carry
      ? `<details class="settle-ledger">
           <summary>See the ${lines.length} expense${lines.length === 1 ? "" : "s"} behind this</summary>
           <p class="settle-sub settle-fix-hint">Something off? Tap a charge to fix who paid it or whether it's shared.</p>
           <ul class="list">${rows}${carryRow}</ul>
         </details>`
      : "";
    return `
      <p class="settle-net">${netLine}</p>
      <p class="settle-sub">${esc(other.name)} covered ${fmt(owedToMe / 100)} of your share · you covered ${fmt(iOwe / 100)} of theirs</p>
      ${ledger}`;
  }

  // Whole days between two ISO dates (b − a), calendar-based (parsed at local
  // midnight so DST can't shift the count). Positive when b is later.
  function daysBetween(aISO, bISO) {
    const a = new Date(aISO + "T00:00:00"), b = new Date(bISO + "T00:00:00");
    return Math.round((b - a) / 86400000);
  }

  /* ===== "Coming up" — cadence-based restock forecast (step 5, 2nd half) =====
     Pure function of restock_forecast[] (each { item_id, name, status,
     interval_days, last_purchase, predicted_date }) and the client's today
     (ISO). The derivation is clock-free on purpose — "how soon / overdue" is a
     view concern, computed here against the real date. We surface only STOCKED
     staples due within the horizon or already overdue: low/out staples already
     appear in "Need to buy", so a forecast for them would just double up.
     Overdue (or due-today) rows carry a one-tap "Mark low" — the prediction
     says you're probably low now, so acting on it drops the staple into "Need
     to buy" (set_item_status → low). Future rows stay a heads-up (date badge,
     no action). Always a suggestion the human confirms, never an auto-flip. */
  function restockForecastHTML(forecasts, todayISO, horizonDays) {
    if (!forecasts || !forecasts.length || !todayISO) return "";
    const horizon = horizonDays == null ? 14 : horizonDays;
    const rows = forecasts
      .filter((f) => f.status === "stocked")
      .map((f) => ({ f, days: daysBetween(todayISO, f.predicted_date) }))
      .filter((x) => x.days <= horizon)   // due soon, or overdue (negative)
      .sort((a, b) => a.days - b.days);
    if (!rows.length) return "";
    const plur = (n) => (Math.abs(n) === 1 ? "" : "s");
    const li = rows.map(({ f, days }) => {
      const when = days < 0 ? `overdue by ${-days} day${plur(days)}`
        : days === 0 ? "likely due today"
        : `likely need in ${days} day${plur(days)}`;
      // days <= 0 → overdue or due today: the prediction says it's probably low
      // now, so offer the action. days > 0 → still in the future: informational
      // date badge only.
      const trailing = days <= 0
        ? `<button class="btn small primary" data-mark-low="${f.item_id}">Mark low</button>`
        : `<span class="badge due">${esc(shortDate(f.predicted_date))}</span>`;
      // Name where the interval came from, so the prediction isn't a black
      // box: a manual "every N days" the person set, the item's own
      // stocked→out history (inc 3), or a cadence inferred from the feed.
      const cadence = f.interval_source === "manual"
        ? `every ${f.interval_days} days (you set this)`
        : f.interval_source === "status"
        ? `about every ${f.interval_days} days (from your last ${f.cycles_seen} cycles)`
        : `about every ${f.interval_days} days (from your purchases)`;
      return `<li>
        <span class="ic">${itemIcon({ name: f.name })}</span>
        <div class="grow">
          <div class="title">${esc(f.name)}</div>
          <div class="sub">${when} · ${cadence}</div>
        </div>
        ${trailing}
      </li>`;
    }).join("");
    return `<div class="card forecast-card">
        <p class="eyebrow">Coming up</p>
        <ul class="list">${li}</ul>
      </div>`;
  }

  /* ===== "Bought a lot — track it?" — new-staple suggestions (step 5 sibling)
     Pure function of new_staple_suggestions[] (each { merchant,
     example_description, purchases_seen, first_purchase, last_purchase,
     total_spent: {cents, display}, suggested_match }). Frequently-bought
     merchants not yet tracked — a one-tap offer to START tracking one as a
     staple (the discovery counterpart to the restock cards, which act on
     staples you already track). The button carries the array INDEX; app.js reads
     the row out of window._inv to POST add_item with the merchant name +
     suggested_match (no user content in an attribute — esc doesn't escape
     quotes). Suggest, never auto-add. */
  function newStapleSuggestionsHTML(suggestions, open) {
    if (!suggestions || !suggestions.length) return "";
    const li = suggestions.map((s, i) => {
      const spent = s.total_spent ? " · " + esc(s.total_spent.display) : "";
      return `<li>
        <span class="ic">${itemIcon({ name: s.merchant })}</span>
        <div class="grow">
          <div class="title">${esc(s.merchant)}</div>
          <div class="sub">Bought ${s.purchases_seen}×${spent} · last ${esc(shortDate(s.last_purchase))}</div>
        </div>
        <button class="btn small primary" data-track-staple="${i}">Track</button>
      </li>`;
    }).join("");
    // A drop-down (Pantry, Nov 7): closed it is one line, the heading and how
    // many places are on offer; `open` is app.js's remembered choice.
    return `<details class="card suggest-card cal-fold inv-fold" data-fold="pantry-track"${open ? " open" : ""}>
        <summary class="cal-fold-h">
          <span class="cal-fold-t">Bought a lot — track it?</span>
          <span class="group-count">${suggestions.length}</span>
        </summary>
        <ul class="list">${li}</ul>
      </details>`;
  }

  /* ===== "Check the match?" — broken-match detector (step 5 sibling) =====
     Pure function of unmatched_staples[] (each { item_id, name, restock_match,
     matched_by, tracked_since }) and the client's today. A staple whose match
     phrase has matched NO purchase is silently invisible to every restock
     inference (restock_suggestions / forecast / predicted-low all need a match),
     so we surface it to fix the phrase — but only once it's been tracked at
     least `minDays` (grace), so a just-added staple isn't nagged before there's
     been time to expect a purchase. The derivation is clock-free; "tracked long
     enough" is decided here against the real date (same split the forecast uses;
     no today → no card). Tapping a row opens the same match editor
     (data-item-match) the staples list uses. A review prompt, never an assertion
     the phrase is wrong: some staples are bought inside grocery runs and can't
     match by product (the step-5 merchant-not-product limit). */
  function unmatchedStaplesHTML(unmatched, todayISO, minDays) {
    if (!unmatched || !unmatched.length || !todayISO) return "";
    const grace = minDays == null ? 21 : minDays;
    const rows = unmatched.filter(
      (u) => u.tracked_since && daysBetween(u.tracked_since, todayISO) >= grace);
    if (!rows.length) return "";
    const li = rows.map((u) => {
      const on = u.matched_by === "phrase"
        ? `nothing matched “${esc(u.restock_match || "")}”`
        : "nothing matched its name";
      return `<li>
        <span class="ic">${itemIcon({ name: u.name })}</span>
        <div class="grow">
          <div class="title">${esc(u.name)}</div>
          <div class="sub">${on} · tracked since ${esc(shortDate(u.tracked_since))}</div>
        </div>
        <button class="btn small" data-item-match="${u.item_id}">Fix match</button>
      </li>`;
    }).join("");
    return `<div class="card suggest-card">
        <p class="eyebrow">Check the match?</p>
        <ul class="list">${li}</ul>
      </div>`;
  }

  /* ===== "Still need these?" — list-rot detector (step 5 sibling) =====
     Pure function of stale_shopping_items[] (each { item_id, name, status,
     low_since }) and the client's today. A staple that's been low/out a long
     time with no matching purchase since is either still needed or was bought
     off-feed — a gentle prompt to prune the list. Only surfaces items low/out
     for at least `minDays` (grace), so a just-flagged item isn't nagged; the
     derivation is clock-free, "a while" decided here (no today → no card). The
     "Not anymore" action reuses data-item-remove (archive, stop tracking) — no
     new app.js wiring. Still-need-it? Leave it; it stays on the shopping list. */
  function staleShoppingHTML(items, todayISO, minDays) {
    if (!items || !items.length || !todayISO) return "";
    const grace = minDays == null ? 14 : minDays;
    const plur = (n) => (n === 1 ? "" : "s");
    const rows = items
      .map((s) => ({ s, days: daysBetween(s.low_since, todayISO) }))
      .filter((x) => x.s.low_since && x.days >= grace);
    if (!rows.length) return "";
    const li = rows.map(({ s, days }) => `<li>
        <span class="ic">${itemIcon({ name: s.name })}</span>
        <div class="grow">
          <div class="title">${esc(s.name)}</div>
          <div class="sub">${esc(s.status)} for ${days} day${plur(days)} · no purchase yet</div>
        </div>
        <button class="btn small" data-item-remove="${s.item_id}">Not anymore</button>
      </li>`).join("");
    return `<div class="card suggest-card">
        <p class="eyebrow">Still need these?</p>
        <ul class="list">${li}</ul>
      </div>`;
  }

  /* ===== "What your staples cost" — money tie-in (step 5's named future) =====
     Pure function of staple_spend[] (each { item_id, name, purchases_seen,
     months_spanned, total:{cents,display}, monthly:{cents,display} }, priciest
     first). Surfaces what a tracked staple costs from its matching purchases —
     "~$42/mo on coffee". Read-only insight; no action, no client date needed
     (the derivation already gates on >= 3 purchases). Money strings come from
     the server verbatim ({cents,display}) — the pantry reports money, never
     moves it. Honest limit: merchant-level, so it's the whole coffee shop, not
     one cup, and a grocery-hidden staple shows nothing. */
  /* ===== "Still tracking these?" — the curation guard (Pantry v2 inc 6)
     Pure function of stale_staples[] (each { item_id, name, last_activity,
     tracked_since, last_status_change, last_purchase }) and the client's
     today. The derivation is clock-free; the ~6-month grace is decided here.
     A prompt to review, never an assertion — the action is the existing
     "stop tracking" (data-item-remove, with its confirm), and leaving it is
     fine: salt is stocked forever. */
  function staleStaplesHTML(stale, todayISO, graceDays) {
    if (!stale || !stale.length || !todayISO) return "";
    const grace = graceDays == null ? 180 : graceDays;
    const rows = stale
      .map((s) => ({ s, days: daysBetween(s.last_activity, todayISO) }))
      .filter((x) => x.days >= grace);
    if (!rows.length) return "";
    const li = rows.map(({ s, days }) => `<li>
        <span class="ic">${itemIcon({ name: s.name })}</span>
        <div class="grow">
          <div class="title">${esc(s.name)}</div>
          <div class="sub">no sign of life since ${esc(shortDate(s.last_activity))} · ${Math.floor(days / 30)} mo</div>
        </div>
        <button class="btn small" data-item-remove="${s.item_id}">Stop tracking</button>
      </li>`).join("");
    return `<div class="card suggest-card">
        <p class="eyebrow">Still tracking these?</p>
        <ul class="list">${li}</ul>
        <p class="recat-note">Stocked for months with no restock seen — keep the list to the things you'd hate to run out of. Leaving one is fine.</p>
      </div>`;
  }

  /* ===== "Also grab while you're out" — the trip, composed (Pantry v2 inc 5)
     Pure function of trip_plan.due_soon[] (each { item_id, name, store,
     snoozed_until, predicted_date, typical }) and the client's today. The
     derivation is clock-free; "due this week" and "not snoozed right now"
     are decided here. Each row's action is the existing "Mark low" (it drops
     the staple onto the list — the same verb as the forecast card). Returns
     { html, total_cents, count } so the estimate line can price the trip two
     ways. */
  function tripDueHTML(plan, todayISO, horizonDays) {
    const empty = { html: "", total_cents: 0, count: 0 };
    if (!plan || !plan.due_soon || !plan.due_soon.length || !todayISO) return empty;
    const horizon = horizonDays == null ? 7 : horizonDays;
    const rows = plan.due_soon
      .filter((d) => !(d.snoozed_until && d.snoozed_until > todayISO))
      .map((d) => ({ d, days: daysBetween(todayISO, d.predicted_date) }))
      .filter((x) => x.days <= horizon);
    if (!rows.length) return empty;
    const total = rows.reduce((n, x) => n + (x.d.typical ? x.d.typical.cents : 0), 0);
    const li = rows.map(({ d, days }) => {
      const when = days < 0 ? "overdue" : days === 0 ? "due today" : `due in ${days} day${days === 1 ? "" : "s"}`;
      const bits = [when, d.store ? "🏬 " + esc(d.store) : "", d.typical ? "~" + esc(d.typical.display) : ""]
        .filter(Boolean).join(" · ");
      return `<li>
        <span class="ic">${itemIcon({ name: d.name })}</span>
        <div class="grow">
          <div class="title">${esc(d.name)}</div>
          <div class="sub">${bits}</div>
        </div>
        <button class="btn small" data-mark-low="${d.item_id}">Add to list</button>
      </li>`;
    }).join("");
    return {
      html: `<details class="trip-due" open>
          <summary>Also grab while you're out (${rows.length})</summary>
          <ul class="list">${li}</ul>
        </details>`,
      total_cents: total, count: rows.length,
    };
  }

  /* ===== "Costco, Aug 19 — restock these 3?" — trip closure (inc 5)
     Pure function of trip_closure[] (each { purchase: { date, description,
     amount }, items: [{ item_id, name, status }], item_ids }). One confirm
     per TRIP fires the restock_items batch (data-restock-all carries the
     ids); the per-item "Looks like you restocked?" card keeps only items not
     covered by a group (the caller filters). Suggest-don't-assert: it asks. */
  function tripClosureHTML(groups) {
    if (!groups || !groups.length) return "";
    const cards = groups.map((g) => {
      const p = g.purchase || {};
      const chips = (g.items || []).map((i) =>
        `<span class="badge ${i.status === "out" ? "overdue" : "due"}">${esc(i.name)}</span>`).join(" ");
      return `<div class="card restock-card">
          <p class="eyebrow">Looks like a restock trip</p>
          <p class="match-hint" style="margin:2px">🛒 ${esc(p.description || "")} · ${esc(shortDate(p.date))}${p.amount ? " · " + esc(p.amount.display) : ""}</p>
          <p class="sub" style="margin:6px 2px">${chips}</p>
          <div class="dlg-actions"><span class="spacer"></span>
            <button class="btn small primary" data-restock-all="${(g.item_ids || []).join(",")}">Yes, restocked all ${(g.items || []).length}</button>
          </div>
        </div>`;
    }).join("");
    return cards;
  }

  /* ===== "This trip ≈ $X" — the shopping list, priced (Pantry v2 inc 4)
     Pure function of list_estimate ({ lines, total, priced_count,
     unpriced_count }). Honest about coverage: the total is only over items
     with a purchase history, and the line says how many of the list that is.
     Empty when nothing on the list could be priced. */
  function listEstimateHTML(est, dueTotalCents, dueCount) {
    if (!est || !est.priced_count || !est.total) return "";
    const n = est.priced_count + est.unpriced_count;
    const cover = est.unpriced_count ? ` · ${est.priced_count} of ${n} priced` : "";
    const withDue = dueCount && dueTotalCents
      ? ` · ≈ ${esc(fmt((est.total.cents + dueTotalCents) / 100))} with the ${dueCount} due soon`
      : "";
    return `<p class="sub list-estimate">This trip ≈ ${esc(est.total.display)}${cover}${withDue}</p>`;
  }

  // Price drift badge for a staple_spend entry: shown only when the recent
  // restocks moved >= 15% vs earlier ones (view threshold over change_bp).
  function priceTrendBadge(s) {
    if (s.change_bp == null || Math.abs(s.change_bp) < 1500) return "";
    const pct = Math.round(Math.abs(s.change_bp) / 100);
    return s.change_bp > 0
      ? `<span class="badge overdue">↑ ${pct}%</span>`
      : `<span class="badge">↓ ${pct}%</span>`;
  }

  function stapleSpendHTML(spend) {
    if (!spend || !spend.length) return "";
    const li = spend.map((s) => {
      const monthly = s.monthly ? esc(s.monthly.display) : "";
      const total = s.total ? esc(s.total.display) : "";
      return `<li>
        <span class="ic">${itemIcon({ name: s.name })}</span>
        <div class="grow">
          <div class="title">${esc(s.name)}</div>
          <div class="sub">${total} over ${s.months_spanned} mo · ${s.purchases_seen}×</div>
        </div>
        ${priceTrendBadge(s)}
        <span class="badge due">~${monthly}/mo</span>
      </li>`;
    }).join("");
    return `<div class="card suggest-card">
        <p class="eyebrow">What your staples cost</p>
        <ul class="list">${li}</ul>
      </div>`;
  }

  /* ===== "You shopped — check your list" — post-shopping review nudge =====
     Pure function of last_shopping_trip ({date, merchant, category} | null), the
     shopping list, and the client's today. Leans into the merchant-not-product
     limit: the feed can't say WHAT you bought inside a grocery run, so rather
     than guess which staples you restocked, it prompts a human to review. Shows
     ONLY for a recent trip (within windowDays, default 3) when there's a non-
     empty list to check off — so it clears itself once the list is emptied or the
     trip ages out. No action of its own: it points at the "Need to buy" card
     right below (whose Got-it buttons do the checking off). The derivation is
     clock-free; "recent" is decided here (no today → no nudge). */
  function postShoppingHTML(trip, shopping, todayISO, windowDays) {
    if (!trip || !todayISO || !shopping || !shopping.length) return "";
    const window = windowDays == null ? 3 : windowDays;
    const days = daysBetween(trip.date, todayISO);
    if (days < 0 || days > window) return "";   // future, or aged out
    const when = days === 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
    return `<div class="card restock-card">
        <p class="eyebrow">You shopped ${when}</p>
        <p class="match-hint" style="margin:2px">🛒 ${esc(trip.merchant)} — check off anything you restocked below.</p>
      </div>`;
  }

  /* ===== inventory ("the pantry") — INVENTORY-DESIGN inc 3 + step 5 =====
     Pure function of the /api/inventory JSON:
       { items: [staples, urgent-first], shopping: [staples low/out + oneoffs],
         low_count, restock_suggestions: [{ item_id, name, status, matched_by,
           purchase: { date, description, amount: {cents, display} } }] }
     Three cards: a purchase-feed "Looks like you restocked?" nudge (each a
     one-tap confirm that marks the staple stocked, showing the evidence
     purchase — INVENTORY-DESIGN step 5), a derived "Need to buy" list (check
     items off as bought; 2+ items also get a one-tap "Got everything" batch —
     Pantry v2 inc 1), and the staples tracker (a stocked / low / out
     drop-down per staple; the 🔎 / ⏰ / 🏬 setters are parked, see
     PANTRY_PARKED). Each add/track card ends in a quick-add field. Interaction wiring
     lives in app.js; this only builds the markup + its data-* hooks. A staple
     that's low/out shows in both the nudge and shopping cards on purpose —
     they're views over the same items. */
  /* Pantry controls that are parked: hidden AND switched off, not deleted.
     Alta wants to rethink the pantry plan before these come back, so the
     routes, verbs, columns and setter code all stay; flip a flag to false to
     bring that control back (render shows it, app.js wires it again).
       ordered  — the 📦 "mark as ordered" button on Need-to-buy rows (#015).
                  The "On the way" drawer still shows anything already ordered
                  so it can be resolved (Arrived / Didn't come).
       store    — the 🏬 "where is this bought" setter + hint on staples (#014).
                  Need to buy still groups by any store already set.
       reminder — the ⏰ restock-interval setter + hint on staples.
       match    — the 🔎 purchase-match setter + hint on staples, and the
                  "Check the match?" card (its only action is that editor). */
  const PANTRY_PARKED = Object.freeze({ ordered: true, store: true, reminder: true, match: true });

  // The three statuses a staple's drop-down offers. 'ordered' (#015) is set by
  // the 📦 flow, not picked here; a staple already in it shows it as a
  // disabled, selected option so the control never lies about the row.
  const STAPLE_STATUS_CHOICES = [["stocked", "Stocked"], ["low", "Low"], ["out", "Out"]];
  const STATUS_LABEL = { stocked: "Stocked", low: "Low", out: "Out", ordered: "On the way" };
  function statusSelectHTML(it) {
    const cur = String(it.status == null ? "" : it.status);
    const known = STAPLE_STATUS_CHOICES.some(([v]) => v === cur);
    const extra = known ? ""
      : `<option value="${esc(cur)}" selected disabled>${esc(STATUS_LABEL[cur] || cur)}</option>`;
    const opts = STAPLE_STATUS_CHOICES.map(([v, label]) =>
      `<option value="${v}"${v === cur ? " selected" : ""}>${label}</option>`).join("");
    return `<select class="status-select ${esc(cur)}" data-item-status="${it.id}"
                    aria-label="${esc(it.name)} is ${esc(STATUS_LABEL[cur] || cur)}; choose a status">${extra}${opts}</select>`;
  }

  // The inline rename editor a staple row turns into when its ✎ is tapped
  // (app.js swaps it into the <li> and wires Save / Cancel). One text field
  // pre-filled with the current name, 16px so iPhone Safari doesn't zoom in.
  // `error` (optional) is the server's refusal, shown under the field.
  function stapleRenameFormHTML(it, error) {
    return `<form class="item-rename" data-rename-form="${it.id}" autocomplete="off">
        <input name="name" maxlength="100" value="${esc(it.name)}"
               aria-label="New name for ${esc(it.name)}" enterkeyhint="done">
        <button class="btn small primary" type="submit">Save</button>
        <button class="btn small" type="button" data-rename-cancel>Cancel</button>
        ${error ? `<div class="sub rename-error" role="alert">${esc(error)}</div>` : ""}
      </form>`;
  }

  function inventoryHTML(data, todayISO, opts) {
    const items = data.items || [];
    const shopping = data.shopping || [];
    // opts.open: the Set of drop-downs open on this device (app.js remembers
    // it, like the Calendar tab's). opts.parked overrides PANTRY_PARKED (tests).
    const o = opts || {};
    const open = o.open || new Set();
    const parked = o.parked || PANTRY_PARKED;
    // #014 snooze is view-layer: the derivations are clock-free, so "snoozed
    // right now" means snoozed_until is strictly after the client's today.
    // A snoozed item leaves the active list AND its restock nudges.
    const isSnoozed = (x) => isSnoozedNow(x, todayISO);
    const closure = (data.trip_closure || []).map((g) => ({
      ...g, items: (g.items || []).filter((i) => !isSnoozed(i)) }))
      .filter((g) => g.items.length >= 2)
      .map((g) => ({ ...g, item_ids: g.items.map((i) => i.item_id) }));
    const covered = new Set(closure.flatMap((g) => g.item_ids));
    const suggestions = (data.restock_suggestions || [])
      .filter((s) => !isSnoozed(s) && !covered.has(s.item_id));
    const closureCard = tripClosureHTML(closure);
    const due = tripDueHTML(data.trip_plan, todayISO);
    const forecastCard = restockForecastHTML(
      (data.restock_forecast || []).filter((f) => !isSnoozed(f)), todayISO);
    const trackCard = newStapleSuggestionsHTML(data.new_staple_suggestions, open.has("pantry-track"));
    const matchCard = parked.match ? "" : unmatchedStaplesHTML(data.unmatched_staples, todayISO);
    const staleCard = staleShoppingHTML(data.stale_shopping_items, todayISO);
    const curationCard = staleStaplesHTML(data.stale_staples, todayISO);
    const spendCard = stapleSpendHTML(data.staple_spend);
    // The generic "you shopped — check your list" nudge yields to a concrete
    // closure card when one exists for a recent trip (same event, one card).
    const tripCard = closureCard ? "" : postShoppingHTML(data.last_shopping_trip, shopping, todayISO);

    const restockCard = suggestions.length
      ? `<div class="card restock-card">
          <p class="eyebrow">Looks like you restocked?</p>
          <ul class="list">${suggestions.map((s) => {
            const p = s.purchase || {};
            const amt = p.amount ? esc(p.amount.display) : "";
            return `<li>
              <span class="ic">${itemIcon({ name: s.name })}</span>
              <div class="grow">
                <div class="title">${esc(s.name)}</div>
                <div class="sub">Bought ${esc(p.description || "")} · ${esc(shortDate(p.date))}${amt ? " · " + amt : ""}</div>
              </div>
              <button class="btn small primary" data-restock-confirm="${s.item_id}">Yes, restocked</button>
            </li>`;
          }).join("")}</ul>
        </div>`
      : "";

    const activeShopping = shopping.filter((it) => !isSnoozed(it));
    const snoozedShopping = shopping.filter(isSnoozed);
    // A Need-to-buy row fits a phone (Nov 20): icon, the name, one line under
    // it saying why it's here (Out / Low / One-off, then the deadline and any
    // note), Got it, and a ⋯ menu holding the less frequent actions (deadline,
    // snooze, and for a one-off "Don't need it"). Before, a status badge, a
    // deadline badge and three icon buttons sat beside the name and cut it
    // down to "AA b…" at 375px.
    const shopRow = (it) => {
      const why = it.kind === "oneoff"
        ? `<span class="shop-why">One-off</span>`
        : `<span class="shop-why ${it.status === "out" ? "out" : "low"}">${esc(STATUS_LABEL[it.status] || it.status)}</span>`;
      // The deadline reads against the client's today (#014): past → red.
      const needBy = it.need_by
        ? ` · <span class="shop-by${todayISO && it.need_by < todayISO ? " late" : ""}">by ${esc(shortDate(it.need_by))}</span>`
        : "";
      const note = it.note ? ` · ${esc(it.note)}` : "";
      const name = esc(it.name);
      return `<li class="shop-row">
        <span class="ic">${itemIcon(it)}</span>
        <div class="grow">
          <div class="title">${name}</div>
          <div class="sub">${why}${needBy}${note}</div>
        </div>
        <button class="btn small" data-item-got="${it.id}">Got it</button>
        <details class="row-more">
          <summary class="item-x item-match" aria-label="More for ${name}">⋯</summary>
          <div class="row-menu">
            ${parked.ordered ? "" : `<button type="button" data-item-ordered="${it.id}">📦 Ordered it</button>`}
            <button type="button" data-item-needby="${it.id}">📅 ${it.need_by ? "Change deadline" : "Need it by…"}</button>
            <button type="button" data-item-snooze="${it.id}">💤 Snooze</button>
            ${it.kind === "oneoff" ? `<button type="button" class="danger" data-item-drop="${it.id}">✕ Don't need it</button>` : ""}
          </div>
        </details>
      </li>`;
    };
    // Grouped by store when any active row has one (#014): stores A→Z, the
    // ungrouped rest last under "Anywhere". No stores set → the flat list.
    let shopList;
    if (activeShopping.some((it) => it.store)) {
      const groups = new Map();
      activeShopping.forEach((it) => {
        const key = it.store || "";
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(it);
      });
      const stores = [...groups.keys()].filter(Boolean)
        .sort((a, b) => a.localeCompare(b));
      if (groups.has("")) stores.push("");
      shopList = stores.map((store) => `
        <p class="sub shop-store">${store ? "🏬 " + esc(store) : "Anywhere"}</p>
        <ul class="list">${groups.get(store).map(shopRow).join("")}</ul>`).join("");
    } else {
      shopList = `<ul class="list">${activeShopping.map(shopRow).join("")}</ul>`;
    }
    const snoozedRows = snoozedShopping.length
      ? `<details class="shop-snoozed">
          <summary>💤 Snoozed (${snoozedShopping.length})</summary>
          <ul class="list">${snoozedShopping.map((it) => `<li>
            <span class="ic">${itemIcon(it)}</span>
            <div class="grow">
              <div class="title">${esc(it.name)}</div>
              <div class="sub">until ${esc(shortDate(it.snoozed_until))}</div>
            </div>
            <button class="btn small" data-item-wake="${it.id}">Wake</button>
          </li>`).join("")}</ul>
        </details>`
      : "";
    // "On the way" (#015): ordered, not yet arrived — handled, not stocked.
    // updated_at is the ordered-at; past 7 days the row asks "still waiting?".
    const onTheWay = data.on_the_way || [];
    const orderedRows = onTheWay.length
      ? `<details class="shop-ordered" open>
          <summary>📦 On the way (${onTheWay.length})</summary>
          <ul class="list">${onTheWay.map((it) => {
            const since = (it.updated_at || "").slice(0, 10);
            const days = todayISO && since ? daysBetween(since, todayISO) : 0;
            const wait = days >= 7 ? ` · still waiting? (${days} days)` : "";
            return `<li>
              <span class="ic">${itemIcon(it)}</span>
              <div class="grow">
                <div class="title">${esc(it.name)}</div>
                <div class="sub">ordered ${esc(shortDate(since))}${wait}</div>
              </div>
              <button class="btn small primary" data-item-arrived="${it.id}">Arrived</button>
              <button class="btn small" data-item-missed="${it.id}">Didn't come</button>
            </li>`;
          }).join("")}</ul>
        </details>`
      : "";
    // "Got everything" sits right under the rows it checks off, ahead of the
    // On-the-way / Snoozed drawers (it never touches those).
    const gotAll = activeShopping.length > 1
      ? `<button class="btn small inv-got-all" id="inv-got-all"
          data-got-all="${activeShopping.map((it) => it.id).join(",")}">Got everything (${activeShopping.length})</button>`
      : "";
    const shopRows = (activeShopping.length
      ? shopList + gotAll
      : `<p class="empty">${snoozedShopping.length
          ? "Nothing needed right now — some items are snoozed below."
          : "Nothing to buy — you're all stocked 🌿"}</p>`);
    const drawers = orderedRows + snoozedRows;

    const stapleRows = items.length
      ? `<ul class="list">${items.map((it) => `
          <li>
            <span class="ic">${itemIcon(it)}</span>
            <div class="grow">
              <div class="title">${esc(it.name)}</div>
              ${it.note ? `<div class="sub">${esc(it.note)}</div>` : ""}
              ${!parked.reminder && it.restock_interval_days ? `<div class="sub match-hint">⏰ remind every ${it.restock_interval_days} days</div>` : ""}
              ${!parked.match && it.restock_match ? `<div class="sub match-hint">🔎 matches “${esc(it.restock_match)}”</div>` : ""}
              ${!parked.store && it.store ? `<div class="sub match-hint">🏬 ${esc(it.store)}</div>` : ""}
            </div>
            ${statusSelectHTML(it)}
            ${parked.store ? "" : `<button class="item-x item-match" data-item-store="${it.id}"
                    aria-label="Set where ${esc(it.name)} is bought">🏬</button>`}
            ${parked.reminder ? "" : `<button class="item-x item-match" data-item-interval="${it.id}"
                    aria-label="Set a restock reminder for ${esc(it.name)}">⏰</button>`}
            ${parked.match ? "" : `<button class="item-x item-match" data-item-match="${it.id}"
                    aria-label="Set a purchase match for ${esc(it.name)}">🔎</button>`}
            <button class="item-x item-match" data-item-rename="${it.id}"
                    aria-label="Rename ${esc(it.name)}">✎</button>
            <button class="item-x" data-item-remove="${it.id}"
                    aria-label="Stop tracking ${esc(it.name)}">✕</button>
          </li>`).join("")}</ul>`
      : `<p class="empty">No staples tracked yet. Add the things you'd hate to run out of.</p>`;
    // The Staples summary still reads when closed: how many, and how many are
    // low / out (counts only). Zero staples → it starts open, so the add field
    // and the "add the things you'd hate to run out of" hint aren't buried.
    const nLow = items.filter((it) => it.status === "low").length;
    const nOut = items.filter((it) => it.status === "out").length;
    const stapleMeta = !items.length ? "none yet"
      : (nLow || nOut)
        ? [nLow ? `${nLow} low` : "", nOut ? `${nOut} out` : ""].filter(Boolean).join(" · ")
        : "all stocked";
    const staplesOpen = open.has("pantry-staples") || !items.length;

    return `
      <div class="section-head">
        <p class="eyebrow" style="margin:0">The pantry</p>
        ${activeShopping.length ? `<span class="badge due">${activeShopping.length} to buy</span>` : ""}
        <button type="button" class="btn small inv-scan" id="inv-scan">📷 Scan a receipt</button>
      </div>
      ${closureCard}
      ${restockCard}
      ${tripCard}
      <div class="card">
        <p class="eyebrow">Need to buy</p>
        ${listEstimateHTML(data.list_estimate, due.total_cents, due.count)}
        ${shopRows}
        ${due.html}
        ${drawers}
        <form class="inv-add" id="inv-add-oneoff" autocomplete="off">
          <input name="name" maxlength="100" placeholder="Add something to buy…">
          <button class="btn small primary" type="submit">Add</button>
        </form>
        <button type="button" class="ask-from" data-ask="pantry">💬 Ask about the pantry</button>
      </div>
      ${staleCard}
      ${forecastCard}
      ${curationCard}
      <details class="card cal-fold inv-fold" data-fold="pantry-staples"${staplesOpen ? " open" : ""}>
        <summary class="cal-fold-h">
          <span class="cal-fold-t">Staples</span>
          ${items.length ? `<span class="group-count">${items.length}</span>` : ""}
          <span class="cal-sum">${stapleMeta}</span>
        </summary>
        ${stapleRows}
        <form class="inv-add" id="inv-add-staple" autocomplete="off">
          <input name="name" maxlength="100" placeholder="Track a staple…">
          <button class="btn small primary" type="submit">Add</button>
        </form>
      </details>
      ${spendCard}
      ${trackCard}
      ${matchCard}`;
  }

  // Which "power" a pip signals: green for read-only/advisory, honey for
  // anything that can write, sage for recommend/edit-then-stop. A glanceable
  // encoding of what each agent is allowed to do — real catalog status.
  function agentTone(access) {
    const a = (access || "").toLowerCase();
    if (/write|tag/.test(a)) return "w";
    if (/recommend|edit|advis/.test(a)) return "a";
    return "r";
  }

  function agentChip(val, cls) {
    if (!val) return "";
    return `<span class="agent-chip${cls ? " " + cls : ""}">${esc(val)}</span>`;
  }

  function agentTile(ag) {
    const showModel = ag.model && ag.model !== "—" && ag.model !== "inherits";
    const chips = [
      agentChip(ag.access),
      showModel ? `<span class="agent-chip model">${esc(ag.model)}</span>` : "",
      agentChip(ag.surface, "ghost"),
      agentChip(ag.cadence, "ghost"),
    ].join("");
    return `
      <div class="agent-tile">
        <div class="agent-top">
          <span class="agent-ic">${esc(ag.icon)}</span>
          <div class="agent-id">
            <div class="agent-name">${esc(ag.name)}</div>
            <div class="agent-kind">${esc(ag.kind)}</div>
          </div>
          <span class="agent-pip ${agentTone(ag.access)}"></span>
        </div>
        <p class="agent-tagline">${esc(ag.tagline)}</p>
        <div class="agent-chips">${chips}</div>
      </div>`;
  }

  // The "What the labels mean" key — every pill's plain-language meaning, from
  // the catalog's own glossary (single source). Collapsed by default: each
  // dimension is a native <details>, click the header to reveal its terms.
  function agentKeyHTML(glossary) {
    if (!glossary || !glossary.length) return "";
    const groups = glossary.map((grp) => `
      <details class="key-group">
        <summary class="key-h">${esc(grp.label)}</summary>
        <dl class="key-list">${grp.terms.map((t) => `
          <div class="key-row"><dt>${esc(t.term)}</dt><dd>${esc(t.gloss)}</dd></div>`).join("")}
        </dl>
      </details>`).join("");
    return `
      <div class="card agent-key">
        <p class="eyebrow">What the labels mean</p>
        ${groups}
      </div>`;
  }

  // The ops panel at the foot of the Agents tab: guardian heartbeat, a
  // Sync-now control, and recent audit activity. Pure — the button's result
  // line is re-rendered by app.js after the POST.
  function opsPanelHTML(health, audit) {
    const h = health || {};
    const badge = !h.available
      ? `<span class="badge due">no report</span>`
      : /GREEN/.test(h.report || "") ? `<span class="badge paid">green</span>`
      : /RED/.test(h.report || "") ? `<span class="badge overdue">red</span>`
      : `<span class="badge due">amber</span>`;
    const healthBody = h.available
      ? `<pre class="ops-report">${esc(h.report)}</pre>
         <p class="agent-note">checked ${h.age_hours}h ago</p>`
      : `<p class="agent-note">No guardian report here — it lives on the Pi (normal on a dev machine).</p>`;
    const entries = ((audit && audit.entries) || []).map((e) => `
      <div class="key-row"><dt>${esc(e.actor)}</dt>
        <dd>${esc(e.action)}${e.target ? " · " + esc(e.target) : ""}
          <span class="ops-when">${esc(shortDate((e.at || "").slice(0, 10)))}</span></dd>
      </div>`).join("");
    return `
      <div class="card ops-panel">
        <p class="eyebrow">Operations</p>
        <div class="ops-row">
          <span class="ops-h">Pi health ${badge}</span>
        </div>
        <details class="key-group">
          <summary class="key-h">Guardian report</summary>
          ${healthBody}
        </details>
        <details class="key-group">
          <summary class="key-h">Recent activity</summary>
          <dl class="key-list">${entries || ""}</dl>
          ${entries ? "" : `<p class="agent-note">Nothing logged yet.</p>`}
        </details>
      </div>`;
  }

  // The Agents tab: Ledger's autonomous layer as a field of Garden tiles,
  // grouped by nature, with a Key that explains every label. Pure function of
  // the catalog; v1 shows catalog facts, not live health.
  function agentsHTML(data) {
    const groups = (data && data.groups) || [];
    const glossaryList = (data && data.glossary) || [];
    const sections = groups
      .filter((g) => g.agents && g.agents.length)
      .map((g) => `
        <details class="agent-group">
          <summary class="group-h"><span class="group-name">${esc(g.label)}</span><span class="group-count">${g.agents.length}</span></summary>
          <div class="agent-grid">${g.agents.map((ag) => agentTile(ag)).join("")}</div>
        </details>`).join("");
    const note = data && data.live_status
      ? ""
      : `<p class="agent-note">Catalog view — what each one is and can do. Live health is coming.</p>`;
    // The architecture map lives at its own page (/trace); surface it here,
    // since this tab is where the system explains itself. Opens in a new tab so
    // the app keeps its place (the map page has no "back" of its own).
    const traceLink = `
      <a class="trace-link" href="/trace" target="_blank" rel="noopener">
        <span class="trace-ic">🗺</span>
        <span class="trace-txt"><b>Architecture map</b><span class="trace-sub">Trace every path — caller to verb to object to derivation to door</span></span>
        <span class="trace-arrow">↗</span>
      </a>`;
    return `
      <div class="agents-view">
        <div class="agents-head">
          <h2>Agents</h2>
          ${note}
        </div>
        ${traceLink}
        ${sections || `<p class="empty">No agents configured.</p>`}
        ${sections ? agentKeyHTML(glossaryList) : ""}
      </div>`;
  }

  // The Help sheet: the Charlee-facing "Your Money, Together" guide, in-app.
  // Plain language, nothing technical: start with Ask, what it can do for
  // you, what it will never touch, and a one-line map of the tabs. The tab
  // map is driven by the SAME `tabs` list the nav is built from
  // ([[key, label, glyph], ...]) so it cannot drift from the real app — a
  // tab without a blurb here still appears, just without the sentence. Every
  // tab row and the "open Ask" button carry data-tab so app.js can navigate;
  // nothing here reads or writes data.
  const HELP_TAB_BLURB = {
    dashboard: "The big picture — who owes who, what you've spent this month, and what's coming up.",
    activity:  "Every transaction. Tap one to fix its label or details.",
    bills:     "Your shared bill calendar — what's due, when, and what's paid. Mark things paid here.",
    goals:     "What you're saving toward, and how it's growing.",
    analytics: "Trends over time — for when you're curious. Nothing you need to touch.",
    inventory: "The shared shopping list and the staples you keep on hand.",
    ask:       "The assistant. Your shortcut whenever you're unsure — start here.",
    agents:    "The helpers running in the background, and a map of how the app fits together. Just for looking.",
  };
  function helpSheetHTML(tabs) {
    const tabRows = (tabs || []).map(([key, label, glyph]) =>
      `<button class="help-tab" data-tab="${esc(key)}" type="button">` +
      `<span class="g">${glyph || ""}</span>` +
      `<span class="grow"><span class="name">${esc(label)}</span>` +
      `<span class="what">${esc(HELP_TAB_BLURB[key] || "")}</span></span></button>`).join("");
    return `
      <p class="sheet-title">How this works</p>
      <div class="help-body">
        <h3 class="help-h">The easiest way in: just ask.</h3>
        <p>There's a tab called <b>Ask</b>. Type a question the way you'd say it out loud, and it answers in plain words — reading the very same numbers the app shows you. No wrong questions.</p>
        <div class="help-chat" role="img" aria-label="Example conversation in the Ask tab">
          <div class="ask-msg ask-you">How are we doing this month?</div>
          <div class="ask-msg ask-bot">You've spent a bit less than last month, and both bills are covered. 🌿</div>
          <div class="ask-msg ask-you">Who owes who right now?</div>
          <div class="ask-msg ask-bot">Right now it's a little from shared expenses. Want the breakdown?</div>
        </div>
        <button class="btn primary help-open-ask" data-tab="ask" type="button">💬 Open Ask</button>

        <h3 class="help-h">A few things it'll do for you.</h3>
        <p>Just say the word. It always tells you what it did, it asks first before changing anything, and <b>every change can be undone.</b></p>
        <ul class="help-can">
          <li><span class="ic">🏷️</span><span><b>Label a deposit</b><br>“That $500 was my paycheck” — and it tags it so your income stays right.</span></li>
          <li><span class="ic">🔀</span><span><b>Move a charge to the right spot</b><br>“That Target run was Household, not Groceries” — it re-files it. Totals and who-owes-who don't budge.</span></li>
          <li><span class="ic">🧺</span><span><b>Keep the pantry list</b><br>“We're out of coffee” or “add paper towels” — it updates the shared shopping list.</span></li>
          <li><span class="ic">🌱</span><span><b>Start a bill or a savings goal</b><br>“Add a $60 gym bill on the 3rd” or “save toward a $1,200 trip” — it sets it up.</span></li>
        </ul>
        <p class="help-tip">💬 <b>See a little “Ask” button on a screen?</b> Tap it — it opens Ask already knowing what you were looking at, so you don't have to explain.</p>

        <div class="help-safe">
          <h3 class="help-h">What it will never touch.</h3>
          <p>The assistant helps with words and lists — never with your actual money. You're always the one in control.</p>
          <ul>
            <li><span class="check">✓</span><span>It <b>never moves money</b>, pays anyone, or sends anything anywhere.</span></li>
            <li><span class="check">✓</span><span>It <b>never settles up</b> on its own — recording a payback is always a tap <em>you</em> make.</span></li>
            <li><span class="check">✓</span><span>It <b>asks before</b> it changes anything, and shows you where it landed so you can check.</span></li>
            <li><span class="check">✓</span><span>Anything it does can be <b>undone</b>. You genuinely cannot break this by trying things.</span></li>
          </ul>
        </div>

        <h3 class="help-h">See it on your calendar.</h3>
        <p>Bills, savings-goal dates, and shopping deadlines can show up right in your phone's calendar app — and they keep themselves up to date. Tap once, subscribe, done. A bill that isn't paid yet reminds you at 9 AM two days before it's due (autopay bills stay quiet). If they don't show on an iPhone, turn off &ldquo;Remove Alerts&rdquo; in that subscribed calendar's settings.</p>
        <div class="help-cal" id="help-cal"><button class="btn" id="help-cal-btn" type="button">📅 Get my calendar link</button></div>

        <h3 class="help-h">Back from the store? Snap the receipt.</h3>
        <p>On the Pantry tab, tap <b>📷 Scan a receipt</b> and take a photo (up to 3 for a long one). You'll see every line and what it will do: restock, add as new, or skip. Nothing changes until you tap Save. It remembers your choices for next time, and it never touches money.</p>

        <h3 class="help-h">The tabs, at a glance.</h3>
        <p>If you'd rather poke around than ask, tap one:</p>
        <div class="help-tabs">${tabRows}</div>

        <p class="help-stuck">🌿 <b>If you're ever stuck</b> — open Ask and say it in your own words. You can't get it wrong, and you can't break anything.<br><em>And if all else fails — just text Alta. 💚</em></p>
      </div>`;
  }

  // The calendar-subscribe links, swapped into the Help sheet's #help-cal box
  // once app.js has fetched /api/calendar/link. Pure function of the links
  // object ({webcal, https}); null/undefined renders nothing. webcal:// is
  // the one-tap subscribe on iPhone/Mac; the https URL is shown for pasting
  // into anything else (Google Calendar's "from URL", a desktop client).
  function calendarLinkHTML(links) {
    if (!links) return "";
    return `<a class="btn primary" href="${esc(links.webcal)}">📅 Add to my calendar</a>
      <p class="help-cal-url">On iPhone that's one tap. Anywhere else, subscribe to this address:</p>
      <code class="help-cal-code">${esc(links.https)}</code>`;
  }

  // The "More" bottom sheet: every tab as a tile, so all tabs are reachable
  // from any page (the mobile bar only pins Home/Activity/Ask + Add). `items`
  // is [[key, label, glyph], ...]; the active tab is highlighted.
  // The greeting kicker: the time-of-day hello, plus the pantry line as a
  // button when the shopping list has anything on it (tap opens the list
  // sheet below). n is list_count from /api/inventory/badge; 0 shows no line.
  function greetKickerHTML(part, n) {
    const head = `${esc(part)} 🌿`;
    if (!n) return head;
    const label = `${n} thing${n === 1 ? "" : "s"} on the list`;
    return `${head} · <button type="button" class="greet-link" data-greet-list ` +
      `aria-haspopup="dialog" aria-label="${esc(label)}, show them">${esc(label)} ›</button>`;
  }

  // Snooze is view-layer (#014: the derivations are clock-free), so "snoozed
  // right now" means snoozed_until is after the client's today. The greeting's
  // count and the Pantry tab's "N to buy" both count only the rest, so the two
  // say the same number (Nov 20: the greeting used to count snoozed items too).
  function isSnoozedNow(it, todayISO) {
    return !!(it && it.snoozed_until && todayISO && it.snoozed_until > todayISO);
  }
  function activeListCount(items, todayISO) {
    return (items || []).filter((it) => !isSnoozedNow(it, todayISO)).length;
  }

  // The sheet the greeting's "N things on the list" opens: the rows the count
  // counts (the badge's items, one read of shopping_list), so the two never
  // disagree; snoozed rows follow under their own heading, outside the count.
  // Each row and the footer button open the Pantry tab, where the list is
  // handled. Pure; nothing here writes.
  function listSheetHTML(items, todayISO) {
    const all = items || [];
    const open = `<button type="button" class="btn primary list-open" data-tab="inventory">Open Pantry</button>`;
    const list = all.filter((it) => !isSnoozedNow(it, todayISO));
    const snoozed = all.filter((it) => isSnoozedNow(it, todayISO));
    if (!all.length) {
      return `<p class="sheet-title">On the shopping list</p>` +
        `<p class="empty">Nothing on the list right now 🌿</p>` + open;
    }
    const row = (it) => {
      const tag = it.kind === "oneoff"
        ? `<span class="badge due">need</span>`
        : `<span class="badge ${it.status === "out" ? "overdue" : "due"}">${esc(it.status)}</span>`;
      const bits = [];
      if (it.store) bits.push(esc(it.store));
      if (it.need_by) bits.push(`by ${esc(shortDate(it.need_by))}`);
      if (it.snoozed_until && todayISO && it.snoozed_until > todayISO) {
        bits.push(`snoozed till ${esc(shortDate(it.snoozed_until))}`);
      }
      const sub = bits.length ? bits.join(" · ") : (it.kind === "oneoff" ? "one-off" : "staple");
      return `<li><button type="button" class="list-row" data-tab="inventory">
        <span class="ic">${itemIcon(it)}</span>
        <span class="grow"><span class="title">${esc(it.name)}</span>
          <span class="sub">${sub}</span></span>
        ${tag}</button></li>`;
    };
    const rows = list.length ? `<ul class="list-sheet">${list.map(row).join("")}</ul>`
      : `<p class="empty">Nothing to buy right now — it's all snoozed.</p>`;
    const later = snoozed.length
      ? `<p class="sub list-sheet-h">💤 Snoozed (${snoozed.length})</p>` +
        `<ul class="list-sheet">${snoozed.map(row).join("")}</ul>`
      : "";
    return `<p class="sheet-title">On the shopping list (${list.length})</p>` +
      rows + later + open;
  }

  function moreSheetHTML(items, active) {
    const tiles = items.map(([key, label, glyph]) =>
      `<button class="more-tile${key === active ? " on" : ""}" data-tab="${esc(key)}" type="button">` +
      `<span class="g">${glyph}</span><span class="l">${esc(label)}</span></button>`).join("");
    return `<p class="sheet-title">All tabs</p><div class="more-grid">${tiles}</div>`;
  }

  // The recategorize bottom sheet: the transactions behind one "Spent by
  // category" row, as a checklist you can move into another category. Pure
  // function of (category, month label, the filtered spending txns) — the
  // move itself is app.js looping the edit-transaction verb over the checked
  // ids, so nothing here writes. Reclassifying only relabels: amounts,
  // splits, and the balance are untouched, which the copy states plainly.
  // The category input shares the app's #category-list datalist (existing
  // names) and accepts a brand-new one; a new name simply appears in the
  // breakdown once spend lands in it.
  function recatSheetHTML(category, monthLabel, txns) {
    const rows = (txns || []).map((t) => `
      <label class="recat-row">
        <input type="checkbox" class="recat-check" data-recat-id="${t.id}" checked>
        <span class="ic">${catEmoji(t.category)}</span>
        <span class="grow">
          <span class="title">${esc(t.description)}</span>
          <span class="sub">${esc(shortDate((t.date || "").slice(0, 10)))}</span>
        </span>
        <span class="amt amount">${fmt(t.amount)}</span>
      </label>`).join("");
    const body = txns && txns.length
      ? `<label class="recat-all">
           <input type="checkbox" id="recat-select-all" checked>
           <span>Select all ${txns.length}</span>
         </label>
         <div class="recat-list">${rows}</div>
         <label class="lbl">Move selected to</label>
         <input id="recat-category" list="category-list" autocomplete="off"
                placeholder="New or existing category…"
                aria-label="Move selected transactions to this category">
         <div class="dlg-actions">
           <button class="btn ghost" type="button" id="recat-cancel">Cancel</button>
           <span class="spacer"></span>
           <button class="btn primary" type="button" id="recat-move" disabled>Move</button>
         </div>
         <p class="recat-note">Reclassifying only relabels — amounts, splits, and who owes whom don't change.</p>
         <details class="recat-danger">
           <summary>Delete “${esc(category)}” everywhere…</summary>
           <p class="recat-note">Moves every “${esc(category)}” transaction from <b>every month</b> — plus its budget and any bill or pantry references — into the category typed above. Then “${esc(category)}” is gone. Nothing is deleted from history; no amount or balance changes.</p>
           <button class="btn danger small" type="button" id="recat-delete-cat" disabled>Move everything &amp; delete</button>
         </details>`
      : `<p class="empty">No spending tagged “${esc(category)}” in ${esc(monthLabel)}.</p>
         <div class="dlg-actions"><span class="spacer"></span>
           <button class="btn ghost" type="button" id="recat-cancel">Close</button></div>`;
    return `<p class="sheet-title">Recategorize · ${esc(category)} · ${esc(monthLabel)}</p>${body}`;
  }

  // ---- receipt scan (INVENTORY-DESIGN, receipt-scan amendment) ----
  // The review sheet: what the reader saw on the receipt, each line with a
  // pre-picked choice (restock an item, add a new staple, or skip) that the
  // person can change before anything is saved. Pure: (draft) → markup.
  const RECEIPT_SOURCE_LABEL = {
    remembered: "Remembered", guess: "Best guess", name: "Matched by name",
    new: "New", "not an item": "Not an item",
  };

  function receiptCheckText(draft) {
    const c = (draft && draft.check) || {};
    const total = draft && draft.total;
    if (!total) return "No total was read from the receipt.";
    if (c.missing_prices > 0)
      return `${c.missing_prices} line${c.missing_prices === 1 ? "" : "s"} had no readable price, so the total can't be checked.`;
    if (c.adds_up) return `The lines add up to the total, ${total.display}.`;
    return `The lines come to ${c.expected ? c.expected.display : "?"}, but the receipt says ${total.display}. A line may be missing or misread.`;
  }

  function receiptTallyText(counts) {
    const parts = [];
    if (counts.item) parts.push(`${counts.item} restocked`);
    if (counts.new) parts.push(`${counts.new} new`);
    if (counts.skip) parts.push(`${counts.skip} skipped`);
    return parts.length ? parts.join(" · ") : "Nothing to save";
  }

  function receiptSavedText(result) {
    const r = result || {};
    const n = (a) => (a || []).length;
    const parts = [];
    if (n(r.restocked)) parts.push(`restocked ${n(r.restocked)}`);
    if (n(r.added)) parts.push(`added ${n(r.added)} new`);
    if (r.skipped) parts.push(`skipped ${r.skipped}`);
    const store = r.receipt && r.receipt.store ? ` from ${r.receipt.store}` : "";
    return parts.length
      ? `Saved the receipt${store}: ${parts.join(", ")}.`
      : `Saved the receipt${store}.`;
  }

  function receiptLineSelectHTML(i, s, items) {
    const opt = (value, label, selected) =>
      `<option value="${esc(value)}"${selected ? " selected" : ""}>${esc(label)}</option>`;
    const picked = s.action === "item" ? `item:${s.item_id}` : s.action;
    return `<select class="rcpt-action" data-rcpt-action="${i}" aria-label="What this line is">
      ${opt("skip", "Skip (not a pantry item)", picked === "skip")}
      ${opt("new", "Add as a new staple", picked === "new")}
      ${items.length ? `<optgroup label="Restock">${items.map((it) =>
        opt(`item:${it.id}`, it.name + (it.status && it.status !== "stocked" ? ` (${it.status})` : ""),
            picked === `item:${it.id}`)).join("")}</optgroup>` : ""}
    </select>`;
  }

  function receiptReviewHTML(draft) {
    const d = draft || {};
    const items = d.items || [];
    const lines = d.lines || [];
    const charges = d.charges || [];
    const strong = charges.length && charges[0].exact_total && charges[0].store_match
      ? charges[0].txn_id : null;
    const chargeHTML = charges.length ? `
      <p class="lbl">Is this one of these bank charges? <span class="rcpt-hint">(optional)</span></p>
      <div class="rcpt-charges">
        ${charges.map((c) => `<label class="rcpt-charge">
          <input type="radio" name="rcpt-txn" value="${c.txn_id}"${c.txn_id === strong ? " checked" : ""}>
          <span class="grow"><span class="title">${esc(c.description)}</span>
            <span class="sub">${esc(shortDate(c.txn_date))}${c.exact_total ? " · same total" : ""}</span></span>
          <span class="amt amount">${esc(c.amount.display)}</span>
        </label>`).join("")}
        <label class="rcpt-charge"><input type="radio" name="rcpt-txn" value=""${strong ? "" : " checked"}>
          <span class="grow"><span class="title">None of these</span></span></label>
      </div>` : "";
    const rows = lines.map((l, i) => {
      const s = l.suggestion || { action: "skip" };
      const qty = l.quantity && l.quantity > 1 ? `${l.quantity} × ` : "";
      const price = l.price ? esc(l.price.display) : "—";
      const newName = s.action === "new" ? (s.name || l.name || "") : (l.name || "");
      return `<div class="rcpt-line" data-rcpt-line="${i}">
        <div class="rcpt-top">
          <span class="rcpt-raw">${esc(l.raw_text)}</span>
          <span class="amt amount">${qty}${price}</span>
        </div>
        ${receiptLineSelectHTML(i, s, items)}
        <input class="rcpt-name" data-rcpt-name="${i}" maxlength="100"
               value="${esc(newName)}" placeholder="Name for the new staple"
               aria-label="Name for the new staple"${s.action === "new" ? "" : " hidden"}>
        <span class="rcpt-why">${esc(RECEIPT_SOURCE_LABEL[s.source] || "")}</span>
      </div>`;
    }).join("");
    return `<p class="sheet-title">Check the receipt</p>
      <div class="row2">
        <label>Store
          <input id="rcpt-store" list="rcpt-stores" maxlength="60" autocomplete="off"
                 value="${esc(d.store || "")}" required></label>
        <label>Date <input id="rcpt-date" type="date" value="${esc(d.purchased_on || "")}"></label>
      </div>
      <datalist id="rcpt-stores">${(d.stores || []).map((n) =>
        `<option value="${esc(n)}"></option>`).join("")}</datalist>
      <p class="rcpt-check${d.check && d.check.adds_up ? " ok" : ""}">${esc(receiptCheckText(d))}</p>
      ${chargeHTML}
      <p class="lbl">${lines.length} line${lines.length === 1 ? "" : "s"}</p>
      <div class="rcpt-lines">${rows}</div>
      <div class="dlg-actions">
        <button class="btn ghost" type="button" id="rcpt-cancel">Cancel</button>
        <span class="spacer"></span>
        <button class="btn primary" type="button" id="rcpt-save">Save</button>
      </div>
      <p class="rcpt-tally" id="rcpt-tally"></p>
      <p class="recat-note">Saving only updates the pantry. No transaction, balance or split changes. The photo isn't kept.</p>`;
  }

  // ---- state-injected row renderers ----
  // These two were the last presentation fns stuck in app.js because they read
  // household state — which member paid, their palette color. Extracted here
  // per the CLAUDE.md testability note by DEPENDENCY-INJECTING `users` rather
  // than reaching for a global: pass the members array in and they're pure
  // again (same (row, users) in, same string out), so test_render.js covers
  // them headless. app.js keeps a thin wrapper that supplies state.users.
  function userById(users, id) {
    return (users || []).find((u) => u.id === id) || { display_name: "?" };
  }
  function userColor(users, id) {
    // First member gets palette slot 1, everyone else slot 2 — the same
    // 2-swatch palette the avatars use, reused for the payer dot. Not a
    // member-count assumption: identical to the deployed behavior.
    const idx = (users || []).findIndex((u) => u.id === id);
    return idx === 0 ? "var(--p1)" : "var(--p2)";
  }

  // The Garden hero: the who-owes-who number as the emotional centerpiece.
  // The landing page's "who owes whom" card, told from the viewer's side when
  // meId is given ("Charlee owes you", "You owe Charlee"). `last` is the newest
  // settle-up from /api/settle/history (optional), so the line can say since
  // when. Two ways in: Settle up (money moved) and Already even? (nothing
  // moved, the number was just wrong), both opening the settle dialog.
  function beamHTML(bal, meId, last) {
    const sinceText = last
      ? (last.method === "already_even" ? "since you marked even on " : "since you settled up on ")
        + shortDate((last.date || "").slice(0, 10))
      : "";
    let who;
    if (bal.settled) {
      who = `<p class="bh-who">All settled up</p>
         <p class="bh-sub">${last
           ? esc((last.method === "already_even" ? "You marked even on " : "You last settled up on ")
               + shortDate((last.date || "").slice(0, 10)))
           : "No one owes anything on shared expenses"}</p>`;
    } else {
      const owesMe = meId != null && bal.owed && bal.owed.id === meId;
      const iOwe = meId != null && bal.owes && bal.owes.id === meId;
      const line = owesMe ? `${esc(bal.owes.name)} owes you`
        : iOwe ? `You owe ${esc(bal.owed.name)}`
        : `${esc(bal.owes.name)} owes ${esc(bal.owed.name)}`;
      who = `<p class="bh-who">${line} <b>${fmt(bal.amount)}</b></p>
         <p class="bh-sub">${sinceText ? `on shared expenses ${esc(sinceText)}` : "across all shared expenses"}</p>`;
    }
    const buttons = bal.settled
      ? ""
      : `<div class="bh-actions">
           <button class="bh-settle" id="btn-settle" type="button">Settle up</button>
           <button class="bh-even" id="btn-settle-even" type="button">Already even?</button>
         </div>`;
    return `
      <div class="balance-hero">
        <p class="bh-eyebrow">Between you two</p>
        ${who}
        ${buttons}
      </div>`;
  }

  // The settle dialog's "last settle-up" line with its Undo: only the newest
  // settlement is offered (undoing it = deleting that row, which reopens what
  // it covered). Empty string when there's no history.
  function settleLastHTML(history) {
    const last = (history || []).find((h) => h.is_latest);
    if (!last) return "";
    const how = last.method === "already_even" ? "marked even, no money moved"
      : `${esc(last.paid_by ? last.paid_by.name : "?")} paid ${esc(last.owed ? last.owed.name : "?")} ${esc(last.amount.display)}`;
    const note = last.note ? ` · ${esc(last.note)}` : "";
    return `<p class="settle-last">Last settle-up ${esc(shortDate((last.date || "").slice(0, 10)))}: ${how}${note}
      <button class="btn small ghost" type="button" data-settle-undo="${esc(String(last.transaction_id))}">Undo</button></p>`;
  }

  // The "Whose accounts?" sheet: every synced bank account with a picker for
  // whose it is. Pure function of the /api/accounts payload + the household
  // (users) + the viewer. Picking an owner only changes who NEW charges are
  // credited to; the copy says so, and says how many past charges from that
  // account still show someone else (they're fixed one at a time from
  // Activity, or in bulk on the Pi).
  function accountsSheetHTML(accounts, users, meId) {
    const list = accounts || [];
    const nameOf = (id) => (users || []).find((u) => u.id === id);
    const rows = list.map((a) => {
      const aid = esc(a.account_id);
      const picks = (users || []).map((u, idx) => {
        const on = a.owner && a.owner.id === u.id;
        const label = u.id === meId ? "Mine" : esc(u.display_name);
        return `<button type="button" class="${on ? "on" : ""}" style="--pcolor:${idx === 0 ? "var(--p1)" : "var(--p2)"}"
                  data-acct-owner="${aid}" data-member="${u.id}" aria-pressed="${on ? "true" : "false"}">
                  <span class="dot"></span>${label}</button>`;
      }).join("") +
        `<button type="button" class="${a.joint ? "on" : ""}" style="--pcolor:var(--brass-dim)"
                  data-acct-owner="${aid}" data-member="joint" aria-pressed="${a.joint ? "true" : "false"}">
                  <span class="dot"></span>Joint</button>`;
      const credited = (a.by_payer || []).map((p) => `${esc(p.name)} ${p.count}`).join(" · ");
      let note;
      if (a.joint) {
        note = "Joint: its charges count as household spending and don't change who owes whom." +
          (a.mismatched ? ` ${a.mismatched} earlier charge${a.mismatched === 1 ? " is" : "s are"} still split the old way` +
            (a.mismatched_open !== a.mismatched ? ` (${a.mismatched_open} not settled yet)` : "") +
            ": fix them all at once on the Pi." : "");
      } else if (!a.owner) {
        note = `Not set yet, so its charges are credited to ${esc((nameOf((a.by_payer[0] || {}).id) || {}).display_name || "the default person")}.`;
      } else if (a.mismatched) {
        const owner = esc(a.owner.name);
        note = `New charges count as ${owner}'s. ${a.mismatched} earlier charge${a.mismatched === 1 ? "" : "s"} from it still show someone else` +
          (a.mismatched_open !== a.mismatched ? ` (${a.mismatched_open} not settled yet)` : "") +
          `: tap one in Activity to fix it, or have them fixed all at once on the Pi.`;
      } else {
        note = `All its charges count as ${esc(a.owner.name)}'s.`;
      }
      // How NEW charges from it start (#022): the owner's own spending unless
      // someone turns "Shared" on. A joint account has no choice to make.
      let startSeg = "";
      if (!a.joint) {
        const own = a.owner
          ? (a.owner.id === meId ? "Mine" : `${esc(a.owner.name)}'s`) : "Own";
        const opt = (on, val, label) =>
          `<button type="button" class="${on ? "on" : ""}" style="--pcolor:var(--brass-dim)"
                  data-acct-shared="${aid}" data-shared="${val}" aria-pressed="${on ? "true" : "false"}">
                  <span class="dot"></span>${label}</button>`;
        startSeg = `<p class="settle-sub acct-note">New charges start as:</p>
        <div class="seg acct-seg">${opt(!a.shared_default, "0", own)}${opt(!!a.shared_default, "1", "Shared 50/50")}</div>`;
      }
      const clear = (a.owner || a.joint)
        ? `<button type="button" class="btn small ghost" data-acct-owner="${aid}" data-member="">Not sure</button>` : "";
      return `<li class="acct">
        <div class="title">${esc(a.label)}</div>
        <div class="sub">${a.charges} charge${a.charges === 1 ? "" : "s"}${a.sample ? ` · latest: ${esc(a.sample)}` : ""}${credited ? ` · credited ${credited}` : ""}</div>
        <div class="seg acct-seg">${picks}</div>
        <p class="settle-sub acct-note">${note} ${clear}</p>
        ${startSeg}
      </li>`;
    }).join("");
    const body = list.length
      ? `<ul class="list acct-list">${rows}</ul>`
      : `<p class="empty">No bank accounts synced yet.</p>`;
    return `<p class="sheet-title">Whose accounts?</p>
      <p class="settle-sub">Say whose each bank account is, and Ledger credits that person for its charges and deposits from now on. Pick Joint for an account you share. New charges start as that person's own spending; tap one in Activity to make it shared, and Ledger remembers that merchant next time. Card payments, Venmo and fees never start shared. Nothing already in Ledger changes.</p>
      ${body}
      <div class="dlg-actions"><span class="spacer"></span>
        <button class="btn primary" type="button" id="acct-done">Done</button></div>`;
  }

  // One activity/recent row. `users` is injected (the household members) so the
  // payer name + color stay data-driven without a global.
  function txnRow(t, users) {
    const payer = userById(users, t.paid_by);
    // A transfer between the household's own accounts is neither income nor
    // spend — render it neutrally (a grey chip, no +/− coloring) so it reads as
    // "money moved, not earned or spent." Tapping still opens its dialog.
    if (t.is_transfer) {
      const src = t.source === "manual" ? "" : ` · ${esc(t.source)}`;
      const sign = t.direction === "in" ? "+" : "−";
      return `
      <li class="tap" data-txn="${t.id}">
        <span class="ic">🔁</span>
        <div class="grow">
          <div class="title">${esc(t.description)}</div>
          <div class="sub">
            <span class="dot" style="--pcolor:${userColor(users, t.paid_by)}"></span>${esc(payer.display_name)}
            · transfer${src} <span class="badge">transfer</span>
          </div>
        </div>
        <div style="text-align:right">
          <div class="amt amount transfer-amt">${sign}${fmt(t.amount)}</div>
          <div class="sub">${t.date.slice(5)}</div>
        </div>
      </li>`;
    }
    // A settle-up (or a "marked even") is a record between you two, not
    // spending: a handshake row that says what it was. Tapping offers Undo.
    if (t.source === "settlement") {
      return `
      <li class="tap" data-txn="${t.id}">
        <span class="ic">🤝</span>
        <div class="grow">
          <div class="title">${esc(t.description)}</div>
          <div class="sub">settle-up · tap to undo</div>
        </div>
        <div style="text-align:right">
          <div class="amt amount transfer-amt">${fmt(t.amount)}</div>
          <div class="sub">${t.date.slice(5)}</div>
        </div>
      </li>`;
    }
    // direction is absent on the dashboard's "recent" rows (they come from
    // the frozen txn_to_json), so treat missing as an outflow — those keep
    // their existing spend styling untouched.
    if (t.direction === "in") {
      const src = t.source === "manual" ? "" : ` · ${esc(t.source)}`;
      const chip = t.income_type === "unclassified"
        ? `<span class="badge untagged">tag</span>`
        : `<span class="badge income">${esc(t.income_type)}</span>`;
      return `
      <li class="tap" data-txn="${t.id}">
        <span class="ic in">💵</span>
        <div class="grow">
          <div class="title">${esc(t.description)}</div>
          <div class="sub">
            <span class="dot" style="--pcolor:${userColor(users, t.paid_by)}"></span>${esc(payer.display_name)}
            · money in${src} ${chip}
          </div>
        </div>
        <div style="text-align:right">
          <div class="amt amount income-in">+${fmt(t.amount)}</div>
          <div class="sub">${t.date.slice(5)}</div>
        </div>
      </li>`;
    }
    // A charge from a joint account (migration #021) is both of yours: no one
    // fronted it, so name the account, not a payer.
    const shared = t.joint ? "joint account"
      : t.is_shared
      ? t.payer_share_pct === 50 ? "shared 50/50" : `shared · payer ${t.payer_share_pct}%`
      : "personal";
    const src = t.source === "manual" ? "" :
      ` · <span class="badge">${esc(t.source)}</span>`;
    const who = t.joint
      ? `<span class="dot" style="--pcolor:var(--brass-dim)"></span>Joint`
      : `<span class="dot" style="--pcolor:${userColor(users, t.paid_by)}"></span>${esc(payer.display_name)}`;
    return `
      <li class="tap" data-txn="${t.id}">
        <span class="ic">${catEmoji(t.category)}</span>
        <div class="grow">
          <div class="title">${esc(t.description)}</div>
          <div class="sub">
            ${who}
            · ${esc(t.category)} · ${shared}${src}
          </div>
        </div>
        <div style="text-align:right">
          <div class="amt amount">${fmt(t.amount)}</div>
          <div class="sub">${t.date.slice(5)}</div>
        </div>
      </li>`;
  }

  // The Calendar tab's agenda: this month's bills laid out by due-date, each
  // showing paid / due / overdue, with today highlighted. It reads the very
  // same /api/bills rows the manage-list below uses — it only reorganizes them
  // by date, so the two views can never disagree. Pure and CLOCK-FREE: todayISO
  // and monthISO are injected (same convention as the calendar_events
  // derivation taking as_of), so it's headless-testable.
  //   - each bill's due_day is clamped into the month (due_day 31 -> the
  //     month's real last day; mirrors derivations._clamped_due_date), so
  //     Feb/short months never render a nonexistent date;
  //   - rows sort by clamped date then name, independent of caller order;
  //   - unpaid + due-date-already-past reads "overdue", else "due".
  // NO money is summed here (bill amounts arrive as dollars-as-floats at the
  // JSON edge): the summary is a COUNT, honoring the integer-cents invariant.
  // A "$ still due" figure would have to come from the server's
  // cash_flow_forecast, never JS addition.
  // `details` (optional, migration #017) maps bill id -> the
  // /api/bills/pay-details row: an autopay bill says so, a bill with a pay link
  // gets "Pay at <host>" opening that page. The link is server-validated https;
  // it's re-checked and esc()-ed here anyway (defense in depth).
  function payDetailHTML(d) {
    if (!d) return "";
    const parts = [];
    if (d.autopay) parts.push(`<span class="cal-autopay">autopay</span>`);
    if (d.pay_url && /^https:\/\//i.test(d.pay_url))
      parts.push(`<a class="cal-pay" href="${esc(d.pay_url)}" target="_blank" ` +
        `rel="noopener noreferrer">Pay at ${esc(d.pay_host || d.pay_url)}</a>`);
    return parts.join(" · ");
  }

  // The Mark paid dialog's "Paid from the bank? Pick the charge" list. Pure:
  // app.js fetches /api/bills/<id>/link-options and passes the rows. Linking an
  // imported charge records the payment WITHOUT logging a second transaction —
  // the whole point (rent counted once). Descriptions are bank text: esc() them.
  // A null list (still loading / fetch failed) renders nothing.
  function payLinkOptionsHTML(options) {
    if (!options) return "";
    if (!options.length)
      return `<p class="sub pay-link-none">No unlinked bank charges near this bill's due date.</p>`;
    const rows = options.map((o) => {
      const exact = o.amount_diff && o.amount_diff.cents === 0;
      return `
        <li>
          <div class="grow">
            <div class="title">${esc(o.description)}</div>
            <div class="sub">${esc(shortDate(o.date))} · ${esc(o.category || "")}${exact ? " · exact amount" : ""}</div>
          </div>
          <span class="amt amount">${esc(o.amount.display)}</span>
          <button class="btn small" type="button" data-link-txn="${Number(o.txn_id)}">Link</button>
        </li>`;
    }).join("");
    return `
      <p class="lbl">Paid from the bank? Pick the charge</p>
      <p class="sub pay-link-why">Linking it marks the bill paid without logging it twice.</p>
      <ul class="list pay-link-list">${rows}</ul>`;
  }

  function looksPaidChipHTML(b, c) {
    if (!c) return "";
    return `<button class="btn small ghost cal-looks-paid" type="button" ` +
      `data-looks-paid="${Number(b.id)}">Looks paid: ${esc(shortDate(c.date))}, ` +
      `${esc(c.amount.display)}. Link it?</button>`;
  }

  // `actuals` (optional): bill id -> the /api/analytics/bill-variance row, so a
  // paid bill shows what was actually paid (a utility that varies) and, when it
  // differs, the usual amount beside it. Absent -> the bill's usual amount, as
  // before. Display strings come from the server; no money math here.
  // `candidates` (optional): bill id -> the /api/bills/candidates row, the
  // synced charge that looks like it paid an unpaid bill. Renders a one-tap
  // "Looks paid … Link it?" chip; app.js confirms, then links. Never auto-links.
  //
  // `open` (optional): whether the agenda's drop-down starts open. The agenda
  // is a native <details> whose summary carries the paid/overdue counts, so a
  // closed one still says where the month stands; app.js remembers the choice.
  function calendarAgendaHTML(bills, todayISO, monthISO, details, actuals, candidates, open) {
    if (!bills || !bills.length)
      return `<div class="card cal-agenda"><p class="empty">No bills this month.</p></div>`;
    const [y, mo] = monthISO.split("-").map(Number);
    const lastDay = new Date(y, mo, 0).getDate();   // day 0 of next month = this month's last
    const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const dated = bills.map((b) => {
      const day = Math.min(b.due_day, lastDay);
      const dISO = `${monthISO}-${String(day).padStart(2, "0")}`;
      return { b, day, dISO, wd: WD[new Date(y, mo - 1, day).getDay()] };
    }).sort((p, q) => p.day - q.day || String(p.b.name).localeCompare(String(q.b.name)));
    const rows = dated.map(({ b, day, dISO, wd }) => {
      const paid = b.paid_this_period;
      const overdue = !paid && dISO < todayISO;
      const state = paid ? "paid" : overdue ? "overdue" : "due";
      const today = dISO === todayISO ? " cal-today" : "";
      const pay = payDetailHTML(details && details[b.id]);
      const act = paid && actuals && actuals[b.id] && actuals[b.id].actual;
      const usual = act && actuals[b.id].defined;
      const differs = act && usual && act.cents !== usual.cents;
      return `
        <li class="cal-row${today}">
          <span class="cal-day"><b>${day}</b><span>${wd}</span></span>
          <div class="grow">
            <div class="title">${esc(b.name)}</div>
            <div class="sub">${esc(b.category || "")}</div>
            ${differs ? `<div class="sub cal-usual">usual ${esc(usual.display)}</div>` : ""}
            ${pay ? `<div class="sub cal-paywhere">${pay}</div>` : ""}
            ${looksPaidChipHTML(b, !paid && candidates && candidates[b.id])}
          </div>
          <span class="amt amount">${act ? esc(act.display) : fmt(b.amount)}</span>
          <span class="badge ${state}">${state}</span>
        </li>`;
    });
    const paidCount = bills.filter((b) => b.paid_this_period).length;
    const autoCount = details
      ? bills.filter((b) => details[b.id] && details[b.id].autopay).length : 0;
    const sum = (paidCount === bills.length
      ? `All ${bills.length} paid 🎉`
      : `${paidCount} of ${bills.length} paid`)
      + (autoCount ? ` · ${autoCount} on autopay` : "");
    const overdueCount = dated.filter(({ b, dISO }) =>
      !b.paid_this_period && dISO < todayISO).length;
    const late = overdueCount
      ? `<span class="cal-fold-late">${overdueCount} overdue</span>` : "";
    return `
      <details class="card cal-agenda cal-fold" data-fold="agenda"${open ? " open" : ""}>
        <summary class="cal-fold-h">
          <span class="cal-fold-t">This month</span>
          <span class="cal-sum">${sum}</span>${late}
        </summary>
        <ul class="list">${rows.join("")}</ul>
      </details>`;
  }

  // The Calendar tab's "Your bills" manage list as a drop-down: the summary
  // names the list and counts it (and how many are still unpaid), so a closed
  // one still reads. The rows inside are billRowHTML, the same [data-bill-*]
  // surface wireMain has always wired. `open` is app.js's remembered choice.
  // Counts only, no money math.
  function billsManageHTML(bills, open) {
    if (!bills || !bills.length)
      return `<p class="eyebrow cal-manage-head">Your bills</p>
    <div class="card"><p class="empty">No recurring bills yet.</p></div>`;
    const unpaid = bills.filter((b) => !b.paid_this_period).length;
    const meta = unpaid ? `${unpaid} unpaid` : "all paid";
    return `
      <details class="card cal-manage cal-fold" data-fold="manage"${open ? " open" : ""}>
        <summary class="cal-fold-h">
          <span class="cal-fold-t">Your bills</span>
          <span class="group-count">${bills.length}</span>
          <span class="cal-sum">${meta}</span>
        </summary>
        <ul class="list">${bills.map(billRowHTML).join("")}</ul>
      </details>`;
  }

  // The Calendar tab's month grid: a Sun–Sat wall calendar of one month with
  // every active bill pinned to its due day (due_day clamped to the month's
  // last day, same rule as the agenda). Pure: app.js fetches /api/bills for
  // `monthISO` (the route takes ?period=, so paid state is that month's own)
  // and passes the rows. Presentation only — no money math: a cell shows the
  // bill's amount rounded to whole dollars for space, the day detail shows it
  // exact via fmt(). State per bill: paid (green), overdue (only this month,
  // past its date, unpaid), due (today or later), or "open" for an unpaid bill
  // in an earlier month — those predate the bills being tracked as often as
  // not, so they are not painted red. `selectedDay` (optional) opens a detail
  // list of that day's bills under the grid.
  function billsMonthGridHTML(bills, monthISO, todayISO, selectedDay) {
    const [y, mo] = monthISO.split("-").map(Number);
    const lastDay = new Date(y, mo, 0).getDate();
    const lead = new Date(y, mo - 1, 1).getDay();       // 0 = Sunday
    const thisMonth = todayISO.slice(0, 7);
    const byDay = {};
    (bills || []).forEach((b) => {
      const day = Math.min(b.due_day, lastDay);
      (byDay[day] = byDay[day] || []).push(b);
    });
    Object.values(byDay).forEach((list) =>
      list.sort((p, q) => String(p.name).localeCompare(String(q.name))));
    const stateOf = (b, dISO) => {
      if (b.paid_this_period) return "paid";
      if (monthISO < thisMonth) return "open";
      if (monthISO === thisMonth && dISO < todayISO) return "overdue";
      return "due";
    };
    const whole = (n) => "$" + Math.round(Math.abs(Number(n))).toLocaleString("en-US");
    const WD = ["S", "M", "T", "W", "T", "F", "S"];
    const cells = [];
    for (let i = 0; i < lead; i++) cells.push(`<div class="mg-cell mg-pad" aria-hidden="true"></div>`);
    for (let day = 1; day <= lastDay; day++) {
      const dISO = `${monthISO}-${String(day).padStart(2, "0")}`;
      const list = byDay[day] || [];
      const cls = "mg-cell" + (dISO === todayISO ? " mg-today" : "")
        + (list.length ? " mg-has" : "") + (selectedDay === day ? " mg-sel" : "");
      if (!list.length) {
        cells.push(`<div class="${cls}"><span class="mg-num">${day}</span></div>`);
        continue;
      }
      const pills = list.slice(0, 2).map((b) =>
        `<span class="mg-pill ${stateOf(b, dISO)}">${whole(b.amount)}</span>`).join("");
      const more = list.length > 2 ? `<span class="mg-more">+${list.length - 2}</span>` : "";
      const label = `${monthName(monthISO).split(" ")[0]} ${day}: ` +
        list.map((b) => `${b.name} ${fmt(b.amount)} ${stateOf(b, dISO)}`).join(", ");
      cells.push(`<button type="button" class="${cls}" data-cal-day="${day}" ` +
        `aria-label="${esc(label)}"><span class="mg-num">${day}</span>${pills}${more}</button>`);
    }
    let detail = "";
    const sel = selectedDay && byDay[selectedDay];
    if (sel) {
      const dISO = `${monthISO}-${String(selectedDay).padStart(2, "0")}`;
      const when = new Date(y, mo - 1, selectedDay).toLocaleDateString(
        "en-US", { weekday: "long", month: "long", day: "numeric" });
      detail = `
        <div class="mg-detail">
          <p class="lbl">${esc(when)}</p>
          <ul class="list">${sel.map((b) => {
            const st = stateOf(b, dISO);
            return `
            <li>
              <span class="ic">${catEmoji(b.category || b.name)}</span>
              <div class="grow"><div class="title">${esc(b.name)}</div>
                <div class="sub">${esc(b.category || "")}</div></div>
              <span class="amt amount">${fmt(b.amount)}</span>
              <span class="badge ${st === "open" ? "" : st}">${st === "open" ? "not marked" : st}</span>
            </li>`;
          }).join("")}</ul>
        </div>`;
    }
    const empty = !(bills && bills.length)
      ? `<p class="empty">No recurring bills yet.</p>` : "";
    return `
      <div class="card mg">
        <div class="mg-head">
          <button type="button" class="btn small ghost" data-cal-nav="-1" aria-label="Previous month">‹</button>
          <p class="mg-title">${esc(monthName(monthISO))}</p>
          <button type="button" class="btn small ghost" data-cal-nav="1" aria-label="Next month">›</button>
        </div>
        <div class="mg-grid">
          ${WD.map((w) => `<div class="mg-wd" aria-hidden="true">${w}</div>`).join("")}
          ${cells.join("")}
        </div>
        ${empty}${detail}
        <p class="mg-key"><span class="mg-pill paid">paid</span><span class="mg-pill due">due</span><span class="mg-pill overdue">overdue</span>${monthISO !== thisMonth ? `<button type="button" class="linkish" data-cal-nav="0">Back to this month</button>` : ""}</p>
      </div>`;
  }

  // The Home "Pending approvals" card: two-phase changes an assistant PROPOSED
  // that a person must approve (MIRAGE F-1 — an automation proposes, a human
  // confirms). Pure: app.js fetches /api/actions/pending and passes the rows;
  // empty -> "" so the card only shows when something is waiting. Each summary
  // carries bank/user text, so esc() it; the token rides in a data attr for the
  // Approve handler (POST /api/actions/confirm under the person's session).
  function pendingApprovalsHTML(items) {
    if (!items || !items.length) return "";
    const one = items.length === 1;
    const rows = items.map((a) => `
        <li>
          <div class="grow">
            <div class="title">${esc(a.summary)}</div>
            <div class="sub">${esc(a.detail)} · proposed ${esc(a.proposed_by)}</div>
          </div>
          <button class="btn small" data-approve="${esc(a.token)}">Approve</button>
        </li>`).join("");
    return `
      <div class="card approvals">
        <p class="eyebrow">Pending approvals</p>
        <p class="approvals-sub">An assistant proposed ${one ? "this change" : "these changes"} —
          approve to apply, or ignore to let ${one ? "it" : "them"} expire.</p>
        <ul class="list">${rows}</ul>
      </div>`;
  }

  // One Bills-tab row. Pure: paid_this_period picks the "paid" badge + Undo vs
  // the Mark-paid button; the icon falls back to the bill name when the bill
  // carries no category. A one-time bill shows its date, and a recurring bill
  // that hasn't started yet (the only other row with a due_date here) says when
  // it does. The section-head + empty state stay in app.js, as with
  // txnRow — this is just the row.
  function billRowHTML(b) {
    const action = b.paid_this_period
      ? `<span class="badge paid">paid</span>
               <button class="btn small ghost" data-bill-unpay="${b.id}">Undo</button>`
      : `<button class="btn small" data-bill-pay="${b.id}">Mark paid</button>`;
    return `
        <li>
          <span class="ic">${catEmoji(b.category || b.name)}</span>
          <div class="grow tap" data-bill-edit="${b.id}">
            <div class="title">${esc(b.name)}</div>
            <div class="sub">${esc(b.category)} · ${b.one_time
              ? `due ${shortDate(b.due_date)} · one-time`
              : b.due_date ? `starts ${shortDate(b.due_date)}`
              : `due the ${ord(b.due_day)}`}</div>
          </div>
          <span class="amt amount">${fmt(b.amount)}</span>
          ${action}
        </li>`;
  }

  // Home's "Coming up" card body: the month's unpaid bills, each with a × that
  // deletes the bill. Rows are /api/bills/upcoming's, already in due-date order.
  // Pure and clock-free: todayISO is injected. An overdue badge carries its date
  // ("overdue · Dec 23"); a bill due this month reads "due the 22nd", one due in
  // another month spells the date out.
  // The status badge sits under the name, not beside it, so on a phone the name
  // next to the × stays readable. app.js asks with billDeletePrompt first.
  function comingUpHTML(bills, todayISO) {
    const when = (iso) => {      // add the year once "Jan 5" could mean two of them
      const [y, m] = iso.split("-").map(Number), [ty, tm] = todayISO.split("-").map(Number);
      return shortDate(iso) + (Math.abs((y - ty) * 12 + m - tm) >= 11 ? `, ${y}` : "");
    };
    if (!bills.length) return `<p class="empty">All bills paid this month 🎉</p>`;
    return `<ul class="list">${bills.map((b) => {
      const late = b.due_date < todayISO;
      const due = late ? "" : b.due_date.slice(0, 7) === todayISO.slice(0, 7)
        ? `due the ${ord(b.due_day)}` : `due ${when(b.due_date)}`;
      return `
        <li>
          <span class="ic">${catEmoji(b.category || b.name)}</span>
          <div class="grow">
            <div class="title">${esc(b.name)}</div>
            <div class="sub"><span class="badge ${late ? "overdue" : "due"}">${late ? `overdue · ${when(b.due_date)}` : "upcoming"}</span>${due && ` ${due}`}</div>
          </div>
          <span class="amt amount">${fmt(b.amount)}</span>
          <button type="button" class="row-x" data-bill-delete="${Number(b.id)}"
                  aria-label="Delete ${esc(b.name)}">×</button>
        </li>`;
    }).join("")}</ul>`;
  }

  // Plain text for the delete dialog. A recurring bill is a monthly definition, so
  // deleting it from one month's list removes it from every month: say so before
  // the tap.
  function billDeletePrompt(bill) {
    if (bill.one_time)
      return `Delete ${bill.name}? It's a one-time bill, so nothing else changes. ` +
        "Past payments stay in Activity.";
    return `Delete ${bill.name}? It stops showing up every month, not just this one. ` +
      "Past payments stay in Activity.";
  }

  // The contribution log inside an expanded goal card: rows -> list, with an
  // empty state. Pure (esc/fmt); app.js fetches the rows on demand and passes
  // them in. A negative contribution (a withdrawal) shows a − sign.
  function contribLogHTML(rows) {
    const body = rows.length
      ? rows.map((c) => `
          <li>
            <div class="grow">
              <div class="title">${esc(c.by)}${c.note ? ` — <span class="sub">${esc(c.note)}</span>` : ""}</div>
              <div class="sub">${c.date}</div>
            </div>
            <span class="amt amount">${c.amount < 0 ? "−" : "+"}${fmt(Math.abs(c.amount))}</span>
          </li>`).join("")
      : `<li><div class="grow sub">No contributions yet.</div></li>`;
    return `<div class="contrib-log"><ul class="list">${body}</ul></div>`;
  }

  // One Goals-tab card. State is INJECTED so the fn stays pure/testable:
  //   paceEntry — the /api/analytics/goal-pace entry for this goal (or undefined),
  //   logOpen   — whether the contribution log is expanded (drives the toggle
  //               label AND whether logHTML is shown),
  //   logHTML   — the pre-rendered contribution log ("" when collapsed).
  // The what-if input appears only when a pace entry exists and the goal isn't
  // already complete. goalPaceLineHTML is render-local.
  function goalCardHTML(g, paceEntry, logOpen, logHTML) {
    const eta = g.target_date ? ` · by ${esc(g.target_date)}` : "";
    const whatif = paceEntry && paceEntry.status !== "complete" ? `
        <div class="goal-whatif">
          <input type="number" min="0" step="10" inputmode="decimal"
                 placeholder="What if $/mo…" data-goal-whatif="${g.id}"
                 aria-label="What-if monthly contribution for ${esc(g.name)}">
          <span class="goal-whatif-out" data-goal-whatif-out="${g.id}"></span>
        </div>` : "";
    return `
      <div class="card" data-goal-card="${g.id}">
        <div class="goal-head">
          <h3>🌱 ${esc(g.name)}</h3>
          <button class="btn small" data-goal-add="${g.id}">Add</button>
        </div>
        <div class="goal-bar"><i style="width:${g.progress * 100}%"></i></div>
        <div class="goal-meta">
          <span class="amount">${fmt(g.saved)} of ${fmt(g.target)}${eta}</span>
          <span>${Math.round(g.progress * 100)}%</span>
        </div>
        ${goalPaceLineHTML(paceEntry)}
        ${whatif}
        <div class="goal-meta" style="margin-top:10px">
          <button class="btn small ghost" data-goal-log="${g.id}">
            ${logOpen ? "Hide log" : "Show log"}</button>
          <button class="btn small ghost" data-goal-del="${g.id}">Delete</button>
        </div>
        ${logHTML}
      </div>`;
  }

  /* ===== Ask check-ins: the assistant starts the conversation (#019) =====
     The server decides WHICH check-ins exist (derivations.check_ins, plain
     rules, no model). Everything a person reads lives here: the opener the
     assistant "says", the quick replies, and a factual context line handed to
     the model only if they tap a reply that asks it something. Pure: same
     check-in + today in, same text out.

     A chip's `do` is one of:
       ask      — send `text` to the assistant (the only path that costs a call)
       nav      — open a tab (the Calendar, where a bill is paid or linked)
       item     — set a pantry item's status through the existing pantry route
       snooze   — quiet this check-in for `days` days
       dismiss  — quiet this check-in for good (the next instance still asks)
     Nothing here can pay, settle, link or edit money. */
  const CHECK_IN_KIND_LABELS = {
    bill_due: "bills coming due",
    bill_looks_paid: "bills that look paid",
    budget: "budgets",
    spend_spike: "spending jumps",
    unusual_charge: "unusual charges",
    restock_due: "pantry restocks",
    order_waiting: "orders on the way",
    approval_waiting: "approvals waiting on you",
    ops_health: "Ledger's health check",
  };

  const APPROVAL_KIND_TEXT = {
    create_rule: "A new auto-tagging rule",
    apply_rules: "A sweep that applies your rules to older deposits",
  };

  function checkInKindLabel(kind) {
    return CHECK_IN_KIND_LABELS[kind] || kind;
  }

  const disp = (m) => (m && m.display) || "";
  const lower = (s) => (s || "").toLowerCase();

  function checkInView(ci) {
    const k = ci.kind;
    if (k === "bill_due") {
      const when = ci.level === "overdue"
        ? `was due ${shortDate(ci.due_date)} and isn't marked paid yet`
        : ci.days === 0 ? "is due today"
        : `is due in ${ci.days} day${ci.days === 1 ? "" : "s"} (${shortDate(ci.due_date)})`;
      return {
        opener: `${ci.name} (${disp(ci.amount)}) ${when}. ` +
          (ci.level === "overdue" ? "Already paid it?" : "Want to get it handled?"),
        context: `Ledger check-in: the ${ci.name} bill, usually ${disp(ci.amount)}, ` +
          `${when}. It is not on autopay.`,
        chips: [
          { label: ci.level === "overdue" ? "Mark it paid in Calendar" : "Open Calendar",
            do: "nav", tab: "bills" },
          { label: "Remind me tomorrow", do: "snooze", days: 1 },
          { label: "What else is due?", do: "ask",
            text: "What other bills are still due this month?" },
        ],
      };
    }
    if (k === "bill_looks_paid") {
      return {
        opener: `A ${disp(ci.txn_amount)} charge on ${shortDate(ci.txn_date)} looks like ` +
          `it paid ${ci.name}. Link it in the Calendar so it isn't counted twice?`,
        context: `Ledger check-in: a ${disp(ci.txn_amount)} bank charge on ` +
          `${ci.txn_date} looks like it paid the ${ci.name} bill (${ci.reason}).`,
        chips: [
          { label: "Open Calendar", do: "nav", tab: "bills" },
          { label: "That's not it", do: "dismiss" },
        ],
      };
    }
    if (k === "budget") {
      const month = monthName(ci.period).split(" ")[0];
      const opener = ci.level === "over"
        ? `${ci.category} is over budget: ${disp(ci.actual)} of ${disp(ci.budgeted)} ` +
          `for ${month}.`
        : `${ci.category} is at ${ci.pct}% of its ${disp(ci.budgeted)} budget, with ` +
          `${disp(ci.remaining)} left for ${month}.`;
      return {
        opener: opener + " Want to look at where it went?",
        context: `Ledger check-in: ${opener}`,
        chips: [
          { label: "Where did it go?", do: "ask",
            text: `Where did our ${lower(ci.category)} money go this month?` },
          { label: "Got it", do: "dismiss" },
        ],
      };
    }
    if (k === "spend_spike") {
      const opener = `${ci.category} is at ${disp(ci.current)} this month, ` +
        `${ci.pct_over}% above the usual ${disp(ci.baseline)}.`;
      return {
        opener: opener + " Anything unexpected in there?",
        context: `Ledger check-in: ${opener}`,
        chips: [
          { label: "What drove it?", do: "ask",
            text: `What drove the jump in ${lower(ci.category)} spending this month?` },
          { label: "That's expected", do: "dismiss" },
        ],
      };
    }
    if (k === "unusual_charge") {
      const opener = `${ci.description} charged ${disp(ci.amount)} on ` +
        `${shortDate(ci.txn_date)}. It's usually about ${disp(ci.usual)}.`;
      return {
        opener: opener + " Does that look right?",
        context: `Ledger check-in: ${opener} (median of the last ${ci.prior_count} charges).`,
        chips: [
          { label: "Show recent charges", do: "ask",
            text: `Show me the recent charges from ${ci.description}.` },
          { label: "That's fine", do: "dismiss" },
        ],
      };
    }
    if (k === "restock_due") {
      const since = ci.interval_days + ci.days_late;
      const pace = ci.days_late >= 0
        ? `usually lasts about ${ci.interval_days} days, and it's been ${since}`
        : `usually lasts about ${ci.interval_days} days, so it's due in ${-ci.days_late}`;
      return {
        opener: `${ci.name} ${pace}. Running low?`,
        context: `Ledger check-in: the pantry staple ${ci.name} ${pace} ` +
          `(cadence from ${ci.interval_source === "manual" ? "the interval they set" :
            ci.interval_source === "status" ? "their past restocks" : "past purchases"}).`,
        chips: [
          { label: "Yes, add to the list", do: "item", item_id: ci.item_id, status: "low" },
          { label: "Still have plenty", do: "snooze", days: 7 },
          { label: "How often do we buy it?", do: "ask",
            text: `How often do we usually buy ${ci.name}?` },
        ],
      };
    }
    if (k === "order_waiting") {
      return {
        opener: `${ci.name} was ordered ${ci.days_waiting} days ago and hasn't been ` +
          "marked as arrived. Did it come?",
        context: `Ledger check-in: ${ci.name} was ordered ${ci.days_waiting} days ago ` +
          "and is still marked on the way.",
        chips: [
          { label: "It came", do: "item", item_id: ci.item_id, status: "stocked" },
          { label: "Still waiting", do: "snooze", days: 3 },
          { label: "It never came", do: "item", item_id: ci.item_id, status: "out" },
        ],
      };
    }
    if (k === "approval_waiting") {
      const what = APPROVAL_KIND_TEXT[ci.action_type] || "A proposed change";
      const via = ci.proposed_by === "in the app" ? "in the app" : `by ${ci.proposed_by}`;
      const left = ci.expires_in_hours >= 1
        ? `It expires in about ${ci.expires_in_hours} hour${ci.expires_in_hours === 1 ? "" : "s"}.`
        : "It expires within the hour.";
      return {
        opener: `${what} is waiting for your okay. It was proposed ${via}. ${left}`,
        context: `Ledger check-in: ${lower(what)} proposed ${via} is waiting for ` +
          "a person to approve or dismiss it on the Home tab. Nothing changes until they do.",
        chips: [
          { label: "Review it on Home", do: "nav", tab: "dashboard" },
          { label: "Remind me tomorrow", do: "snooze", days: 1 },
        ],
      };
    }
    if (k === "ops_health") {
      if (ci.level === "stale") {
        const opener = ci.reason === "old"
          ? `Ledger's daily health check last reported ${Math.floor(ci.age_hours / 24)} ` +
            `day${Math.floor(ci.age_hours / 24) === 1 ? "" : "s"} ago, so a failed sync ` +
            "or backup could go unnoticed."
          : ci.reason === "unreadable"
          ? "Ledger couldn't read its daily health check's last report, so a failed " +
            "sync or backup could go unnoticed."
          : "Ledger's daily health check isn't reporting to the app yet, so a failed " +
            "sync or backup could go unnoticed.";
        return {
          opener,
          context: `Ledger check-in: ${opener} The check runs on the Pi at 7 AM ` +
            "(pifinance-ops.timer) and writes ops-status.json.",
          chips: [
            { label: "How do I fix it?", do: "ask",
              text: "Ledger's daily health check isn't reporting. How do I get it running again on the Pi?" },
            { label: "Remind me tomorrow", do: "snooze", days: 1 },
          ],
        };
      }
      const probs = ci.problems || [];
      const first = probs.length ? probs[0].text : "something needs a look";
      const extra = (ci.problem_count || probs.length) - 1;
      const head = ci.level === "red"
        ? "Ledger's daily health check found a problem that needs you"
        : "Ledger's daily health check has a warning";
      const opener = `${head}: ${first}` +
        (extra > 0 ? ` (and ${extra} more).` : ".");
      return {
        opener,
        context: `Ledger check-in: the Pi health check (${ci.level}) flagged: ` +
          probs.map((p) => p.text).join("; ") + ".",
        chips: [
          { label: "What should I do?", do: "ask",
            text: "What should I do about what Ledger's health check flagged?" },
          { label: "See the full report", do: "nav", tab: "agents" },
          { label: "Got it", do: "dismiss" },
        ],
      };
    }
    return { opener: "", context: "", chips: [] };
  }

  function checkInChipsHTML(chips, attr) {
    return `<div class="ci-chips">${(chips || []).map((c, i) =>
      `<button type="button" class="ask-eg ci-chip" ${attr}="${i}">${esc(c.label)}</button>`
    ).join("")}</div>`;
  }

  // The pop-up card: one check-in at a time, its quick replies, a pager when
  // more are waiting, "Not now" (closes for today) and a quiet "stop asking
  // about <kind>" for this person.
  function checkInCardHTML(ci, index, total) {
    const v = checkInView(ci);
    const pager = total > 1
      ? `<button type="button" class="ci-next" data-ci-next>${index + 1} of ${total} ›</button>`
      : "";
    return `
      <div class="ci-card" role="dialog" aria-label="Check-in from Ledger">
        <div class="ci-head">
          <span class="ci-from">💬 Ledger</span>${pager}
          <button type="button" class="ci-close" data-ci-close aria-label="Not now">×</button>
        </div>
        <p class="ci-text">${esc(v.opener)}</p>
        ${checkInChipsHTML(v.chips, "data-ci-chip")}
        <div class="ci-foot">
          <button type="button" class="ci-link" data-ci-chat>Chat about it</button>
          <button type="button" class="ci-link" data-ci-mute-kind="${esc(ci.kind)}">Stop asking about ${esc(checkInKindLabel(ci.kind))}</button>
        </div>
      </div>`;
  }

  // The Ask tab's empty state lists what's waiting (tap to start that
  // conversation) and any kinds this person turned off, with a way back on.
  function checkInsListHTML(payload) {
    const list = (payload && payload.check_ins) || [];
    const off = ((payload && payload.kinds) || []).filter((k) => !k.on);
    const rows = list.map((ci, i) =>
      `<button type="button" class="ci-row" data-ci-open="${i}">${esc(checkInView(ci).opener)}</button>`
    ).join("");
    const more = payload && payload.total > list.length
      ? `<p class="ci-more">${payload.total - list.length} more after these.</p>` : "";
    const offHTML = off.length
      ? `<p class="ci-off">Not asking about ${off.map((k) =>
          `${esc(checkInKindLabel(k.kind))} <button type="button" class="ci-link" ` +
          `data-ci-unmute-kind="${esc(k.kind)}">turn back on</button>`).join(", ")}.</p>`
      : "";
    if (!rows && !offHTML) return "";
    return `
      <div class="ci-list">
        ${rows ? `<p class="ci-list-title">Things I noticed</p>${rows}${more}` : ""}
        ${offHTML}
      </div>`;
  }

  return { fmt, esc, ord, monthName, nudgeText, ruleSuggestionText, transferRuleText,
           ruleBreadthWarning,
           userById, userColor, beamHTML, txnRow, calendarAgendaHTML, billsManageHTML, billsMonthGridHTML, payDetailHTML, payLinkOptionsHTML, billRowHTML, comingUpHTML, billDeletePrompt,
           pendingApprovalsHTML,
           contribLogHTML, goalCardHTML,
           catEmoji, itemIcon,
           greetKickerHTML, listSheetHTML, activeListCount,
           moreSheetHTML, helpSheetHTML, calendarLinkHTML, recatSheetHTML, settleBreakdownHTML, settleLastHTML, accountsSheetHTML,
           listEstimateHTML, priceTrendBadge,
           tripDueHTML, tripClosureHTML,
           staleStaplesHTML,
           shortDate, daysBetween, restockForecastHTML, newStapleSuggestionsHTML,
           unmatchedStaplesHTML, staleShoppingHTML, stapleSpendHTML,
           postShoppingHTML, inventoryHTML, PANTRY_PARKED, statusSelectHTML,
           stapleRenameFormHTML,
           receiptReviewHTML, receiptCheckText, receiptTallyText, receiptSavedText,
           vsLastMonth, incomeCardHTML, shortMonth, trendSummary, trendBars, incomeTrendChartHTML,
           spendingCompositionHTML, memberBreakdownHTML, billVarianceHTML,
           budgetStatusHTML,
           savingsRateTrendHTML, categoryTrendHTML,
           cashFlowForecastHTML, anomaliesHTML, billCoversCharge, recurringChargesHTML, goalPaceHTML,
           goalWhatIf, addMonths, goalWhatIfText, goalPaceLineHTML,
           askThreadHTML, askFollowups, agentsHTML, opsPanelHTML,
           checkInKindLabel, checkInView, checkInCardHTML, checkInsListHTML };
});
