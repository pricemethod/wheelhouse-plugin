---
name: MCP-price-change-attribution
description: Checks whether recent pricing changes (custom rates, seasonal/event rules, monthly rules, base price, global minimums, day-of-week, etc.) actually correlate with subsequent bookings, over a configurable 7- or 30-day lookback. Trigger for "did that price change work," "did my rate change get bookings," "check if pricing changes led to bookings," "price change impact," "did raising/lowering rates help," or any ask to review recent pricing edits against booking activity for a listing. Serves the Identify stage of Active Revenue Management — this is a post-hoc effectiveness check, distinct from MCP-stly-pacing-calculations (which compares current pace to last year, not to your own recent edits) and distinct from making a new rate change (see xContext-custom-rates or xContext-preferences for that). Not for forward-looking "should I change my price" recommendations — this looks backward at changes already made.
---

# Price Change Attribution

Correlates recent pricing/preference changes on a listing with the bookings that followed, distinguishing changes that can be tied to specific dates from changes that can only be read as a pace trend. Shared conventions: always pass `listing_id` together with its `channel`; `revenue_basis` `rent` means `nightly_subtotal` (rent only, no fees or taxes); the RM API allows 60 requests/minute, so on a `429` wait for `Retry-After` before retrying. The rest of this file covers what's specific to this workflow.

## When to use this skill

- "Did the rate change I made on the Smith property lead to bookings?"
- "Check if my custom rates for August actually booked"
- "Has raising the base price hurt or helped pace?"
- "Review the last 30 days of pricing changes against bookings"

Not for: making a new pricing decision (that's `xContext-custom-rates` or `xContext-preferences`), or comparing pace to last year (that's `MCP-stly-pacing-calculations`).

## Inputs

| Param | Default | Notes |
|---|---|---|
| `listing_id` + `channel` | — | Required pair, resolved via `GetListings` if not already known this session |
| `lookback_days` | 30 | How far back to check for changes. Configurable to 7, or any value up to 365 (one changelog request returns at most one year ending at `end_date`) |
| `revenue_basis` | `rent` | Default for this skill — state it in output |

## Workflow

### Step 1 — Resolve listing and pull the changelog

Confirm `listing_id`+`channel` (via `GetListings` if not already cached this session). Call `wheelhouse_rmGetPreferencesChangelog` with `start_date = today - lookback_days`, `end_date = tomorrow` (the endpoint's own default), and `event = ["Settings changed", "Custom rates"]` so the server drops the many automatic `Prices posted` entries. A `start_date` more than a year before `end_date` is silently moved forward to one year before it. If the user asks for more than 365 days, tell them the actual window used (or page back by moving `end_date` back too).

Filter on `event`, not `source` (if the `event` parameter isn't honored, filter client-side). The changelog is the listing's whole history, not just preference edits; its `event` values are `"Settings changed"`, `"Custom rates"`, `"Prices posted"`, `"Calendar synced"`, and `"Reservations imported"`. Only `"Settings changed"` and `"Custom rates"` events go on to attribution. `"Prices posted"` and `"Calendar synced"` are channel sync records, not pricing decisions, so they are not attribution events; set them aside rather than parsing them as changes. Drop `"Reservations imported"` events entirely. Don't filter on `source`: `source == "Wheelhouse"` also covers real system-made setting changes (internal adjustments, migrations), and reservation imports come from `"Wheelhouse team"`, so a source filter both drops real changes and lets junk through. Keep `source` only as a display field ("who made it": User / API / Customer Support / Wheelhouse).

**Exclude same-day changes from attribution.** Any change with a `time` on today's calendar date hasn't had time to generate bookings yet — comparing it against reservations would just produce a false "no impact" read. Don't silently drop these, though: list them in output under a distinct "too recent to evaluate" note (what changed, when, today) so the RM knows it exists and can re-check tomorrow, but skip Step 4/5 attribution logic for them entirely.

### Step 2 — Parse and classify changes

Each entry carries structured fields (added to the API on 2026-11-24): `setting`, `before`, `after`, `affected_start_date` and `affected_end_date`. **Use them first**: `setting` names what changed, `before`/`after` give the old and new values, and `affected_start_date`/`affected_end_date` give the dates for a date-scoped change (both `null` for a change with no date range). Fall back to `msg` when they are missing, empty or don't explain the change. `msg` is an HTML string with `<br>`-separated lines: split on `<br>` and classify each line independently — one event commonly bundles several unrelated changes (e.g. a Global + Monthly + Date-specific minimum-price edit fired together). Full parsing rules, the line-pattern table, and worked examples are in `references/changelog-parsing.md` — **read that file before implementing this step**. Summary of the buckets:

| Bucket | Signal | Attribution method |
|---|---|---|
| **Date-scoped** | Explicit date range in the line ("From Aug 01, 26 to Aug 31, 26"), a Custom Rates "added"/"Fixed rate added" line, or an Event/Seasonal line once its dates are looked up in `custom_date_ranges` | Join to reservations on the nights that fall in the range |
| **Month-scoped** | "Monthly ... modified: [Jan, Feb, ...]" | Filter reservations by the stay's start month, any year |
| **General** | Global, Default, Time-based ("After N day(s)"), base price, last-minute discount, weekly discount lines, and preset or **dial-position** changes to seasonality, day of week, last minute, far future and gap nights (e.g. "Day of week changed to +15% · ADR"; see "Dial positions" in the parsing reference) | Pace-trend comparison, not a booking join |
| **Informational** | Lines that record a result or a definition, not a pricing decision (e.g. "Asking Rate (+Est. Fees) changed to ...", "Custom date ranges modified") | List under "Other changes in the window"; not scored |

For Custom Rates events specifically: **only "added" / "Fixed rate added" lines start a change.** "Removed" lines and the parts of a rate that were not "split off" (see `references/changelog-parsing.md` Step 3) **end** a change: an added range that is later removed or overwritten inside the window gets a bounded attribution window `[added_at, removed_at)`, the same net-action logic `MCP-custom-rate-attribution` uses, and the output shows when it stopped ("Active Until"). Never treat a removed or split-off line as a new change. When the same date range has multiple "added" events within the lookback window, use the **most recent one** as the effective change (and its timestamp as the booking cutoff), but surface the edit count as context ("this range was edited 3 times in the last 7 days").

**This latest-wins-plus-edit-count rule isn't specific to Custom Rates** — any date-scoped setting can be edited more than once within the lookback window (e.g. a "Date-specific minimum stays" range widened from one edit to the next a minute later). Apply the same rule generally: for any date-scoped or month-scoped change bucket, if the same setting+range is touched more than once in the window, use the latest value and its timestamp, and note the edit count.

For a "Base price changed to recommended" line (no dollar figure given), only call `wheelhouse_rmGetBasePriceHistory` to resolve the actual dollar value **if the user's output would otherwise be incomplete** — skip this call when the line already states a dollar amount, to avoid burning a call that isn't needed.

### Step 3 — One reservations pull covers everything

Do **not** make a separate `GetReservations` call per change. Make a single call:

- `date_filter_type=booked_at`
- `start_date = today - lookback_days - 30` (the extra 30 days covers the pace-baseline window from Step 5)
- `end_date = today + 1`
- `include_nightly_rates = true` (per-night amounts for Step 4's night-level crediting; often `null`, see Step 4)
- Paginate (`per_page=100`) until a page returns fewer than 100 results.

**Filter to `status == "Accepted"` before any counting.** Canceled reservations show up in this same pull and must not be counted as bookings resulting from a change — a canceled stay isn't evidence a price change worked.

Every downstream step (date-scoped joins, month-scoped joins, and the general pace comparison) filters this same in-memory result set rather than issuing new calls. This keeps the whole skill to roughly 3 API calls (`GetListings` if needed, `GetPreferencesChangelog`, one paginated `GetReservations` pull, plus one `wheelhouse_rmGetPreferences` call only when Event or Seasonal lines need their dates looked up) regardless of how many changes are found — well under the ~60 calls (the API's per-minute limit) where you'd tell the user the estimate and confirm before running, so no call-budget warning is needed for single-listing use.

### Step 4 — Date-scoped and month-scoped attribution

Reservations have `start_date` (check-in) and `end_date` (check-out); a stay's nights run from `start_date` up to, not including, `end_date`.

For each date-scoped change: from the Step 3 result set, take reservations with at least one night inside the change's date range AND `booked_at` ≥ the change's timestamp (and before its `removed_at`, if it was bounded). **Credit only the nights that fall inside the range**, the same rule as `MCP-custom-rate-attribution`: a 6-night stay with one night in the range adds 1 night. Revenue for those nights comes from the reservation's per-night `nightly_rates` when present, otherwise the stay's average nightly rate × credited nights (`nightly_subtotal ÷ total nights` for `rent`). Say once which was used. Report booking count (each qualifying reservation once), credited nights, credited revenue, and ADR (credited revenue ÷ credited nights, per `revenue_basis`).

For each month-scoped change: filter on the stay's `start_date` month being in the change's month list (any year present in the data) AND `booked_at` ≥ the change's timestamp. Month-scoped changes credit the whole stay (see the start-month rule below).

If a date-scoped or month-scoped change has zero qualifying bookings, say so plainly — that's a real (negative) signal, not a null result to omit.

**Display merge:** when a single changelog event produces several "added" sub-ranges with the same value (e.g. a Sun–Thu −15% rate rolled out across five near-contiguous ranges in one edit), merge them into one displayed change for readability. This is presentation-only — each sub-range is still independently joined against reservations in Step 3/4; only the reporting groups them back together under the one underlying decision.

**Month-scoped matching uses the reservation's stay *start* date's month** — not any-night overlap. A stay spanning a month boundary (e.g. Jul 31 – Aug 2) is attributed to whichever month-scoped change covers July, not August, even though it has a night in August. Simple and deliberate, not an oversight.

### Step 5 — General/pace-trend attribution

For each general change, compute a **stable 30-day baseline pace** and compare it to the **pace during the lookback window itself**:

- **Baseline**: the 30 days immediately before the lookback window starts (i.e., `today - lookback_days - 30` through `today - lookback_days`), expressed as a per-day rate (nights/day, bookings/day, revenue/day → ADR).
- **Check window**: the lookback window itself (7 or 30 days), same per-day rate calculation.
- Compare the two per-day rates directly — this is what makes a 7-day check window comparable to a 30-day baseline without a raw-total mismatch.
- **Zero baseline:** if the baseline window has no Accepted bookings, there is no rate to divide by. Show the check-window figures, put "no baseline bookings" in the Δ% cells instead of a percentage, and set "Read" to "no baseline to compare". Never report a ratio, infinity or "+100%" from a zero baseline. Do the same for ADR when the baseline has bookings but zero nights or revenue.

Full formulas and a worked example are in `references/pace-benchmark-calculations.md`.

This is a trend correlation, not a causal claim — **always label it as such in output**, and note that the baseline period may itself contain other changes (expected; it's a "normal pace" reference, not a controlled comparison).

### Step 6 — Output

Structure output as three sections, in this order, followed by a short closing assessment. Same-day ("too recent to evaluate") changes get their own short list after the three tables, not folded into them.

**1. Positive Attribution — Date-Scoped & Month-Scoped Changes**

One row per change that has at least one qualifying booking. Table columns:

| Change | Date Range / Months | Made At | Made By | Edits in Window | Active Until | Bookings | Nights | Revenue | ADR |
|---|---|---|---|---|---|---|---|---|---|

"Change" is the plain-language setting + value (e.g. "Fixed rate $60/$98"). "Made By" is the event's `source` (User / API / Customer Support / Wheelhouse), display only. "Edits in Window" is the count from the latest-wins rule (only show if >1). "Active Until" is filled only for a custom rate that was removed or overwritten inside the window. Nights and Revenue are the credited (overlapping) nights for date-scoped changes. Revenue/ADR follow `revenue_basis`. Omit this table entirely if nothing qualifies, and say so in one line rather than showing an empty table.

**2. General Changes — Pace Impact**

One row per general change evaluated (i.e., not same-day). Table columns:

| Setting | New Value | Made By | Edits in Window | Nights/day (baseline → check, Δ%) | Bookings/day (baseline → check, Δ%) | ADR (baseline → check, Δ%) | Read |
|---|---|---|---|---|---|---|---|

"Read" is the interpretation band from `references/pace-benchmark-calculations.md` (increased / no material change / decreased). If a base price line was "changed to recommended" and required `GetBasePriceHistory` to resolve, show the resolved dollar figure in "New Value."

**3. No-Impact Zones (negative signal)**

Date-scoped or month-scoped changes with **zero** qualifying bookings — this is a real finding, not a null result to omit. Columns:

| Change | Date Range / Months | Made At | Made By | Edits in Window | Active Until | Days Since Change | Note |
|---|---|---|---|---|---|---|---|

Use "Note" for anything that changes how the zero should be read — e.g. "stay dates still ~3 weeks out, too early to call this a miss" vs. "dates are imminent and still empty."

**Other changes in the window:** a short list of Informational lines and any unclassified raw lines (Step 2), so nothing is silently dropped.

**Too recent to evaluate:** a short list (not a table) of same-day changes, so the RM knows they exist without their being scored — "re-check tomorrow."

**Closing assessment:** 2–4 sentences of plain-language takeaways and caveats — correlation-not-causation reminder for the general table, any edit-cascade complexity worth flagging (e.g. rapid same-day rate churn that makes per-edit attribution noisy), and anything from the Edge Cases list below that applied to this run.

## Edge cases

- **Multiple overlapping changes to the same setting within the window** — resolved by latest-wins per Step 2 above; don't attempt to reconstruct full edit history.
- **Change made very recently (e.g., yesterday)** — the check window will be very short; report the raw numbers plainly rather than trying to project or annualize them.
- **No changes found in the window** — say so; don't run the reservations pull for nothing.
- **Listing has fewer than ~30 days of reservation history** (new listing) — the baseline pace will be noisy or unavailable; flag this rather than presenting a misleading comparison. With zero baseline bookings, follow the zero-baseline rule in Step 5.

## Feedback to Wheelhouse

If a Wheelhouse MCP tool or RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Ask before sending.** Show the user the category, endpoint and message, and send only after they say yes; if they say no, drop it. Raise it at a natural pause, never in the middle of a confirm-and-write step. After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer.
- Each user can send 30 items an hour and 100 a day. If this tool returns `429`, stop sending feedback; don't retry.
