# Changelog Parsing Rules

`wheelhouse_rmGetPreferencesChangelog` returns `events`, each shaped like:

```json
{"time": "2026-07-09T13:42:22.253-07:00", "source": "User Example User", "event": "Settings changed", "status": "success", "msg": "Global minimum prices modified: 99 $<br>Monthly minimum prices modified: [Jan, Feb, Mar, Jun, Jul] 150 $<br>Date-specific minimum prices modified: From Aug 01, 26 to Aug 31, 26, 70 $"}
```

Since 2026-11-24 each entry also carries structured fields: `setting` (what changed), `before` and `after` (old and new values; on a `Custom rates` event, lists of rate periods with `type`, `start_date`, `end_date`, `unit`, `currency`, `day_of_week`, `expires_at`), `affected_start_date` and `affected_end_date` (the dates a date-scoped change covers, `null` otherwise), plus `actor_type` and `user_id`. **Read these first.** They give exact dates and old/new values without parsing text. Use `msg` (an HTML string, parsed line-by-line, not event-by-event) as the fallback when the structured fields are missing or empty, and to label the change in plain language. One event can bundle several changes in `msg`; if the structured fields describe fewer changes than `msg` has lines, attribute each `msg` line and use the structured fields to fill in dates and values where they match.

## Step 0 — Filter by `event`

Filter on the `event` field, not `source`. Known `event` values and how to route them:

| `event` | Route |
|---|---|
| `"Settings changed"` | Attribution — parse `msg` per Steps 1-4 |
| `"Custom rates"` | Attribution — parse `msg` per Steps 1-4 (see Step 3 for line rules) |
| `"Prices posted"` | Not an attribution event (channel sync record) — set aside, don't parse as a change |
| `"Calendar synced"` | Not an attribution event (channel sync record) — set aside, don't parse as a change |
| `"Reservations imported"` | Drop |

Don't use `source == "Wheelhouse"` as a filter. `"Wheelhouse"` is system-generated activity in general (auto price posting, but also internal adjustments and migrations that do change settings), and reservation imports carry `source: "Wheelhouse team"`, so a source filter would drop real setting changes and let `Reservations imported` events through as junk "unclassified" lines. Keep `source` only as a display value for who made each change (User / API / Customer Support / Wheelhouse).

## Step 1 — Split into lines

Split `msg` on `<br>`. Each resulting line is independently classified. One event routinely contains 2-3 unrelated lines (different settings, different scopes) — treat each as its own change.

## Step 2 — Classify each line

| Line prefix pattern | Bucket | Extraction |
|---|---|---|
| `Global <setting> modified: <value>` | General | setting name, new value |
| `Default <setting> modified: <value>` | General | setting name, new value (per-day-of-week values may follow, e.g. "Sun 0 % Mon 0 % ...") |
| `Monthly <setting> modified: [<months>] <value>` | Month-scoped | setting name, month list, new value |
| `Time-based <setting> modified: After <N> day(s), <value>` | General (lead-time flavor — label as such in output) | setting name, day threshold, new value |
| `Date-specific <setting> modified: From <date1> to <date2>, <value>` | Date-scoped | setting name, date range, new value |
| `Base price changed to $<amount>` | General | dollar value directly available |
| `Base price changed to recommended` (any capitalization; classify another preset name in the same shape the same way) | General | dollar value NOT given — resolve via `GetBasePriceHistory` only if needed for output completeness. If `before.base_price` was a number, the change also **removed a fixed base price**: say so ("fixed $X removed, now follows the recommendation") |
| `<Setting> changed to <±N>[%] · <direction>` — a **dial position**. Seen: `Base price changed to −12% · Occupancy`, `Day of week changed to +15% · ADR`, `Seasonality changed to +30% · More seasonal`, `Last minute discount changed to +20 · ADR`, `Far future premium changed to −40 · Occupancy`, `Gap night pricing changed to +60 · ADR` (the sign is a Unicode minus `−`, not `-`) | General (last minute and far future: lead-time flavor) | read the position from `after.<setting>.value` (base price: `after.base_price_adjustment`, `0.88` = −12%) rather than parsing the text; the label after `·` is the direction the dial leans. Describe it with "Dial positions" below |
| `... · Listing-specific curves` suffix (e.g. `Last minute discount changed to Aggressive · Listing-specific curves`) | Same bucket as the line without the suffix | last-minute discount follows curves fitted to the listing's market, bedroom count and month (`curves: "inventory"`). If `before` and `after` differ only in `curves`, the change is the switch to or from Listing-specific |
| `Monthly Seasonality modified: [Jan] X%; [Feb] Y%; ...` | Month-scoped | one change per bracketed month, or treat as a single month-scoped change covering all listed months if the user wants an aggregate view |
| `Event <setting> modified: ...` (e.g. `Event minimum stays modified`, `Event minimum prices modified`, `Event maximum prices modified`, `Event Seasonality modified`) and `Seasonal <setting> modified: ...` | Date-scoped | the event or season name/id and new value. The line doesn't carry dates: look them up in the listing's `custom_date_ranges` (`wheelhouse_rmGetPreferences`, one call for all such lines) by name or id, or use `affected_start_date`/`affected_end_date` when set. A yearly entry covers its dates in every year present. If the dates can't be resolved, list the line under "Other changes" rather than guessing |
| `<Day of week / Seasonal / Time-based / Date-specific> minimum stays removed` (and the same wording for other settings) | Same bucket as the matching `modified` line (Day of week and Time-based → General; Seasonal → Date-scoped via `custom_date_ranges`; Date-specific → Date-scoped) | setting, scope, new value = "removed" (the next-lower rule in the hierarchy now applies) |
| `Last minute discount changed to [...]` / `Far future premium changed to [...]` / `Seasonality changed to [...]` / `Day of week changed to [...]` / `Gap night pricing changed to [...]` (preset names `Recommended`, `Conservative`, `Aggressive`) | General (last minute and far future: lead-time flavor, like Time-based) | new value as written; compare `before`/`after` `type` to say what moved (e.g. dial +15 → Recommended) |
| `Global weekly discounts modified: <value>` | General | new value. Only stays of 7+ nights can be affected, so say so next to the pace read |
| `Asking Rate (+Est. Fees) changed to ...` | Informational | a recorded result, not a pricing decision: list it under "Other changes in the window", don't score it |
| `Custom date ranges modified: ...` | Informational | the Events & Seasons definitions changed (names or dates). The rules that use them are logged on their own lines; list this one under "Other changes" and use it only to explain why an Event/Seasonal line's dates moved |
| `Absolute minimum price changed to $<amount>` | General | the `min_min_price` floor; new value as written |
| `Gap night minimum stays modified: ...` | General | min-stay rule for gap nights (`gap` rule type); new value as written |
| `Custom <setting> modified: Rule #N (Custom), id: ..., start_date: ..., end_date: ...` (e.g. `Custom check-in/check-out modified`) | Date-scoped | dates from the line's `start_date`/`end_date` (ISO), or `affected_start_date`/`affected_end_date` |
| `Check-in/check-out options modified: active=..., auto_adjust=...` | General | check-in/check-out switched on/off or auto-adjust changed; say which |
| `Gap night pricing changed to <-N.N>% for a <N> day gap on <days>` and a following bare line `<-N.N>% for a <N> day gap on <days>` | General | custom gap-night pricing (`gap_night` type `CUS`): one rule per line; the bare continuation line belongs to the line above it, not an unclassified line |
| `Seasonality: Custom`, `Day of week: Adjusted` (a setting name, a colon, a type name) | General | the setting's **type** changed (e.g. to Custom or Adjusted); the rule lines that follow in the same event carry the values |
| `Auto Pricing disabled` (classify the matching switch-on line, likely `Auto Pricing enabled`, the same way) | General | automatic rate posting switched off/on. Always list it prominently: with posting off, later price changes may never have reached the channel, so read any pace change after it with that in mind |
| `Length of Stay Pricing enabled` (and its switch-off counterpart) | General | length-of-stay pricing switched on/off; read with the discount lines in the same event |
| Custom Rates lines — see Step 3 | — | — |

### Dial positions

Since 2026-12-15, pricing-engine settings can be stored as a dial position: `{"type": "DIAL", "value": n}` in `before`/`after`, where `0` is Recommended. Describe the position in words, not as a bare number:

| Setting | What a position means |
|---|---|
| `seasonality_adjustment` | Scales the market's seasonal swings by `value` percent (`-100` flattens them; Conservative = -20, Aggressive = +20) |
| `day_of_week` | Moves Friday and Saturday prices by `value` percent on top of the market's pattern (Conservative = -5, Aggressive = +5) |
| `last_minute_discount` | `-100` = Conservative, `0` = Recommended, `50` = Aggressive, `100` = no last-minute discount |
| `far_future_premium` | `-100` = Aggressive (no premium), `0` = Recommended, `100` = Conservative |
| `gap_night` | `-100` = gap nights at 0.9 × the Recommended price, `-50` = Conservative, `0` = Recommended, `100` = no gap-night discount |
| base price | `base_price_adjustment` = 1 + position/100 (`0.88` = 12% below the recommended base price) |
| Local events | the `global` rule of `demand_sensitivity_rules` has value 100 + position (`80` = -20) |

For pace reads, a dial change is a General change like a preset change. A day-of-week dial only touches Fri/Sat nights, so when you read its pace, say that a weekend-night split would be the sharper test. A `day_of_week` change from `ADJ`/`CUS` to a dial or preset also removed the custom day-of-week rules: mention it.

Anything not matching a known pattern: surface it in output as an unclassified/raw line rather than silently dropping it, and note it may need a pattern-table update. Lines whose exact wording differs slightly from the table (e.g. singular/plural, a different setting name in the same shape) should be classified by their shape: the leading scope word (`Global`, `Default`, `Day of week`, `Monthly`, `Time-based`, `Seasonal`, `Event`, `Date-specific`) decides the bucket.

## Step 3 — Custom Rates event lines

Custom Rates events (`event: "Custom rates"`) log cascading edits as the system reshapes overlapping date ranges — a single logical edit often produces several lines:

```
Automated rate removed for Aug 22, 26 - Aug 22, 26 with Saturdays at 10.0%
Automated rate removed for Aug 16, 26 - Aug 21, 26 with Sundays at 10.0%, ...
Automated rate added for Aug 18, 26 - Aug 21, 26 with Tuesdays at -1.0%, ...
Automated rate added for Aug 16, 26 - Aug 17, 26 with Sundays at 10.0%, ...
Automated rate split off for Aug 22, 26 - Aug 22, 26 with Saturdays at -1.0% (Originally created by Example User)
```

**Rule: only lines starting with "Automated rate added" or "Fixed rate added" start a change.** "Removed" and "split off" lines are byproducts of an edit, never new decisions, but they do tell you when an earlier rate stopped applying:

- **Removed** (`... rate removed for <range>`) with no matching "added" line for the same exact range in the same event: the earlier rate on that range stopped at this event's time. Close its attribution window: `[added_at, removed_at)`, shown as "Active Until".
- **Split off** (`Automated rate split off for <range> ... (Originally created by ...)`): the earlier rate **continues** on that sub-range with its original value and original `added_at`. Only the dates not split off stop at this event's time. Example: Aug 16-22 added at T1; at T2 Aug 16-21 is overwritten and "split off for Aug 22" is logged: the T1 rate covers Aug 16-22 during `[T1, T2)` and Aug 22 from T2 on.
- Credit a booked night to a rate only if that night was covered by the rate at the reservation's `booked_at`, so a night is never credited to two rates.

This is the same net-action logic `MCP-custom-rate-attribution` uses (its Steps 3-4). With the structured fields, the same reading applies: a period in `before` that isn't in `after` was removed; a period in `after` inside a `before` period with the same values was split off.

**Latest-wins**: if the same (or overlapping) date range gets an "added" line more than once within the lookback window, use the most recent one as the effective change; use its timestamp as the booking cutoff. Track how many times that range was touched and surface the count as context (e.g. "edited 3× in the last 7 days") without trying to reconstruct the full history. **This same rule applies to any date-scoped `Settings changed` line too** (e.g. a "Date-specific minimum stays" range edited twice within minutes) — not just Custom Rates.

**Rate type**: "Fixed rate added" → `fixed` (absolute $ per day, bypasses `minimum_price_rules_v3`, only floored by `min_min_price`). "Automated rate added" → `adjustment` (percentage multiplier on the Wheelhouse recommendation, also constrained by `minimum_price_rules_v3`). In the changelog (`msg` and the structured `day_of_week` values, `unit: "percent"`) an adjustment is the **change from the recommendation**: `10.0` = +10%, `-15.0` = −15%. The custom-rates endpoints store the same rate as `110` / `85` (100 = no change), so don't mix the two scales (verified 2026-12-15). Carry this distinction into output since it affects how the value should be read.

**Display merge**: when one event yields several "added" lines with the same value (same rate type, same adjustment/fixed amount, same day-of-week pattern), report them as a single change spanning the union of their date ranges rather than as separate rows. Keep the underlying reservation join per sub-range — the merge is a reporting convenience, not a change to the matching logic.

## Step 4 — Date parsing

Dates appear as `"Aug 01, 26"` (short month name, 2-digit day, 2-digit year). Normalize to ISO 8601 (`2026-08-01`) before comparing them with reservation dates (`start_date`/`end_date`). Month lists in Monthly lines use the same 3-letter abbreviations (`[Jan, Feb, Mar, Jun, Jul]`) — map to month numbers 1-12 for the month-membership filter.

## Worked example

Given the sample event above, decomposed:

1. `Global minimum prices modified: 99 $` → **General** — global minimum price now $99.
2. `Monthly minimum prices modified: [Jan, Feb, Mar, Jun, Jul] 150 $` → **Month-scoped** — minimum price $150 for stays in those months, any year.
3. `Date-specific minimum prices modified: From Aug 01, 26 to Aug 31, 26, 70 $` → **Date-scoped** — minimum price $70 for 2026-08-01 through 2026-08-31.

Three separate changes from one event, three different attribution paths.
