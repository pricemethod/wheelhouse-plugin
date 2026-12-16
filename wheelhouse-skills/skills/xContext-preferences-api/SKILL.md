---
name: xContext-preferences-api
description: "Use when a Wheelhouse client wants to change pricing-engine or rule-hierarchy settings via a script calling the RM API directly (X-Integration-Api-Key), outside a live chat turn -- e.g. a scheduled job, or their own backend. Covers the same settings as xContext-preferences (base price, seasonality, day-of-week, min/max price, min stay, demand sensitivity, historical anchoring, check-in/check-out, long-term discounts, occupancy pacing) but for unattended/scripted writes. Always dry-run by default: fetches current state, computes the change, and prints a diff -- an actual write only happens with an explicit --apply flag the client sets themselves after reviewing the diff. Trigger on \"write a script to update preferences,\" \"automate a preference change,\" \"set this via the API key,\" or any preferences write that needs to run without Claude in the loop. Use xContext-preferences instead for an interactive chat-turn change via the connected MCP."
---

# xContext-preferences-api (direct RM API)

Guidance for scripts that write listing preferences directly against the RM API with an `X-Integration-Api-Key`, outside a live chat turn. This is the unattended sibling of xContext-preferences — same settings, same rule-hierarchy and fetch-then-merge facts, different safety model because there's no one to confirm a write in real time. The settings table, rule-array shapes, rule hierarchy, and `supported_settings`/`warnings` behavior are reproduced in full below, not just cross-referenced — a session generating or debugging a script may never open the sibling MCP skill, and getting any of these wrong produces a rule that's silently shadowed, a silently dropped setting, or a silently deleted rule array, none of which a script can catch on its own unless this content is built in.

**Before generating or running any script, check `${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** for terminology ambiguity in the client's request — the same risk applies whether the write happens in a chat turn or a script.

## Why this isn't just xContext-preferences with a different auth header

xContext-preferences' safety model is "confirm before every write, in the conversation, right now." A script has no conversation and no "right now" — it runs on a schedule or from the client's own backend, potentially while no one is watching. Silently replicating the MCP skill's write behavior in unattended form would mean live preference changes happening with nobody able to catch a mistake before it posts. That's exactly the risk the MCP skill's confirm-before-write pattern exists to prevent, and a script can't ask a question and wait for an answer.

**The replacement: dry-run by default, explicit `--apply` to write.** Every script this skill produces:

1. Fetches current preferences for the target listing(s).
2. Computes the proposed new state (including the fetch-then-merge rule-array assembly — see below).
3. Prints a clear diff: setting name, current value, proposed value, per listing — plus the exact JSON request body that would be sent (see "Fetch-then-merge in script form").
4. **Stops there** unless invoked with `--apply`.
5. Only with `--apply` does it perform the actual `PUT`, and even then it re-prints what it's about to write immediately before the request.

No unattended run of a script built from this skill ever writes without the client themselves having set `--apply` — which means a client wiring this into a scheduled job is explicitly opting into unattended writes for whatever the script's own logic decides to change, and should be told that plainly when the script is handed over.

## Base URL, auth, endpoints (verified against the live RM API docs)

- **Base URL:** `https://api.usewheelhouse.com/ss_api/v1`
- **Auth header:** `X-Integration-Api-Key: <key>`.
- **API key:** before writing the script, ask the client where it will run, and use the method that fits. An environment variable (e.g. `WHEELHOUSE_RM_API_KEY`) suits servers, containers, CI and most schedulers. A key file read from a path the client passes in (e.g. `--key-file path/to/key`) suits a desktop or a synced working folder. Support the one they choose; if they aren't sure, support both, checking the environment variable first and then the key file, and stop with a plain error if neither is set. Never take the key itself as a command-line value, never ask the client to paste it into chat, never print or log it, and never hardcode it in a script. Keep a key file out of version control.
- **Read-only keys:** allow `GET`/`HEAD`/`OPTIONS` and non-mutating `POST` (preview) only. `PUT`/`DELETE` return `403`. If a script hits `403` on the actual write step, tell the client plainly: their key may be read-only, and point them to Account → API Key in the Wheelhouse app to check or generate a read-write key. (A `403` inside a batch write's `errors[]` tuple is different — a per-listing access refusal, e.g. a restricted editor; see "Batch results".)
- **Single-listing write:** `PUT /preferences/{listing_id}?channel={channel}`
- **Batch write:** `PUT /preferences?channel={channel}`, body `{"listing_preferences": [{listing_id, ...fields}, ...]}`. Response: `updated_preferences[]` (one full preferences object per listing that succeeded, each with its own `warnings` array) plus, on `207` (some failed) or `424` (all failed), `errors[]` — each error a positional tuple `[listing_id, message, http_code]` (e.g. `["1234567890", "Listing not found", 404]`). See "Batch results" below.
- **Preview (non-mutating, safe to call even without `--apply`):** `POST /preferences/{listing_id}/preview?channel={channel}`
- **Read (single):** `GET /preferences/{listing_id}?channel={channel}`
- **Read (batch):** `GET /preferences?channel={channel}&listing_ids[]=A&listing_ids[]=B` — the brackets are required. A key repeated without brackets (`listing_ids=A&listing_ids=B`) keeps only its **last** value, so only one listing comes back; omitting `listing_ids` returns an empty array (it never defaults to all listings). No pagination — every matched listing comes back in one response. URL-encode each ID, and if your HTTP library builds the query string from a dict/list, make sure it emits the literal `listing_ids[]` key name for every value. **Before merging anything, check that every requested ID came back** (compare the set of requested IDs to the set of `listing_id`s in the response) and abort with a non-zero exit naming the missing IDs otherwise — a bracket mistake returns only the last listing, and merging against that would silently plan (and with `--apply`, write) the change for one listing while looking like a successful batch run.

Auth, transport, and the confirmation-replacement mechanism (dry-run/`--apply`) are the only things that actually differ from xContext-preferences. Everything else below — listing identification, the settings table, rule-array shapes, the rule hierarchy, and `supported_settings`/`warnings` — is identical to that skill and reproduced here in full rather than cross-referenced.

## Listing identification (identical to xContext-preferences, reproduced here)

Every call needs `listing_id` **and** `channel` together, sourced from a prior `GET /listings` call — never accept a bare ID without its channel. Two valid pairings: the channel listing ID with its actual `channel` value, or the Wheelhouse ID with `channel=wheelhouse` literally. Don't mix the two forms in one call — a Wheelhouse ID sent without `channel=wheelhouse`, or a channel listing ID sent with it, returns `404`.

## Settings this skill covers (identical to xContext-preferences, reproduced here)

| UI Group | Setting | API field(s) |
|---|---|---|
| Pricing Engine | Base price | `base_price`, `base_price_adjustment` |
| Pricing Engine | Seasonality | `seasonality_adjustment` |
| Pricing Engine | Day of week | `day_of_week` (see "`day_of_week` types") |
| Pricing Engine | Last minute | `last_minute_discount` (incl. `curves`, `smooth`) |
| Pricing Engine | Far future | `far_future_premium` |
| Pricing Engine | Gaps & Adjacencies (pricing) | `gap_night` — pricing-only, distinct from the `gap`/`adjacency` rule *types* under Minimum Stays |
| Pricing Engine | Local events (formerly "Demand sensitivity") | `demand_sensitivity_rules` |
| Model Weights | Historical protections (formerly "Historical anchoring") | `historical_anchoring_rules`, `historical_anchoring_mode`, `historical_anchoring_price_source` (`observed` default / `posted` / `posted_with_fallback`) |
| Operations | Asking Rate (+Est. Fees) | `fee_adjustments` (`total_fee_percentage`, `auto_update`) — replaced as a whole object |
| Limits | Maximum prices | `maximum_price_rules_v3` |
| Limits | Minimum prices | `minimum_price_rules_v3`, `min_min_price` (absolute floor) |
| Operations | Minimum stays | `minimum_stay_rules_v3`, `min_min_stay` (absolute floor), `min_stays_enabled` |
| Operations | Length of stay pricing | `long_term_discounts`, `weekly_discount`, `monthly_discount` — **sign depends on the listing**, see "Length-of-stay discount sign" |
| Calendar Pacing | Occupancy pacing | `occupancy_pacing` |
| Configuration | Events & Seasons | `custom_date_ranges` — see xContext-events-seasons-api before writing here |
| (top-level) | Check-in/check-out | `checkin_checkout` (`active`, `auto_adjust`, `check_in_rules`, `check_out_rules`) — **the whole object is replaced**, see Fetch-then-merge |
| (top-level) | Automatic rate posting | `automatic_rate_posting_enabled` |
| (read option) | Price model | `price_model` / `price_model_id` — **not a stored preference**, only a parameter on preview and recommendation reads. Omit both by default (that prices with the listing's active model, which is what posts). `current` means the model a listing gets without a pick of its own and can differ from its active model. For a specific model, list `GET /price_models` and pass `price_model_id`; `price_model=opt_in` returns `400` when several opt-in models exist. A script can't switch a listing's model: that's done in the Wheelhouse app. |

## Rule-array shapes (identical to xContext-preferences, reproduced here)

Every rule-array field uses one polymorphic rule shape keyed by `type`. Two type families:

- **7-type family** (`minimum_price_rules_v3`, `maximum_price_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `checkin_checkout` rules, `day_of_week.rules`): `global`, `time_based`, `seasonal`, `event`, `monthly`, `day_of_week`, `custom`.
- **9-type family** (`minimum_stay_rules_v3` and `long_term_discounts` rules only): all 7 above, plus `adjacency` (alias `one_sided_gap`) and `gap`.
- **Narrower sets** — check before generating a rule of a type the field doesn't support: `last_minute_discount.rules`/`far_future_premium.rules` allow 6 types (no `global`); `seasonality_adjustment.rules` allows **only** `seasonal`, `event`, `monthly`.

Per-type shape a script must build correctly:

- `global`: `{type: "global", value}`. At most one per rule set.
- `day_of_week`: `{type: "day_of_week", months?: [1-12], day_of_week_values: [7]}` (index 0 = Sunday).
- `monthly`: `{type: "monthly", months: [1-12] (required), value?}` or `day_of_week_values?` (not both). Inside `seasonality_adjustment` only, also takes `step: boolean`, `start_value`, `end_value` — `step: false` interpolation is honored **only** here, despite being schema-legal on other rule-array fields too.
- `time_based`: `{type: "time_based", days_before?, days_after?, months?, value?}` — at least one of `days_before`/`days_after` required. `days_before` alone = last-minute; `days_after` alone = far-future; both = a band.
- `seasonal`/`event`: `{type: "seasonal"|"event", id (required), value?}` — `id` references a `custom_date_ranges` entry; get this from xContext-events-seasons-api before generating either.
- `custom`: `{type: "custom", start_date (required), end_date (required), yearly?: boolean, value (required)}` — unrelated to `custom_date_ranges` despite the similar name.
- `adjacency`/`one_sided_gap` (minimum-stay/long-term-discount only): `{type, days_adjacent (required), adjustment?, day_of_week_adjustments?}`. Negative = prior side, positive = subsequent side; negative wins a same-date collision.
- `gap` (minimum-stay/long-term-discount only): `{type, gap_enabled: true (required literal), days_before?, days_after?, gap_flexibility?, value?}`. Orphan gap nights only.

`day_of_week_values`/`day_of_week_adjustments` are always length 7; a `null` entry falls through to the next-lower-precedence rule for that day, not zero. **`priority` is read-only everywhere** — never generate or set it; the server assigns it from `type` and ignores any submitted value.

### Dials, curves and smoothing (identical to xContext-preferences)

- `seasonality_adjustment`, `day_of_week`, `last_minute_discount`, `far_future_premium` and `gap_night` can be `{"type": "DIAL", "value": <whole number>}`; `0` = `REC`. Ranges: `day_of_week` `-99`..`100`, the others `-100`..`100` (outside → `400`). Base price dial = `base_price_adjustment` 1 + position/100 (`-99`..`100`); Local events dial = `demand_sensitivity_rules` `global` value 100 + position. See xContext-preferences "Dials" for what each position means.
- `PUT /preferences/{listing_id}/{setting}` with `{"type": "DIAL", "value": n}` (or a preset) sets one of those five plus `base_price_adjustment`; it keeps `last_minute_discount.curves`. Moving `day_of_week` to a dial or preset drops its `rules` (verified 2026-12-15): print them as removed in the dry-run. Likewise a base price preset or dial clears a fixed `base_price` (verified 2026-12-15): if the fetched `base_price` is a number, print "fixed base price removed" in the dry-run.
- Treat a fetched `DIAL` as the client's setting: never reset it unless asked. Print positions in words in the dry-run.
- `last_minute_discount.curves: "inventory"` = Listing-specific. A body that rewrites `last_minute_discount` without `curves` turns it off: copy the fetched `curves`. Same for `smooth` on seasonality / last minute / far future.
- Preview returns `min_stay` and `min_price` on each day, so the dry-run can show min-stay effects too.

### `day_of_week` types (identical to xContext-preferences)

- `REC` is the market's day-of-week pattern; `CON`/`AGG` adjust it. Sent without `rules`, `CON`/`AGG` store the matching preset rule.
- `ADJ` keeps the market's pattern and multiplies your `rules` on top (`1.1` = 10% higher). `CUS` **replaces** the market's pattern with your `rules`.
- Never turn a fetched `DIAL` into a preset or `ADJ`/`CUS` unless asked. Generate `ADJ` when the client wants to raise or lower specific days; `CUS` only when they explicitly want to drop the market pattern (say so in the dry-run). Never change a fetched `type` unless asked: a listing saved as `CUS` before `ADJ` existed reads back as `ADJ`.
- `seasonality_adjustment` also has `ADJ` and `CUS`; `last_minute_discount` / `far_future_premium` apply rules only under `CUS`.

### Length-of-stay discount sign (identical to xContext-preferences)

Read `supported_settings.long_term_discount_type` before generating `weekly_discount`, `monthly_discount` or `long_term_discounts.rules` values:
- `simple`: 0–100, positive = discount.
- `complex`: **signed** — `-10` = 10% discount, `10` = 10% **premium**. Write a discount as a negative number.
- `rules`: may be signed; the API doesn't say which. If any stored value is negative, treat it as signed; otherwise stop and ask the client to confirm in the Wheelhouse app.
- The dry-run diff states each value in words ("10% discount on 7+ nights" / "10% premium"), never as a bare number.

## Rule hierarchy (identical to xContext-preferences, reproduced here — get this wrong and a script writes a rule that's silently shadowed or silently shadows something the client relies on)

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

**`apply_gap_night_rules_to_overrides`** (default `false`) inverts levels 6-7 vs. 8 for **minimum stays specifically**: `false` means `custom` beats `gap`/`adjacency`; `true` means the reverse. A script must read this field off the fetched listing before asserting which rule wins in a dry-run diff — never assume the default table order for minimum-stay precedence.

**Before generating any write, fetch the current rule set and check for an existing higher- or equal-precedence rule covering the same dates.** Surface conflicts in the dry-run diff rather than silently emitting a rule that will be shadowed or that shadows something already in place.

## `supported_settings` and `warnings` (identical to xContext-preferences, reproduced here)

Not every channel (PMS/integration connection) supports every setting. A setting the channel can't act on is **silently discarded on write — the request still returns success.**

- **Before generating a write:** check `supported_settings` (`{checkin_checkout, min_stays, long_term_discounts, long_term_discount_type}`) on the fetched listing/preferences object. A `false` value means the write would be dropped even though it succeeds — the dry-run diff must flag this explicitly for any in-scope setting rather than proceeding silently.
- **After any real write:** check the response's `warnings` array (present, possibly empty, on every response — no null check needed). Each entry names the setting that wasn't applied and why (`not_supported_by_channel`, `partially_supported_by_channel`, or `not_supported_for_multi_unit` — that last one means the setting **was stored** but has no effect on a multi-unit listing, e.g. `gap_night`). Print this and treat a non-empty result as a partial-failure condition worth a non-zero exit or an explicit log flag, not something a `200` status silently absorbs.

## Rate limiting (script-specific concerns) — read the ceiling live, never hardcode it

The request-rate ceiling has already changed once (an earlier 20/min raised to the current 60/min), and Wheelhouse is evaluating adding a **token-level** limit alongside or instead of the request-count one. This section is deliberately written so the *mechanism* stays correct regardless of what the number is or how many dimensions it has — a script (or this skill) that bakes in "60/min" as a fact keeps working right up until Wheelhouse changes it again, and then fails silently: under-throttling with no error, or over-cautiously backing off for no reason.

- **Never hardcode a specific requests-per-minute number** into a script's pacing logic or its printed warnings. Read `X-RateLimit-Limit` off the most recent response and use *that* live value for both pacing decisions and any user-facing message ("this would make approximately N calls against a current limit of **M**/min") — never print a fixed number a script author typed in once.
- **Read whichever rate-limit-shaped headers are actually present, not just the three named here.** As of this writing, every response — not just `429`s — carries `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` (Unix timestamp); a `429` additionally carries `Retry-After`. A script iterating over many listings should check `X-RateLimit-Remaining` and pace itself proactively rather than waiting for a `429`. If a token-level dimension ships, expect it as *additional* headers (an unconfirmed but plausible shape: something like `X-RateLimit-Tokens-Limit`/`X-RateLimit-Tokens-Remaining`), not a replacement for the request-count ones — parse known header names defensively (a missing header just skips that check, never a crash), and log any `X-RateLimit-*`-shaped header the script doesn't recognize, so a new dimension shows up as a visible log line the next time this skill or its scripts get revisited, instead of a silent gap.
- **On `429`:** prefer the `Retry-After` header (the server's actual reset time) over a computed backoff delay whenever it's present. Fall back to exponential backoff (1s → 2s → 4s → ... capped at 60s, ±10-20% jitter — this 60-second cap is an unrelated, arbitrary backoff convention, not the same "60" as the request-per-minute ceiling above) only when `Retry-After` is absent.
- **Batching:** for more than a handful of listings, use the batch endpoint (`PUT /preferences`) rather than looping single-listing PUTs (except for restricted-editor listings, which the batch endpoint rejects — see "Batch results" below). Before a large batch's *projected* apply step, read the current `X-RateLimit-Limit` (already available from a prior `GET` made during the dry-run's fetch step) and warn the user in terms of that live number, never a string baked into the script: "this would make approximately N API calls against a current limit of M/min."
- **If a token-level limit ships**, treat it as an additional constraint to satisfy, not a reason to stop watching the request-count one — a script may need to pace against both at once. There's nothing to build against it yet; the actionable step today is simply not hardcoding today's numbers anywhere in a script or its output.

## Fetch-then-merge in script form

Same rule as xContext-preferences: any rule-array field (`minimum_price_rules_v3`, `maximum_price_rules_v3`, `minimum_stay_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `custom_date_ranges`, and the arrays nested in `day_of_week`/`last_minute_discount`/`far_future_premium`/`seasonality_adjustment`/`long_term_discounts`) is **fully replaced** on `PUT`, never merged server-side. A script must:

1. `GET` current preferences.
2. Build the new array in memory: existing rules the client wants to keep, plus the new/changed rule(s), minus any the client explicitly wants removed.
3. Diff *that assembled array* against the current one when printing the dry-run output — a client reviewing the diff needs to see "rule X unchanged, rule Y added, rule Z would be dropped if you don't keep it," not just "array replaced."
4. Never assemble a rule-array write from only the new rule — this is the single most common way an unattended script silently deletes a client's existing rules, and it's worse here than in the interactive skill because there's no confirmation step to catch it before it posts.

**`checkin_checkout` is replaced as a whole object.** When it's in scope, send the full fetched object — `active`, `auto_adjust`, `check_in_rules` and `check_out_rules` — with the change applied, and show all four keys in the dry-run. A body missing either rules array is rejected (`400`); an omitted `active` is stored as `false`, silently switching check-in/check-out off. An empty `check_out_rules` means check-out is unrestricted.

**`day_of_week` and `gap_night`:** include them only when the client is changing them. If `day_of_week` is in scope and the fetched object is `CON`/`AGG` with empty or null `rules`, sending it stores the preset rule and can change prices: call `POST /preferences/{id}/preview` and print the price change in the dry-run.

**Build the request body as a plain dict/JSON object, never from a generated client or model class.** The OpenAPI PUT body declares defaults — `[]` for every rule array (`minimum_stay_rules_v3`, `minimum_price_rules_v3`, `maximum_price_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`, `custom_date_ranges`), `0` for `min_min_price`, `min_min_stay`, `weekly_discount`, `monthly_discount`, and empty objects for `long_term_discounts` and `occupancy_pacing`. Clients generated from that schema (openapi-generator, pydantic models, etc.) often serialize those defaults for fields you never set, which would replace stored rule arrays with empty ones and zero the floors. So the body must contain **only the keys being changed** — each rule-array key carrying its full merged array from steps 1–2 — and nothing else. The dry-run must print **the exact JSON body that will be sent** (per listing for a batch), not just the human-readable diff, so the client can see no unintended key is in it; `--apply` re-prints that same body immediately before the request.

## Batch results — `207`/`424`, error tuples, per-listing warnings, restricted editors

A batch `PUT /preferences` reports per-listing outcomes, so its HTTP status alone doesn't tell a script whether the run succeeded:

- **`200`:** all succeeded. Still read `warnings` on every entry of `updated_preferences[]` (see `supported_settings` and `warnings` above).
- **`207` (some failed) / `424` (all failed):** treat both as failures — exit non-zero. Print every entry of `errors[]`, each a positional tuple `[listing_id, message, http_code]` (strings first, integer status last — e.g. `404`, `403`, `423`, `406`, `409`, `500`), and print every non-empty per-listing `warnings` array from `updated_preferences[]`, naming the listing. On a `207`, the listings in `updated_preferences[]` **were written** — log them as applied, and never blindly re-run the whole batch to "retry" (re-fetch first so the retry is rebuilt against current state).
- **Restricted editors:** a user with *restricted editor* access to a shared listing can't make bulk updates. Such a listing comes back in `errors[]` with `http_code` `403` (here the 403 is per-listing access, not a read-only key) however many listings the batch names. For those listings the script should offer a **single-listing fallback**: one `PUT /preferences/{listing_id}?channel={channel}` per listing, with the same plain-dict body already shown in the dry-run. The fallback is still behind `--apply`: in a dry run, print which listings would need it; with `--apply`, either perform it only when the client has also opted in (e.g. a `--single-put-fallback` flag) or print the exact follow-up command to run — never quietly switch endpoints mid-run without the client having chosen it.

## Custom_date_ranges / seasonal / event rules

If the script's change touches a `seasonal`/`event`-type rule or the `custom_date_ranges` array itself, defer to xContext-events-seasons-api for the ID-resolution protocol (blank-ID-on-definition-change vs. reuse-ID-on-value-only-change) before generating the write. Getting this wrong in an unattended script is worse than in a chat turn — there's no one to catch a newly-forked ID silently orphaning a rule that used to be shared across listings.

## Script structure (recommended shape)

```
usage: preferences_update.py [--apply] [--send-feedback DRAFT.json] [--listing LISTING_ID] [--channel CHANNEL] [--config path/to/change.json]
```

- `--config` (or equivalent) describes the intended change declaratively — which listing(s), which setting(s), which rule(s) to add/modify/remove — rather than hardcoding the change in the script body. This keeps the dry-run diff meaningful across repeated runs and makes the change auditable/reviewable before `--apply` as a file, not just console output.
- Default (no `--apply`): fetch, compute, print diff, exit 0. Never touch the network with a mutating call.
- `--apply`: repeat the fetch (state may have changed since an earlier dry-run — never reuse a stale fetch across a dry-run/apply pair run at different times), recompute the diff, print it, then perform the write(s).
- Exit non-zero and print the specific problem on: `403` (read-only key), a batch read that didn't return every requested listing ID, a batch write returning `207`/`424` (print each `[listing_id, message, http_code]` error tuple), a `supported_settings: false` for a setting in scope, or a `warnings` array entry after write — don't silently succeed while a setting was actually dropped by the channel.
- Log every applied write (listing, setting, previous value, new value, timestamp) to a file beside the script's output, not just stdout, so there's a record for a scheduled/unattended run nobody watched live.

## Running from a scheduled/unattended task

Whatever runs the schedule (cron, Windows Task Scheduler, a CI job, a cloud function, or an AI client's scheduled tasks), each run must be able to reach the API key, the `--config` file and the log location on its own: nothing from an earlier run or chat carries over. Some clients grant a scheduled run access to a local folder only when it asks again each time (for example, Claude's Cowork mode re-mounts the folder with `request_cowork_directory` as the run's first step); follow whatever the client requires. **If the key, the config or the folder isn't available, the script must stop and report that plainly rather than proceed** -- never let a missing `--config` fall through to a default that looks like success. This skill writes to Wheelhouse, so a missing file is never a safe condition to guess past.

## Feedback to Wheelhouse

If a Wheelhouse RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Scripts never send feedback on their own.** When a call fails or returns something the docs don't explain, the script stops as described above and also prints a `FEEDBACK DRAFT` block (`category`, `endpoint`, `listing_id`, `message`) built from the request and response, with the API key and any personal data left out. Feedback goes to Wheelhouse only after the user has read the draft and said yes: in a chat session with the Wheelhouse MCP connected, send it with `wheelhouse_rmPostFeedback`; otherwise the script's `--send-feedback <draft.json>` mode posts it to `POST /feedback` (same base URL and `X-Integration-Api-Key` header, key read the same way as the script's other calls; read-only keys are accepted). An unattended run only saves the draft next to its log for the user to review.
- After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer. Each user can send 30 items an hour and 100 a day; on a `429` from `/feedback`, stop sending feedback and don't retry.

In this skill, watch especially for:

- A write that returns success, but the re-fetch shows a field the script didn't intend to change was cleared or reset: `bug`, endpoint `PUT /preferences/{listing_id}` (or `PUT /preferences` for batch). Include which fields changed and their before/after values.
- A setting missing after a write with an empty `warnings` array, on a channel whose `supported_settings` says it is supported: `bug`.
- A `207`/`424` batch response without the per-listing detail the docs describe, or rate-limit headers missing or inconsistent with the docs: `bug`.
- A rule shape the schema accepts but the write rejects (or the reverse): `confusing_docs`.

## See also

- **xContext-preferences** — the interactive MCP sibling; same settings table, rule shapes, and hierarchy table, reproduced above for the scripted case, with the full interactive write protocol and rationale there.
- **xContext-events-seasons-api** — required before writing any `seasonal`/`event` rule type from a script.
- **xContext-custom-rates-api** — for one-off date-range overrides instead of engine-level rules.
- **`${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** — terminology ambiguity, load before generating any script from a client request.
