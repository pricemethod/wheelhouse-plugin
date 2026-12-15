# Methodology & Worked Example

Detailed calculation logic for the per-month, per-bucket comparison described in SKILL.md Steps 1-6. Read this before implementing the calculation; read `exclusion-and-edge-cases.md` before implementing Step 3 and the tenure guard.

## Per-night rollup (Step 2)

First, drop stays of 28+ nights from the baseline (SKILL.md Step 2) and report them separately.

`wheelhouse_rmGetReservations` with `include_nightly_rates=true` adds `nightly_rates` to each reservation. When it is populated, use those per-night values directly for the WE/WD split. It can be null (seen on a PMS-connected listing in a read-only test), and then only `nightly_subtotal`, the **total** for the stay, is available. In that case:

1. `nights = (end_date − start_date)` in days.
2. `avg_nightly_rate = nightly_subtotal ÷ nights`.
3. Classify each night in the stay as WE (Fri/Sat) or WD (Sun-Thu) by its calendar date.
4. Add `avg_nightly_rate` to the running revenue total for each bucket the stay touches, once per night in that bucket. A 4-night stay with 2 WD nights and 2 WE nights contributes `2 × avg_nightly_rate` to WD revenue and `2 × avg_nightly_rate` to WE revenue.
5. Bucket ADR = (summed revenue for the bucket) ÷ (summed nights for the bucket), across all qualifying reservations in the month.

This is a deliberate approximation for reservations without `nightly_rates`; say in the output how many stays used it.

## Historical occupancy (Step 2)

`Occupancy (Adjusted) = Nights(Booked) ÷ Nights(Bookable)` for the bucket, using the count of WE or WD nights actually booked (from the reservations pulled above) against the count of WE or WD calendar nights available in that month, excluding owner-blocked nights. The blocked count comes from the prior-year rows of Step 1's widened `wheelhouse_rmGetPriceCalendar` call (`is_available: false` AND `is_booked: false`; past dates report the state they ended up in), so it costs no extra call. Fall back to total calendar nights for the bucket only as a last resort (e.g. the calendar returned no prior-year rows) — note which one was used in output.

## Posted-vs-posted (Step 6)

LY posted rate per bucket = average `last_posted_price` from `wheelhouse_rmGetLastPostedPrices` over the bucket's LY nights (nulls and Step 3 exclusions dropped, grouped by `unit_number` for multi-unit listings). Don't substitute the price calendar's past-date `price`: for booked or blocked nights that's the transacted price, which would make this signal a near-duplicate of the LY ADR headline rather than a read on posting posture.

## Confidence weighting matrix (Step 5)

| Historical Occupancy | Headline Flag | Confidence | Interpretation |
|---|---|---|---|
| Low (<~50%) | Overpriced | High | Demand already rejected a lower rate; a higher future rate is unlikely to do better |
| High (≥~70%) | Overpriced | Low | Sold through at the lower rate; may reflect legitimate repositioning (renovation, new comp set data, inflation) rather than overpricing |
| Low (<~50%) | Underpriced | Low | Soft demand at the historical rate could just mean weak demand, not necessarily room to raise |
| High (≥~70%) | Underpriced | High | Sold through easily at a lower rate — real evidence of room to raise |
| Mid-range | Either | Medium | No strong tempering signal either way |

These thresholds (50%/70%) are starting points, not hard-coded constants — treat them the same way the pace-signal-guide treats its bands, and revisit if a listing's own historical occupancy distribution suggests different natural breakpoints.

## Worked example (validated against real data from a `rentalsunited`-channel listing)

This is the actual dry-run result that validated the design, kept here as a reference case for what correct output looks like, including a genuine market/headline disagreement.

**November, WD bucket:**
- Future Asking Rate (Nov 2026, Sun-Thu nights): $159.50
- Last Year ADR (Nov 2025, Sun-Thu nights, per-night rollup): $71.85
- Last Year Occupancy (Adjusted): 43% (9 of 21 WD nights booked)
- Delta: +122% → **Overpriced**
- Confidence: Medium (43% sits between the low/high bands)

**November, WE bucket:**
- Future Asking Rate (Nov 2026, Fri/Sat nights): $330.00
- Last Year ADR (Nov 2025, Fri/Sat nights): $120.85
- Last Year Occupancy (Adjusted): 100% (9 of 9 WE nights booked)
- Delta: +173% → **Overpriced** on raw delta, but confidence **Low** per the matrix above (sold through completely last year at the lower rate)

**Market cross-check (Step 7, triggered because both buckets flagged):**
- `GetNeighborhoodPricing` for the same November dates showed a neighborhood median around $331 (WD) and $403 (WE) — meaning the future Asking Rate is actually **at or below** the neighborhood median, not above it.
- **Caveat on this example:** this dry run compared the rent-only Asking Rate directly with fee-inclusive neighborhood prices, before the `fee_multiplier` step was added to Step 7. The correct comparison is `$159.50 × fee_multiplier` and `$330 × fee_multiplier` vs. those medians, so the gap to market was smaller than shown (the WE bucket in particular may land at or above the $403 median, depending on the multiplier). The multiplier wasn't captured, so treat the "below median" read as approximate.

**Read:** The headline ADR-based signal says heavily overpriced; the market check says priced under the neighborhood median. This is not a contradiction to resolve away — it's the intended output of Phase 2. Here the disagreement points toward the *historical* side being the less reliable baseline (this listing had under 12 months of operating history at the time, and its first-year pricing likely reflected new-listing ramp-up discounting — see `exclusion-and-edge-cases.md` for the tenure guard that would flag this in future runs). Report both signals plainly and let the disagreement itself be part of the takeaway, rather than picking one to lead with.
