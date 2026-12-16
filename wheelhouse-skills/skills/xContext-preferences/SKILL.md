---
name: xContext-preferences
description: Use when a Wheelhouse client asks to change any pricing-engine or rule-hierarchy setting via the connected Wheelhouse MCP -- base price, seasonality, day-of-week, last-minute/far-future, min/max price, min stay, demand sensitivity, historical anchoring, check-in/check-out, long-term discounts, occupancy pacing, or gap-night pricing. Covers the rule-type hierarchy, fetch-then-merge write safety, PreviewPreferences, and per-channel setting support. Trigger on "change my base price," "add a day-of-week rule," "set a minimum price for July," "adjust my seasonality," "turn on X preset," or any request to configure how Wheelhouse prices a listing going forward. Not for one-off date-range overrides that should win regardless of engine rules (see xContext-custom-rates) and not for defining the Season/Event date range itself (see xContext-events-seasons, which this skill defers to for seasonal/event rule types).
---

# xContext-preferences (MCP)

Guidance for using the connected Wheelhouse MCP to read and write a listing's pricing-engine preferences: the rules that drive Wheelhouse's ongoing recommendation engine, as opposed to one-off Custom Rate overrides (xContext-custom-rates) or the Season/Event date-range definitions rules can reference (xContext-events-seasons).

**Before interpreting any request, check `${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** for terms that don't mean what they sound like ("seasonal rate," "custom rate," "base rate," "channel," etc.). Getting the wrong Wheelhouse object from a client's plain-language request is the single biggest risk in this workflow — resolve ambiguity before touching any tool.

## The two systems, and where this skill sits

Wheelhouse splits pricing configuration into two systems that don't interact the same way:

- **Preferences** (this skill): rules that drive the ongoing recommendation engine. Can be global, day-of-week, monthly, time-based, seasonal, event, or date-specific (`custom`). This is what you're reading/writing here.
- **Custom Rates** (xContext-custom-rates): a value that overrides the engine's output for specific dates. Doesn't participate in the rule hierarchy below — it just wins for its dates. A Custom Rate on a holiday weekend doesn't remove a seasonal/event preference rule covering it, it overrides the *displayed price* only.

If a client's request is really "set a specific price for these dates no matter what the engine says," that's xContext-custom-rates, not this skill.

## Settings this skill covers

| UI Group | Setting | API field(s) | MCP write path |
|---|---|---|---|
| Pricing Engine | Base price | `base_price`, `base_price_adjustment` | `wheelhouse_rmPutPreferences` (or `wheelhouse_rmPutPreferenceSetting` for a preset or dial position on `base_price_adjustment`; see "Dials") |
| Pricing Engine | Seasonality | `seasonality_adjustment` | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` |
| Pricing Engine | Day of week | `day_of_week` (see "`day_of_week` types") | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` |
| Pricing Engine | Last minute | `last_minute_discount` (incl. `curves`, see "Listing-specific last minute") | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` |
| Pricing Engine | Far future | `far_future_premium` | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` |
| Pricing Engine | Gaps & Adjacencies (pricing) | `gap_night` | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` — **pricing-only**, distinct from the `gap`/`adjacency` rule *types* under Minimum Stays below |
| Pricing Engine | Local events (formerly "Demand sensitivity" under Model Weights) | `demand_sensitivity_rules` | `wheelhouse_rmPutPreferences` |
| Model Weights | Historical protections (formerly "Historical anchoring") | `historical_anchoring_rules`, `historical_anchoring_mode`, `historical_anchoring_price_source` | `wheelhouse_rmPutPreferences` |
| Limits | Maximum prices | `maximum_price_rules_v3` | `wheelhouse_rmPutPreferences` |
| Limits | Minimum prices | `minimum_price_rules_v3`, `min_min_price` (absolute floor) | `wheelhouse_rmPutPreferences` |
| Operations | Minimum stays | `minimum_stay_rules_v3`, `min_min_stay` (absolute floor), `min_stays_enabled` | `wheelhouse_rmPutPreferences` |
| Operations | Length of stay pricing | `long_term_discounts`, `weekly_discount`, `monthly_discount` — **sign depends on the listing**, see "Length-of-stay discount sign" | `wheelhouse_rmPutPreferences` |
| Operations | Asking Rate (+Est. Fees) | `fee_adjustments` (`total_fee_percentage`, `auto_update`) — **replaced as a whole object**; `null` clears it | `wheelhouse_rmPutPreferences` |
| Calendar Pacing | Occupancy pacing | `occupancy_pacing` | `wheelhouse_rmPutPreferences` |
| Configuration | Events & Seasons | `custom_date_ranges` | `wheelhouse_rmPutPreferences` — see xContext-events-seasons for the ID-resolution protocol before writing here |
| (top-level) | Check-in/check-out | `checkin_checkout` (`active`, `auto_adjust`, `check_in_rules`, `check_out_rules`) — **the whole object is replaced**, see Fetch-then-merge | `wheelhouse_rmPutPreferences` |
| (top-level) | Automatic rate posting | `automatic_rate_posting_enabled` | `wheelhouse_rmPutPreferences` / `wheelhouse_rmPutPreferenceSetting` (`enabled` toggle) |
| (read option) | Price model | `price_model` / `price_model_id` | **Not a stored preference** — a parameter on preview and recommendation reads only. Omit it by default; see "Price model" |

## Confirmed MCP tools (verified live against the connected Wheelhouse MCP)

- `wheelhouse_rmGetPreferences(listing_id, channel)` — read one listing's full preferences.
- `wheelhouse_rmGetPreferencesBatch(channel, listing_ids)` — read several listings at once.
- `wheelhouse_rmPutPreferences(listing_id, channel, ...fields)` — single-listing write. **Top-level partial update, rule-array full replace** (see Fetch-Then-Merge below — and its schema-default precaution: until verified, send the full merged object rather than relying on omitted fields being left alone).
- `wheelhouse_rmPutPreferencesBatch(channel, listing_preferences[])` — multi-listing write, same replace semantics per listing. Returns `207` on partial failure, `424` if all fail.
- `wheelhouse_rmPutPreferenceSetting(listing_id, channel, setting, type, value?|enabled)` — shortcut for setting `base_price_adjustment`, `seasonality_adjustment`, `day_of_week`, `last_minute_discount`, `far_future_premium` or `gap_night` to a `CON`/`REC`/`AGG` preset or a `DIAL` position (`type: "DIAL"` plus `value`; see "Dials"), or toggling `automatic_rate_posting`. It changes only the type and dial position: on `last_minute_discount` it keeps the stored `curves`, and on `day_of_week` a dial position **replaces any stored `rules`** (verified 2026-12-15). Carries its own confirmation requirement in the tool description — state listing, setting, current value (fetch first if unknown), and new value before calling.
- `wheelhouse_rmPreviewPreferences(listing_id, channel, price_model?, price_model_id?)` — non-mutating; returns recommendations as if the given preferences were applied. Use before committing any change with non-obvious downstream *price* effects (seasonality, day-of-week, min/max price rules). Each day carries `min_stay` (from the listing's min-stay settings with the request's changes applied) and `min_price`, so a preview also shows minimum-stay and minimum-price effects (verified 2026-12-15). It omits `global_min_stay` and `automatic_rate_posting_enabled`, and doesn't show check-in/check-out days (see step 6 of the Write protocol). Send Preview the full merged preference object, never a single field — see "Schema-default precaution" below.
- `wheelhouse_rmCopyPreferences(listing_id, channel, copy_preferences_from: {listing_id, channel}, copy_custom_rates)` — **destructive**, overwrites the target's entire preference set. `channel` (the target's) and `copy_preferences_from` (the source, as `{listing_id, channel}`) are both required. **`copy_custom_rates` defaults to `true` — omitting it also copies the source's custom rates onto the target.** Always pass it explicitly: `false` unless the client asked for custom rates to be copied too. Carries its own mandatory-confirmation requirement in the tool description: state source and target listings and the exact `copy_custom_rates` value you will send (true/false, i.e. whether custom rates are also copied), and do not call until both are explicitly confirmed. `409` = another request is in progress for the listing, retry after it completes; `422` = validation failed (e.g. the source channel could not be determined). Event/season IDs are listing-scoped — after a copy, rules referencing `seasonal`/`event` IDs on the source may need remapping on the target (see xContext-events-seasons).
- `wheelhouse_rmGetPreferencesChangelog(listing_id, channel, start_date?, end_date?)` — full history of everything recorded against the listing (not just preferences) — use to log/verify what a write actually changed, and to see custom-rate history (not exposed on the Custom Rates read endpoints themselves).

Direct RM API base URL for reference (this skill's own path is the MCP, but the underlying resource is `PUT /preferences/{listing_id}` with `channel` as a query parameter, and `PUT /preferences` with a `listing_preferences` body array for batch — see xContext-preferences-api for the direct variant).

## Rule-array shapes (verified from the live tool schema)

Every rule-array field (`minimum_stay_rules_v3`, `minimum_price_rules_v3`, `maximum_price_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `checkin_checkout.check_in_rules`/`check_out_rules`, `day_of_week.rules`, `last_minute_discount.rules`, `far_future_premium.rules`, `seasonality_adjustment.rules`, `long_term_discounts.weekly_rules`/`monthly_rules`/`rules[LOS-key]`) uses one polymorphic rule shape keyed by `type`. Two families:

**7-type family** — `minimum_price_rules_v3`, `maximum_price_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `checkin_checkout` rules, `day_of_week.rules`:
`global`, `time_based`, `seasonal`, `event`, `monthly`, `day_of_week`, `custom`

**9-type family** — `minimum_stay_rules_v3` and `long_term_discounts` rules only, adds two minimum-stay-specific types:
all 7 above, plus `adjacency` (alias `one_sided_gap`) and `gap`

**Narrower sets** (fewer types allowed — confirm before proposing a type the field doesn't support):
- `last_minute_discount.rules` / `far_future_premium.rules`: 6 types — no `global`.
- `seasonality_adjustment.rules`: **only** `seasonal`, `event`, `monthly`.

Per-type field shape:

- `global`: `{type: "global", value}`. No `day_of_week_values`. At most one per rule set.
- `day_of_week`: `{type: "day_of_week", months?: [1-12], day_of_week_values: [7]}` (required). Index 0 = Sunday.
- `monthly`: `{type: "monthly", months: [1-12] (required), value?}` or `day_of_week_values?` (one or the other, not both). Inside `seasonality_adjustment` only, also takes `step: boolean`, `start_value`, `end_value` — see the interpolation note below.
- `time_based`: `{type: "time_based", days_before?, days_after?, months?, value?}` — at least one of `days_before`/`days_after` required. `days_before` alone = last-minute window; `days_after` alone = far-future window; both = a band (days_before ≥ days_after).
- `seasonal` / `event`: `{type: "seasonal"|"event", id (required), value?}`. `id` references a `custom_date_ranges` entry — see xContext-events-seasons before writing either of these.
- `custom`: `{type: "custom", start_date (required), end_date (required), yearly?: boolean, value (required)}`. Fixed date range — unrelated to `custom_date_ranges`/Events&Seasons despite the similar name.
- `adjacency`/`one_sided_gap` (minimum-stay/long-term-discount only): `{type, days_adjacent (required), adjustment?, day_of_week_adjustments?}`. Negative `days_adjacent` = prior side, positive = subsequent side; on a same-date collision the negative-side rule wins.
- `gap` (minimum-stay/long-term-discount only): `{type, gap_enabled: true (required literal), days_before?, days_after?, gap_flexibility?, value?}`. Applies only to orphan gap nights; `gap_flexibility` can reduce the effective minimum stay but never below `value`.

**`day_of_week_values`/`day_of_week_adjustments` are always length 7.** A `null` entry means "falls through to the next-lower-precedence applicable rule for that day," not zero — use `0` explicitly for an actual zero value.

**`priority` is read-only everywhere.** The schema marks it explicitly: "assigned automatically by the server based on rule type; any value submitted in a request body is ignored." Never read or write it — precedence is entirely type-driven (see hierarchy table below).

### Dials

In the Wheelhouse app each pricing-engine setting has a dial: `0` is the Wheelhouse recommendation (`REC`), one direction favors price and the other occupancy, and `CON`/`AGG` are fixed positions on it. Five settings store a position as `{"type": "DIAL", "value": <whole number>}`:

| Setting | `value` range | What the position means |
|---|---|---|
| `seasonality_adjustment` | `-100` to `100` | Scales the market's seasonal swings by `value` percent; `-100` flattens them. `CON` = `-20`, `AGG` = `20`. |
| `day_of_week` | `-99` to `100` | Moves Friday and Saturday prices by `value` percent on top of the market's pattern. `CON` = `-5`, `AGG` = `5`. |
| `last_minute_discount` | `-100` to `100` | `-100` = `CON`, `0` = `REC`, `50` = `AGG`, `100` turns the discount off. |
| `far_future_premium` | `-100` to `100` | `-100` = `AGG` (no premium), `0` = `REC`, `100` = `CON`. |
| `gap_night` | `-100` to `100` | `-100` prices gap nights at 0.9 × the `REC` price, `-50` = `CON`, `0` = `REC`, `100` = `AGG` (no gap-night discount). |

Two more settings keep their dial in an existing field: **base price** — `base_price_adjustment` = 1 + position/100 (range `-99` to `100`; `15` → `1.15`, `-10` → `0.9` = `CON`); **Local events** — the `global` rule of `demand_sensitivity_rules` has `value` 100 + position (`-20` → `80`).

- **Reads return dials as stored, including ones set in the app.** A fetched `DIAL` is the client's setting: describe it as a position ("day-of-week dial at +15, Fri/Sat 15% above the market pattern"), never as an unknown type, and never reset it to a preset or change its `value` unless asked.
- A value outside the range, or not a whole number, returns `400`.
- **Moving `day_of_week` from `ADJ`/`CUS` to a dial (or a preset) drops its custom `rules`.** If the fetched object has rules, list them in the confirmation as "will be removed".
- When a client says "a bit more aggressive" or "10% higher on weekends", a dial position is usually the closest match; preview it and state the position in words.
- **A base price preset or dial removes a fixed base price.** Setting `base_price_adjustment` (by preset, dial or a full write) on a listing with a fixed `base_price` clears `base_price`, so the listing goes back to following the recommendation (verified 2026-12-15: a dial write changed `base_price` from a fixed value to `null`). If the fetched `base_price` is a number, say in the confirmation that the fixed price will be removed.
- `base_price_conservative` / `base_price_aggressive` in recommendations are still the presets (90% / 110%); for any other position, multiply `base_price_recommended` by `base_price_adjustment`.

### Listing-specific last minute (`curves`)

`last_minute_discount.curves: "inventory"` prices the discount from curves fitted to the listing's market, bedroom count and month of stay instead of the single market curve (**Listing-specific** in the app). `type` still sets the strength. A full write replaces the whole `last_minute_discount` object, so **a write that leaves `curves` out turns Listing-specific off**: keep the fetched `curves` unless the client asked to change it. `wheelhouse_rmPutPreferenceSetting` keeps it (verified 2026-12-15). `curves` is dropped under `CUS`.

### Smoothing

`seasonality_adjustment`, `last_minute_discount` and `far_future_premium` take `smooth`: `true` eases the value between rules instead of stepping at each rule's edge; `false` (also how a stored `null` reads) steps. Keep the fetched `smooth` on every write of these objects unless the client is changing it.

### Historical protections price source

`historical_anchoring_price_source` sets which historical price historical anchoring weighs in: `observed` (the listing's price as Wheelhouse saw it on the channel once the date booked; the default for listings that never chose), `posted` (the price Wheelhouse last posted before it booked) or `posted_with_fallback` (posted where there is one, otherwise observed).

### `day_of_week` types

- `REC` is the market's day-of-week pattern; `CON` and `AGG` adjust it conservatively or aggressively. Sent without `rules`, `CON`/`AGG` store the matching preset rule (so re-saving one can change prices; see Fetch-then-merge).
- `ADJ` keeps the market's pattern and multiplies your `rules` on top of it (values are multipliers: `1.1` = 10% higher).
- `CUS` **replaces** the market's pattern with your `rules`; a day with no rule prices the same as every other day.
- **Default to `ADJ`** when a client asks to raise or lower specific days. Use `CUS` only when the client explicitly wants to drop the market's weekday pattern, and say so in the confirmation. Never change a fetched `type` (e.g. `ADJ` → `CUS`, or a `DIAL` to a preset) unless the client asked: a listing saved as `CUS` before `ADJ` existed now reads back as `ADJ`, which is how it prices. Always preview a `day_of_week` change.
- `seasonality_adjustment` also has `ADJ` (market pattern × your rules) and `CUS`; `last_minute_discount` and `far_future_premium` apply rules only under `CUS`. Rules stored under any other type have no effect.

### Length-of-stay discount sign

What a number means in `weekly_discount`, `monthly_discount` and `long_term_discounts.rules` depends on `supported_settings.long_term_discount_type`:

- `simple`: 0–100, positive = discount (`10` = 10% off).
- `complex`: **signed** — `-10` is a 10% discount and `10` is a 10% **premium**. Write a discount as a negative number.
- `rules`: some of these listings are signed too, and the API doesn't say which. If any stored value is negative, treat the listing as signed; otherwise ask the client to confirm in the Wheelhouse app before writing, and say why.
- In every confirmation, state the result in words ("10% discount on 7+ night stays" / "10% premium"), never as a bare number.

**Interpolation note (verified):** `step: false` linear interpolation (`start_value`/`end_value`) is honored **only** inside `seasonality_adjustment`. The schema description states this explicitly. Don't propose `step: false` interpolation for minimum-price monthly rules or anywhere else — it's accepted by the schema shape but not honored by the pricing engine outside seasonality.

## Rule hierarchy (priority, lowest to highest)

| Priority | Rule type(s) | Notes |
|---|---|---|
| 1 (lowest) | `global` | Whole calendar, at most one |
| 2 | `day_of_week`, `monthly` | Same level; ties broken by specificity |
| 3 | `time_based` | Narrower booking window wins ties |
| 4 | `seasonal` | References a `custom_date_ranges` entry |
| 5 | `event` | References a `custom_date_ranges` entry |
| 6 | `adjacency`/`one_sided_gap` | Minimum-stay only |
| 7 | `gap` | Minimum-stay only |
| 8 (highest, default) | `custom` | One-time (`yearly:false`) beats recurring (`yearly:true`) on tied dates |

**`apply_gap_night_rules_to_overrides`** (default `false`) inverts levels 6-7 vs. 8 for **minimum stays specifically**: `false` (default) means `custom` beats `gap`/`adjacency`; `true` means `gap`/`adjacency` beats `custom`. Check this field on the listing before asserting which rule wins — do not assume the default table order for minimum-stay precedence.

**Before writing any rule**, fetch the current rule set and check for an existing higher- or equal-precedence rule covering the same dates. Surface conflicts to the client rather than silently layering a rule that will be shadowed or that shadows something they rely on.

## Fetch-then-merge — mandatory, no exceptions

`wheelhouse_rmPutPreferences` and `wheelhouse_rmPutPreferencesBatch` are **partial-update at the top level only**. Per the API docs, omitting a field (e.g. not mentioning `minimum_stay_rules_v3`) leaves it unchanged — but the tool schemas declare empty defaults for those same fields, so until that is verified don't rely on it (see the schema-default precaution below). And any field holding a rule array — `minimum_price_rules_v3`, `maximum_price_rules_v3`, `minimum_stay_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `custom_date_ranges`, and the rule arrays nested in `day_of_week`/`last_minute_discount`/`far_future_premium`/`seasonality_adjustment`/`long_term_discounts` — is **completely replaced** on write. This is confirmed verbatim in the live tool description: "individual rules within an array cannot be merged or patched... any rules omitted from an array will be permanently deleted."

So: **always fetch current preferences (`wheelhouse_rmGetPreferences`) before any write that touches a rule-array field, and include every existing rule you want to keep alongside the new one.** There is no partial-array update path. Never construct a rule-array write from only the new/changed rule.

**`checkin_checkout` is replaced as a whole object.** When it's in scope, send the full fetched object — `active`, `auto_adjust`, `check_in_rules` and `check_out_rules` — with the change applied. A request missing either rules array is rejected (`400`), and an omitted `active` is stored as `false`, which silently switches check-in/check-out restrictions off. An empty `check_out_rules` means check-out is unrestricted. Show all four keys in the confirmation.

### Schema-default precaution (needs verification — keep until tested)

The prose above says omitting a field leaves it unchanged, but the MCP tool schemas for `wheelhouse_rmPutPreferences`, `wheelhouse_rmPutPreferencesBatch`, and `wheelhouse_rmPreviewPreferences` (and the OpenAPI PUT/preview body) declare defaults: `[]` for `minimum_stay_rules_v3`, `minimum_price_rules_v3`, `maximum_price_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `custom_date_ranges`; `0` for `min_min_price`, `min_min_stay`, `weekly_discount`, `monthly_discount`; and empty-object defaults for `long_term_discounts` and `occupancy_pacing`. It is **not confirmed** whether any layer fills these in for an omitted field. If one does, a "base price only" write would wipe every rule array and zero the floors, and a preview would show prices as if every rule were gone. Until verified:

- **Always send Preview and PUT the full merged preference object** (the fetched preferences with your change applied, keeping `curves`, `smooth` and any `DIAL` `value` as fetched), never a single field on its own — **except `day_of_week` and `gap_night`: leave those two out unless the client is changing them.** Neither has a declared default, so omitting them is safe, while echoing them back is not: a `day_of_week` stored as `CON`/`AGG` with no `rules` stores the preset rule when re-sent (changing prices the client didn't ask to change), and an echoed `gap_night` returns a warning on every multi-unit write. If `day_of_week` is in scope and the fetched object is `CON`/`AGG` with empty or null `rules`, preview first and tell the client re-saving it applies the preset.
- **After the next real write, verify it:** re-fetch with `wheelhouse_rmGetPreferences` and diff against the pre-write fetch (every field you didn't intend to change should be identical), and check `wheelhouse_rmGetPreferencesChangelog` for unexpected entries.
- **Read-only test to resolve this** (for a maintainer, no writes): on a listing that has min-price rules, call `wheelhouse_rmPreviewPreferences` with only `base_price` set to its current value. Compare the preview prices with `wheelhouse_rmGetPriceRecommendations` and the floors with `wheelhouse_rmGetMinMaxPrices`. If they match, defaults are not being filled in and this precaution can be softened.

## Per-channel setting support — check before proposing, verify after writing

Not every channel (PMS/integration connection — see the lexicon reference for the channel-sense distinction) supports every setting. A setting the channel can't act on is **silently discarded, not stored — the write still returns success.**

- **Before proposing a change:** check `supported_settings` (`{checkin_checkout, min_stays, long_term_discounts, long_term_discount_type}`) on the listing object or preferences object. A `false` value means the write will be dropped even though it succeeds. This is per-account rollout too — two listings on the same channel can differ.
- **After any write** (single, batch, preview, or copy): check the response's `warnings` array. It's present (possibly empty) on every response — no null check needed. Each entry names the setting that wasn't applied and why: `not_supported_by_channel` or `partially_supported_by_channel` (only the unsupported excess was dropped), or `not_supported_for_multi_unit` (the setting **was stored** but has no effect on a multi-unit listing — e.g. `gap_night`; say that, rather than "not applied"). Surface this to the client whenever non-empty — never treat a `200`/`207` as confirmation everything requested actually took effect.

## Write protocol

1. **Resolve ambiguity first** against the shared lexicon reference.
2. **Fetch current preferences** for every listing being written to (`wheelhouse_rmGetPreferences`/`Batch`).
3. **Check `supported_settings`** for the setting(s) being changed.
4. **Check the rule hierarchy** for conflicts with existing rules covering the same dates/scope.
5. **Decompose multi-step intents.** A single request ("open up availability for the long weekend") often implies changes across multiple settings (e.g. minimum stay + check-in/check-out). Surface the complete plan — every setting, current value, and proposed new value — before the first write call.
6. **Use `PreviewPreferences`** before committing changes with non-obvious downstream price effects (seasonality, day-of-week, dials, min/max price rules, minimum stays) so the client can see the projected prices and each day's `min_stay` first — sending the full merged preference object (see the schema-default precaution above). Preview doesn't show check-in/check-out days, so for those changes (and to confirm a minimum-stay change after writing) also explain the rule-hierarchy outcome (which rule will win on which dates, including the `apply_gap_night_rules_to_overrides` check) before the write, then verify after it with `wheelhouse_rmGetMinStayCalendar` (`null` = no rule covers that date) and `wheelhouse_rmGetCheckinCheckout` (`204` = check-in/check-out not configured).
7. **Confirm with the client** before every write, single or batch — this default has no built-in bypass in this skill. If a client explicitly asks to skip per-write confirmation for the rest of the session, that's a session-level choice the client makes explicitly; still log every action taken afterward regardless.
8. **Write**, including every rule you want to retain per the fetch-then-merge rule above, as the full merged preference object (schema-default precaution). For a copy, pass `copy_custom_rates` explicitly.
9. **Check the `warnings` array** on the response and surface any non-empty result to the client.
10. **Log what changed** — listing(s), setting/dates, new value, previous value where retrievable (use `wheelhouse_rmGetPreferencesChangelog` if a written record is wanted).

## `price_model`

`price_model` (`current`/`opt_in`) and `price_model_id` are parameters on `wheelhouse_rmPreviewPreferences` and `wheelhouse_rmGetPriceRecommendations` only. They are **not** a preference you can write, so a request to "switch to the opt-in model" can't be done through this skill: tell the client it's chosen in the Wheelhouse app.

- **Omit both by default.** That prices with the model currently active for the listing, which is what will actually post.
- `current` means the model a listing gets **without a pick of its own** — it can differ from the listing's active model, so don't send it as a "safe default".
- To see a specific or opt-in model, list the choices with `wheelhouse_rmGetPriceModels` and pass `price_model_id`. Don't send `price_model=opt_in` blind: it returns `400` when several opt-in models exist. A `400` on `price_model_id` means the model isn't usable for this listing or its market.
- Label any preview made with a non-active model as "prices under model X, not the listing's active model".

## Listing identification

Every call needs `listing_id` **and** `channel` together, sourced from a prior `wheelhouse_rmGetListings` call — never accept a bare ID without its channel. Two valid pairings exist: the channel listing ID with its actual `channel` value, or the Wheelhouse ID with `channel: "wheelhouse"` literally. Don't mix the two forms in one call.

## Feedback to Wheelhouse

If a Wheelhouse MCP tool or RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Ask before sending.** Show the user the category, endpoint and message, and send only after they say yes; if they say no, drop it. Raise it at a natural pause, never in the middle of a confirm-and-write step. After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer.
- Each user can send 30 items an hour and 100 a day. If this tool returns `429`, stop sending feedback; don't retry.

In this skill, watch especially for:

- A write that returns success, but the re-fetch shows a field you didn't intend to change was cleared or reset (the schema-default precaution above): `bug`, endpoint `PUT /preferences/{listing_id}` (or `PUT /preferences` for batch). Include which fields changed and their before/after values.
- A setting missing after a write with an empty `warnings` array, on a channel whose `supported_settings` says it is supported: `bug`.
- `wheelhouse_rmPreviewPreferences` prices that don't match the recommendations after the same preferences were written: `bug`.
- A rule shape the schema accepts but the write rejects (or the reverse), or a tool description that contradicts the RM API docs: `confusing_docs`.
- A request no preference field can express (for example, the user wants rounding or a pooled occupancy adjustment across several listings): `missing_capability`, no `endpoint`.

## See also

- **xContext-events-seasons** — required reading before writing any `seasonal`/`event`-type rule; covers how `custom_date_ranges` IDs are created, shared across listings, and safely updated.
- **xContext-custom-rates** — for one-off overrides that should win regardless of what these preference rules say.
- **`${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** — terminology ambiguity, load before interpreting any request.
- **xContext-pricelabs-migration** — if the client's vocabulary comes from PriceLabs or another pricing tool ("Customization," "Pricing Profile") rather than general RM language, translate there first.
