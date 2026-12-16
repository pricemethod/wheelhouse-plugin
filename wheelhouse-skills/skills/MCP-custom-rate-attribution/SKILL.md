---
name: MCP-custom-rate-attribution
description: Fast, single-listing check of whether Custom Rates set in the last 30 days actually got booked — the simple, custom-rates-only sibling to MCP-price-change-attribution. Trigger for "did that custom rate get booked," "check if my custom rate led to bookings," "did the rate I set on [listing] work," "did my teammate's rate change book," or any quick post-hoc check specifically about Custom Rates (not base price, seasonality, monthly, day-of-week, or global rules — those go through MCP-price-change-attribution instead). Fixed 30-day lookback, one listing at a time, reports hits only — no no-impact table, no pace-trend bucket. Use MCP-price-change-attribution instead when the user wants broader rule-type coverage, a configurable 7-/30-day window, or wants to see the misses too. Serves the Identify stage of Active Revenue Management.
---

# Custom Rate Attribution (Simple)

Checks whether Custom Rates added on a single listing in the last 30 days correlate with bookings that followed. This is the narrow, custom-rates-only sibling of `MCP-price-change-attribution`. Shared conventions: always pass `listing_id` together with its `channel`; `revenue_basis` `rent` means `nightly_subtotal` (rent only, no fees or taxes); the RM API allows 60 requests/minute, so on a `429` wait for `Retry-After` before retrying. Read that skill's own SKILL.md if the user's request turns out to need the broader rule-type coverage, a configurable lookback, or a no-impact breakdown — this skill deliberately doesn't do those things.

## When to use this skill

- "Did the custom rate I set on [listing] get booked?"
- "Check if my teammate's rate change on [listing] actually worked"
- "Any bookings against the custom rates I set last week?"

Not for: base price / seasonality / monthly / day-of-week / global rule changes (use `MCP-price-change-attribution`), making a new rate decision (`xContext-custom-rates`), or portfolio-wide scans (this is single-listing only).

## Inputs

| Param | Value | Notes |
|---|---|---|
| `listing_id` + `channel` | — | Required pair, resolved via `GetListings` if not already known this session |
| `revenue_basis` | `rent` (default) | Default for this skill — state it in output |

Lookback is fixed at 30 days — not configurable. If the user wants 7 days or a different rule type, hand off to `MCP-price-change-attribution`.

## Workflow

### Step 1 — Resolve the listing

Confirm `listing_id`+`channel` via `GetListings` if not already cached this session.

### Step 2 — Pull the changelog

Call `wheelhouse_rmGetPreferencesChangelog` with `event = ["Custom rates"]` and no date params. The date defaults (30 days back, tomorrow forward) are exactly the fixed window this skill uses, and the `event` filter drops `Settings changed`, `Prices posted`, `Calendar synced` and `Reservations imported` events server-side; this skill doesn't look at other rule types. If the filter isn't honored, keep only events where `event == "Custom rates"`. `source == "Wheelhouse"` never appears on a `Custom rates` event in practice, but drop it too if seen, for consistency with the parent skill's convention.

### Step 3 — Parse each event into per-range actions

**Structured fields first.** Each changelog entry also carries `setting`, `before`, `after`, `affected_start_date` and `affected_end_date` (added to the API on 2026-11-24). On a `Custom rates` event, `before` and `after` are lists of rate periods (`type`, `start_date`, `end_date`, `unit`, `currency`, `day_of_week`, `expires_at`). Read them as: a period in `after` that wasn't in `before` = **added**; a period in `before` that isn't in `after` = **removed**; a period in `after` whose dates sit inside a `before` period with the same `type` and `day_of_week` values = **split off** (see below). If the structured fields are missing or empty, or you can't tell a split from a new rate, fall back to `msg`.

**`msg` fallback.** Each event's `msg` is HTML, `<br>`-separated. Split on `<br>`. Each line matches one of:

- `Fixed rate added for {start} - {end} with {values}` — type `fixed`, dollar values
- `Automated rate added for {start} - {end} with {values}` — type `adjustment`, percentage values given as the change from the recommendation (`10.0%` = +10%; the structured `day_of_week` values use the same scale with `unit: "percent"`, while `wheelhouse_rmGetCustomRates` returns that rate as `110`) (the changelog calls it "Automated rate"; the API field is `adjustment` — same reconcile-terminology caveat as elsewhere in this plugin)
- `Fixed rate removed for {start} - {end} with {values}` / `Automated rate removed for ...`
- `Automated rate split off for {start} - {end} with {values} (Originally created by {name})` — **not a removal.** It is the part of an existing rate that stayed in force when a newer rate was set on some of its dates. Example: Dec 17-19 at -15% is added; later Dec 17 alone is set to -25%, and the changelog logs "removed Dec 17-19", "added Dec 17" and "split off for Dec 18-19 at -15%". `wheelhouse_rmGetCustomRates` still shows Dec 18-19 at -15%. Treat the split-off range as the **original rate continuing** on those dates, with the original's value and its original `added_at` (the time it was first set), not the split time.

Dates are `MMM DD, YY` (e.g. `Aug 14, 26` → `2026-08-14`). Keep the `{values}` clause as-is for display — no need to parse it down to individual weekdays, since only the date range matters for the join.

**Group by exact `(start, end)` pair.** Within one event, if both a `removed` and an `added` line share the same exact `(start, end)`, that event's **net action** for that range is `SET` (to the added line's value), timestamped at the event's time. If a range has only a `removed` line in that event with no matching `added` line in the same event, the net action is `CLEARED` for the dates not covered by a `split off` line in the same event. A `split off` range is `CONTINUES` (from the rate it was split from): link it to that parent rate, found as the earlier `SET` whose range contains it with the same values.

A single event commonly reshapes one range into several narrower ones (e.g. a 10-day block split into three sub-ranges with different values). Each newly **added** `(start, end)` is its own independent range going forward. A **split-off** sub-range is not new: it belongs to the parent change, which simply now covers fewer dates. In the example, the Dec 17-19 change covers Dec 17-19 from its `added_at` until the split, then Dec 18-19 only; the Dec 17 -25% rate is a separate change from the split time onward.

### Step 4 — Resolve each range's effective state across the window

For each distinct `(start, end)` pair touched anywhere in the window, sort its net actions chronologically and take the **last** one:

- **Last action is `SET`** → this is an effective change. `added_at` = that action's timestamp, `value` = its value, `edits_in_window` = count of `SET` actions for this range in the window, `deleted_at` = none (attribution window stays open through now).
- **Last action is `CLEARED`**, and there is an earlier `SET` for this same range within the window → still an effective change, but now **bounded**: `added_at` = the last `SET`'s timestamp, `value` = that `SET`'s value, `deleted_at` = the clearing timestamp. The attribution window becomes `[added_at, deleted_at)` instead of open-ended.
- **Last action is `CLEARED`** with no `SET` for this range anywhere in the window (i.e. the range existed before the 30-day lookback and was only removed within it) → drop it. Nothing was actually *added* in-window, so there's no change to check bookings against.

For a change that had dates split off (Step 3), keep a list of `(dates covered, from, until)` segments instead of a single range, e.g. Dec 17-19 `[added_at, split time)` and Dec 18-19 `[split time, now)`. A booked night counts for the change only if, at the reservation's `booked_at`, that night was covered by one of the change's segments. That way a night is never credited to both the old and the new rate. If the parent was set before the 30-day lookback, its split-off pieces were not added in-window either; drop them like any other pre-window range.

This is what correctly handles a rate that gets added and then fully deleted within the window (confirmed against real data): the bounded window naturally produces zero qualifying bookings in the near-universal case where the rate was live only briefly, and the "hits only" rule in Step 6 quietly drops it. No separate "too recent" or "deleted" list is needed.

### Step 5 — One reservations pull

Single call: `wheelhouse_rmGetReservations`, `date_filter_type=booked_at`, `start_date = today - 30`, `end_date = today + 1`, `include_nightly_rates = true`, `per_page=100`, paginate until a page returns fewer than 100. Filter to `status == "Accepted"` — canceled reservations aren't evidence of anything.

This keeps the whole skill to about 3 calls total (`GetListings` if needed, `GetPreferencesChangelog`, one paginated `GetReservations` pull), regardless of how many custom rate edits are found.

### Step 6 — Join and filter to hits

For each effective change from Step 4: from the Step 5 result set, take reservations whose stay overlaps `[start, end]` AND whose `booked_at` falls in `[added_at, deleted_at)` (or `[added_at, now)` if never deleted). **Only keep changes with at least one qualifying reservation** — this skill reports hits only, not misses. If literally nothing qualifies across the whole listing, say so in one line rather than an empty table.

For each surviving change, report: booking count, nights, revenue, and ADR, using `revenue_basis` (default `rent`, stated once in the output).

**Credit only the nights that overlap the rate.** A stay that overlaps the rate's dates by one night contributes one night, not the whole stay: a 6-night stay with one night inside a one-night rate adds 1 night and that night's revenue. Nights are the stay's nights (check-in date up to, not including, check-out) that fall inside the change's covered dates. Revenue for those nights:
- use the per-night amounts in `nightly_rates` when the reservation has them (`include_nightly_rates = true`; many connections return `null`, so don't rely on it);
- otherwise use the stay's average nightly rate × overlapping nights (`nightly_subtotal ÷ total nights` for `rent`; `(total_price − taxes) ÷ total nights` for rent plus fees, which spreads fees evenly).

Say once in the output whether per-night rates or stay averages were used. ADR = credited revenue ÷ credited nights. Bookings counts each qualifying reservation once.

### Step 7 — Output

One table, one line per change with ≥1 qualifying booking, sorted by `added_at` descending:

| Change | Date Range | Made At | Edits in Window | Active Until | Bookings | Nights | Revenue | ADR |
|---|---|---|---|---|---|---|---|---|

- **Change**: plain language, e.g. "Fixed rate $71–$89 (Mon–Thu)" or "Automated rate +5.0% (Fri/Sat)".
- **Edits in Window**: only show if >1.
- **Active Until**: only show if the change was later deleted (Step 4's bounded case); otherwise leave blank.

Close with 1–2 sentences: state the `revenue_basis` default if not already obvious from the table, and note this is correlation (a booking after a rate change is consistent with the change working, not proof it caused the booking) — same caveat `MCP-price-change-attribution` uses.

## Edge cases

- **No Custom Rates events in the window at all** — say so, skip the reservations pull entirely (no point).
- **A range reshaped into narrower sub-ranges with the same value** — each sub-range is still independently joined; merge them for *display* only if they're contiguous and share the same value, exactly as `MCP-price-change-attribution` does.
- **Fixed vs. Automated (adjustment) type** — display both the same way; don't imply one is "more real" than the other. Note in passing if relevant that fixed rates bypass `minimum_price_rules_v3` while adjustment rates don't (fixed rates are constrained only by the listing's absolute floor, `min_min_price`) — only if the user asks why a fixed-rate custom rate posted below what they expected.

## Feedback to Wheelhouse

If a Wheelhouse MCP tool or RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Ask before sending.** Show the user the category, endpoint and message, and send only after they say yes; if they say no, drop it. Raise it at a natural pause, never in the middle of a confirm-and-write step. After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer.
- Each user can send 30 items an hour and 100 a day. If this tool returns `429`, stop sending feedback; don't retry.
