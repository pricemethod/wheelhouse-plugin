# Pacing Calculations Reference

Full arithmetic for `MCP-stly-pacing-calculations`. Read this when actually computing a pacing report; the SKILL.md body covers when/how to orchestrate the tool calls.

---

## 1. Resolving the target date range into periods

The workflow always ends up with one overall `[overall_start, overall_end]` range, which is then sliced into **periods** for the trend view. A period is usually a calendar month, but doesn't have to be.

**Resolving the overall range from the user's request:**
- Explicit dates given ("June through September") → use them directly.
- "N months" (the classic case, default when the user just says "pacing" with no range) → Period 1 is the **full current calendar month** (all stay dates, not just remaining days — this gives a true full-month view no matter where in the month "today" falls), then N−1 more full calendar months after it.
- "next N days" / a rolling window ("next 60 days") → `overall_start = today`, `overall_end = today + N days`.
- A named single period ("this month," "August," "Q3") → resolve to its calendar boundaries directly.
- No range given at all → default to the 4-full-month view (today's month + next 3), matching the standard pacing check-in.

**Slicing into periods for the trend table:**
- If the overall range was built from calendar months, each month is its own period (this is the common case and matches the worked example below).
- If the overall range is a rolling day-count or a single short custom range (under ~40 days), don't fragment it — treat it as one period, unless the user explicitly asks for a weekly breakdown, in which case slice into 7-day chunks starting from `overall_start`.
- The **combined total** row always aggregates every period together, regardless of how they were sliced.

**Worked example (calendar-month case):** if today is June 15, 2026 and the user asked for 4 months:
- Period 1: June 1–30, 2026 (full month)
- Period 2: July 1–31, 2026
- Period 3: August 1–31, 2026
- Period 4: September 1–30, 2026

---

## 2. Booking window classification

Every period gets a `days_to_period_end` value (calendar days from today to the last day of that period, inclusive) and a `booking_window` label. This drives which interpretation guidance applies (see `pace-signal-guide.md`) and lets downstream automation weight urgency.

```
days_to_period_end = last_day_of_period − today
```

| `booking_window` | `days_to_period_end` | Typical mapping (4-month view) |
|---|---|---|
| `immediate` | 0–15 | Period 1, mid-to-late in the month |
| `short` | 16–45 | Period 2 |
| `medium` | 46–75 | Period 3 |
| `long` | 76–135 | Period 4 |
| `far` | 136+ | Periods beyond a standard 4-month view |

When today is mid-month, Period 1 legitimately lands in `immediate` — that's correct and meaningful, not a bug: it signals limited runway on that period. For non-calendar-month periods (rolling windows, weekly slices), compute `days_to_period_end` the same way from each slice's own end date.

---

## 3. STLY cutoff and fetch strategy

**Cutoff:** `stly_cutoff_date = today − 365 days`. For each period, STLY = reservations with stay dates in the *equivalent period one year earlier* that were on the books at `stly_cutoff_date` (`booked_at ≤ stly_cutoff_date`, plus the status rule below). This reconstructs "what was on the books at the equivalent point in last year's booking cycle" — not last year's final actuals.

Apply the same cutoff uniformly across the whole period, including any portion of a current, partially-elapsed period — a stay date that's already passed will always satisfy `booked_at ≤ cutoff` on the prior-year side (it had to be booked before the night occurred), so no special-casing is needed for past-vs-future portions of Period 1.

**Reservations fetch (per listing, per side):**
```
Wheelhouse:wheelhouse_rmGetReservations
  listing_id, channel
  date_filter_type = stay_date
  start_date = first_day_of_period_1 − 30 days     (current side)
             = first_day_of_period_1_prior_year − 30 days   (STLY side)
  end_date   = last_day_of_final_period            (current side)
             = last_day_of_final_period_prior_year (STLY side)
  per_page = 100, paginate until a page returns < 100
```
The 30-day backward extension guarantees you catch reservations that check in before the window but have some stay nights falling inside it (a booking spanning May 28–June 3 needs to be caught even though the window starts June 1). Then pro-rate (§4) so only nights actually inside a target period count toward that period.

**Reservation status:** field `status`, documented values `Accepted`, `Declined`, `Expired`, `Canceled`, `Pending`, `Ignored`. Canceled rows also carry `canceled_at` (ISO-8601; single-l spelling, set whenever `status` is `Canceled`). `booked_at` is nullable. Filter client-side before pro-rating:

```
current side:  status == "Accepted"
STLY side:     booked_at is not null
               AND booked_at ≤ stly_cutoff_date
               AND ( status == "Accepted"
                     OR (status == "Canceled" AND canceled_at > stly_cutoff_date) )
```

- The `Canceled` clause matters: a stay that was on the books at the cutoff and canceled later was part of last year's on-the-books position. Dropping it understates STLY and flatters current pace.
- `Declined`, `Expired`, `Pending`, and `Ignored` never count on either side (they were never confirmed stays).
- **Null `booked_at`:** the row can't be placed relative to the cutoff, so exclude it from the STLY side and report the count as `stly_rows_undated`. It still counts on the current side if `Accepted`. Don't fall back to `created_at` (when the row was created in Wheelhouse) unless you've first compared `created_at` with `booked_at` on rows that have both and found them close — that equivalence is unverified.

**When STLY is unavailable** (listing under 12 months old, or zero prior-year reservations found): return `null` for all STLY/variance fields on that listing with `stly_available: false`.

---

## 4. Pro-ration for cross-boundary reservations

**Reservation fields used:** `start_date`, `end_date` (stay dates), `booked_at` (nullable), `status` and `canceled_at` (see §3 for the filter), `nightly_subtotal` (this is the **total** subtotal for the whole stay, not a per-night figure — rent only, the platform's 'Revenue' metric; divide by nights as below), `total_price` (guest-paid total, nullable), `taxes`, `extra_guest`, `security_deposit`, `extras` (all frequently `null`), `currency`, `confirmation_code`, `source_name`. There is no separate cleaning-fee field — fees are only recoverable via `total_price`.

```
total_nights        = end_date − start_date   (days)
nightly_rate        = nightly_subtotal / total_nights

gross_total         = total_price − coalesce(taxes, 0)          (API's documented Revenue + Fees)
                    fallback if total_price is null:
                      nightly_subtotal + coalesce(extra_guest, 0) + coalesce(extras, 0)
                      → mark the row fee_incomplete (cleaning and other fees missing)
gross_nightly_rate  = gross_total / total_nights

nights_in_period    = count of nights from this reservation's stay falling inside the target period
revenue_for_period       = nightly_rate × nights_in_period
gross_revenue_for_period = gross_nightly_rate × nights_in_period
```

- **Taxes and security deposits are excluded** from every revenue figure — taxes are a pass-through, not revenue, and a security deposit is a hold. This means this skill's revenue figures are Revenue (Rent) and Revenue (+Fees) only; it does not produce an `all_in` (+Taxes) figure. If the user specifically needs a taxes-inclusive gross figure, that's a different workflow (Daily Booking Review / Owner Reporting), not this one.
- **Security deposit check (unverified):** the API doesn't state whether `total_price` includes `security_deposit`. If a fetched row has a non-null `security_deposit`, check whether `total_price − taxes − nightly_subtotal` contains it (e.g. the fee remainder is ≥ the deposit and drops to a plausible fee amount once the deposit is removed); if it does, also subtract `security_deposit` from `gross_total` for every row and say so in the output. If all deposits are null, no adjustment is needed.
- **Null fee handling:** when `total_price` is null, use the fallback above and count the row as fee-incomplete — it still contributes to Revenue (+ Fees), but understated. Report the fee-incomplete row count alongside Revenue (+ Fees) / ADR (+ Fees) whenever it's non-zero. Revenue (Rent) is unaffected (it uses `nightly_subtotal` only).

---

## 5. Metric formulas

| Metric | Formula | Null guard |
|---|---|---|
| Nights (Booked) | sum of pro-rated nights in the period | — |
| Revenue (Rent) | sum of pro-rated `revenue_for_period` | — |
| Revenue (+ Fees) | sum of pro-rated `gross_revenue_for_period` | — |
| ADR (Rent) | Revenue (Rent) ÷ Nights (Booked) | `null` if Nights (Booked) = 0 |
| ADR (+ Fees) | Revenue (+ Fees) ÷ Nights (Booked) | `null` if Nights (Booked) = 0 |
| Occupancy (unadjusted) | Nights (Booked) ÷ Nights (Calendar) | Nights (Calendar) = days in the period × the listing's units (1 for a single-unit listing; for a multi-unit listing, the number of distinct `unit_number` values in its price calendar, or `number_of_active_units`). This is how Wheelhouse's own `nights_calendar` KPI counts them: an 8-unit listing has 248 calendar nights in a 31-day month |
| Occupancy (Adjusted) | Nights (Booked) ÷ Nights (Bookable) | Nights (Bookable) = Nights (Calendar) − Nights (Blocked); see §6 |

**Important:** the `Nights (Booked)` in the Adjusted Occupancy formula is the *same* reservations-derived figure computed above (STLY-cutoff-filtered on the prior-year side) — not a recount of `is_booked: true` rows from `price_calendar`. `price_calendar` is consulted only to get `Nights (Blocked)` for the denominator. This matters specifically on the STLY side: `price_calendar` reflects how each date *ultimately* settled, so a `price_calendar`-based booked-night count would include reservations made *after* the STLY cutoff and silently break the on-the-books comparison. Keep the numerator and denominator sourced from two different fetches on purpose.

**Variance (absolute):** current − STLY.
**Variance (%):**
```
if stly_value is null                        → variance_pct = null
if stly_value == 0 and current_value == 0    → variance_pct = 0.0
if stly_value == 0 and current_value > 0     → variance_pct = null   (not meaningful)
otherwise                                    → round((current − stly) / stly × 100, 1)
```

---

## 6. Adjusted Occupancy via price_calendar

`wheelhouse_rmGetPriceCalendar` returns, per stay date, the price/availability/booking state — and critically, **for past dates it returns the state the date ended up in** (booked, blocked, or left available), not just a live snapshot. That makes it usable for the STLY side, not only the current side.

**Window per side** (no pagination, no 30-day lookback needed since each row is a single date, not a multi-night stay):
```
start_date = first_day_of_period_1                        (current side)
           = first_day_of_period_1_prior_year              (STLY side)
end_date   = last_day_of_final_period                      (current side)
           = last_day_of_final_period_prior_year            (STLY side)
```

**Pick the fetch by scope.** Let `chunks` = the window's nights ÷ 31, rounded up (4 for the default 4-month view).

- **More listings than `chunks`** (e.g. a segment): use the bulk endpoint, once per side for the whole scope, not per listing:
  ```
  Wheelhouse:wheelhouse_rmBulkGetPriceCalendar
    channel, listing_ids (up to 100 per call)
    start_date, end_date   — inclusive, at most 31 nights per call (32 returns 400)
  ```
  Split the window into consecutive spans of at most 31 nights, and the listings into groups of at most 100; call once per span × group and concatenate each listing's rows. The response is `{data: [{listing_id, price_calendar: [...]}], errors: [{listing_id, status, error}]}`: rows have the same fields as the per-listing calendar, and a listing that can't be read is listed in `errors` while the rest still return. Record those in `fetch_errors` (Adjusted Occupancy unavailable for that listing) rather than failing the run. In a test on 10 listings over a 4-month window, the bulk calls returned exactly the same booked/available/blocked counts per listing (including a multi-unit listing's per-unit rows) as one per-listing call each, in 4 calls instead of 10.
- **Otherwise** (one or a few listings): one per-listing call per side is fewer calls:
  ```
  Wheelhouse:wheelhouse_rmGetPriceCalendar
    listing_id, channel, start_date, end_date
  ```
  Max range is 3 years, so a STLY-shifted window is always within bounds.

Pass `listing_ids` as the listings' `wheelhouse_id` values with `channel="wheelhouse"` so one call can cover listings from different channels.

**Classify each row** using the confirmed fields from a live call: `is_booked` (boolean), `is_available` (boolean), `reservation_id`, `block_time`. In every row observed so far, `is_available` is exactly the complement of `is_booked` (booked → `is_available: false`; open → `is_available: true`) — no row has shown both `false`, which is what a genuine owner-hold (blocked) night would look like. So: **booked** = `is_booked: true`; **available** = `is_available: true`; **blocked** = `is_available: false` AND `is_booked: false` (inferable from the schema, not yet observed in a live sample — if a listing truly has no owner holds in the requested window, Nights (Blocked) is legitimately 0, which makes Adjusted Occupancy equal Unadjusted Occupancy for that window). For **multi-unit listings**, group rows by `unit_number` first (single-unit listings report `unit_number: 0`) — don't mix units together when counting.

```
Nights (Bookable)      = Nights (Calendar) − Nights (Blocked)
Occupancy (Adjusted)   = Nights (Booked) ÷ Nights (Bookable)
```

**Caveat to disclose to the user:** unlike the reservations-based booked-nights comparison (which uses a strict `booked_at ≤ cutoff` filter to reconstruct the exact on-the-books position a year ago), the STLY blocked-night count reflects however that calendar day *ultimately* settled — not necessarily its blocked state as of the STLY cutoff date specifically. In practice this is a minor caveat (owner holds are usually set well in advance and rarely revised after the fact), but it means Adjusted Occupancy's STLY comparison is a slightly looser apples-to-apples match than the Nights Booked / Revenue / ADR comparison.

**Blocked-night mismatch warning.** Blocked nights can swing Adjusted Occupancy far from what Nights Booked says. Example pattern: 11 nights booked now vs 7 at STLY (+57%), but last year's period ended with 19 blocked nights, so STLY Adjusted Occupancy is 7 ÷ 12 and the variance reads as a large drop. Blocked nights are not always owner holds: stays booked on a channel that only syncs by iCal often show up as blocked, so some "blocked" nights may be paid stays. Per period (and per listing in a segment), compare `blocked_days` current vs STLY:

```
blocked_diff = |blocked_days_current − blocked_days_stly|
warn when blocked_diff >= 5 nights AND blocked_diff >= 20% of the period's calendar nights
             (calendar nights = days × units, as in §5, so a multi-unit listing needs a proportionally larger swing)
```

Both conditions are needed so a short period with a 2-night swing, or a long one with a small relative swing, doesn't trigger it. When it fires, add one line under the table: the two blocked counts, that Adjusted Occupancy variance is driven by the blocked-night difference, that blocked nights may include stays from iCal-only channels, and to read Occupancy (Unadjusted) and Nights Booked (both shown in the table) alongside it. Set `blocked_nights_warning: true` on that period in automation payloads.

**Speed trade-off:** for a small scope this adds 2 calls per listing (current + STLY `price_calendar`); with the bulk endpoint it adds 2 × `chunks` calls per 100 listings instead. If a user wants a fast preliminary pass, offer `include_adjusted_occupancy: false` to skip it and return unadjusted occupancy only.

---

## 7. Currency grouping and aggregation (multi-listing / segment scope)

1. Compute each listing's per-period metrics independently (§1–§6).
2. Group listings by `currency` (from `GetListings`); aggregate only within a currency group.
3. Within a group, sum `nights_booked`, `revenue_rent`, `revenue_gross`, `calendar_days`, `blocked_days` across listings for each period.
4. Recompute ratios from the summed values — don't average per-listing ratios:
   ```
   occupancy_pct     = sum(nights_booked) / sum(calendar_days)
   occupancy_adj_pct = sum(nights_booked) / sum(calendar_days − blocked_days)
   adr_rent          = sum(revenue_rent) / sum(nights_booked)   (null if 0)
   ```
5. Apply variance/pace-signal math (§5, and `pace-signal-guide.md`) to the aggregated current/STLY totals — same formulas, just fed with summed inputs.
6. `days_to_period_end` and `booking_window` are calendar-derived, not listing-derived — identical across all listings and the aggregate.
7. Listings with `stly_available: false` are included in current-year totals but excluded from STLY/variance math; call out their names in the output rather than silently dropping them.
8. If per-listing detail is requested, sort by `total.variance.adr_rent_pct` descending (best ADR pace first, consistent with ADR driving the signal) — listings without STLY sort after, by current `adr_rent` descending.

---

## 8. Call-volume estimate and rate-limit guardrail

With both STLY and Adjusted Occupancy on (the default per this skill):
```
per listing:
  ~2 calls — reservations, current side (1–2 pages typically)
  ~2 calls — reservations, STLY side
price calendar (§6), whichever is fewer:
  2 calls per listing                         — per-listing calendar, current + STLY
  2 × chunks × ceil(listings / 100) calls     — bulk calendar (chunks = window nights / 31, rounded up)
```
Examples for the default 4-month view (`chunks` = 4): 1 listing ≈ 4 + 2 = 6 calls; 20 listings ≈ 80 + 8 = 88 calls (was ~120 with per-listing calendars); 60 listings ≈ 240 + 8 = 248 (was ~360). Fewer if `include_stly` or `include_adjusted_occupancy` is turned off. Plus 1–3 calls to resolve the listing set itself (`GetListings` or `GetSegmentListings`, paginated).

**Before running more than ~60 total calls, tell the user the estimate and let them choose to proceed, narrow scope, or turn off STLY/adjusted-occupancy for a faster pass.** With reservations at ~4 calls per listing that threshold arrives around 12–15 listings — call this out plainly rather than silently batching through it. Batch actual execution in groups of ~5 listings with pauses so as not to exceed 60 requests/minute (honour `Retry-After` on a `429`); back off exponentially (1s → 2s → 4s → … capped at 60s, ±10–20% jitter) on any `429`.
