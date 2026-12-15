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
| `Base price changed to recommended` | General | dollar value NOT given — resolve via `GetBasePriceHistory` only if needed for output completeness |
| `Monthly Seasonality modified: [Jan] X%; [Feb] Y%; ...` | Month-scoped | one change per bracketed month, or treat as a single month-scoped change covering all listed months if the user wants an aggregate view |
| `Event <setting> modified: ...` (e.g. `Event minimum stays modified`, `Event minimum prices modified`, `Event maximum prices modified`, `Event Seasonality modified`) and `Seasonal <setting> modified: ...` | Date-scoped | the event or season name/id and new value. The line doesn't carry dates: look them up in the listing's `custom_date_ranges` (`wheelhouse_rmGetPreferences`, one call for all such lines) by name or id, or use `affected_start_date`/`affected_end_date` when set. A yearly entry covers its dates in every year present. If the dates can't be resolved, list the line under "Other changes" rather than guessing |
| `<Day of week / Seasonal / Time-based / Date-specific> minimum stays removed` (and the same wording for other settings) | Same bucket as the matching `modified` line (Day of week and Time-based → General; Seasonal → Date-scoped via `custom_date_ranges`; Date-specific → Date-scoped) | setting, scope, new value = "removed" (the next-lower rule in the hierarchy now applies) |
| `Last minute discount changed to [...]` | General (lead-time flavor, like Time-based) | new value as written |
| `Global weekly discounts modified: <value>` | General | new value. Only stays of 7+ nights can be affected, so say so next to the pace read |
| `Asking Rate (+Est. Fees) changed to ...` | Informational | a recorded result, not a pricing decision: list it under "Other changes in the window", don't score it |
| `Custom date ranges modified: ...` | Informational | the Events & Seasons definitions changed (names or dates). The rules that use them are logged on their own lines; list this one under "Other changes" and use it only to explain why an Event/Seasonal line's dates moved |
| Custom Rates lines — see Step 3 | — | — |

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

**Rate type**: "Fixed rate added" → `fixed` (absolute $ per day, bypasses `minimum_price_rules_v3`, only floored by `min_min_price`). "Automated rate added" → `adjustment` (percentage multiplier on the Wheelhouse recommendation, also constrained by `minimum_price_rules_v3`). Carry this distinction into output since it affects how the value should be read.

**Display merge**: when one event yields several "added" lines with the same value (same rate type, same adjustment/fixed amount, same day-of-week pattern), report them as a single change spanning the union of their date ranges rather than as separate rows. Keep the underlying reservation join per sub-range — the merge is a reporting convenience, not a change to the matching logic.

## Step 4 — Date parsing

Dates appear as `"Aug 01, 26"` (short month name, 2-digit day, 2-digit year). Normalize to ISO 8601 (`2026-08-01`) before comparing them with reservation dates (`start_date`/`end_date`). Month lists in Monthly lines use the same 3-letter abbreviations (`[Jan, Feb, Mar, Jun, Jul]`) — map to month numbers 1-12 for the month-membership filter.

## Worked example

Given the sample event above, decomposed:

1. `Global minimum prices modified: 99 $` → **General** — global minimum price now $99.
2. `Monthly minimum prices modified: [Jan, Feb, Mar, Jun, Jul] 150 $` → **Month-scoped** — minimum price $150 for stays in those months, any year.
3. `Date-specific minimum prices modified: From Aug 01, 26 to Aug 31, 26, 70 $` → **Date-scoped** — minimum price $70 for 2026-08-01 through 2026-08-31.

Three separate changes from one event, three different attribution paths.
