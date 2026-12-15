---
name: xContext-events-seasons-api
description: Use when a Wheelhouse client wants a script calling the RM API directly (X-Integration-Api-Key) to create, rename, redate, or otherwise change a Season or Event (custom_date_ranges) or a rule referencing one, outside a live chat turn. Covers the same id-sharing model and blank-id protocol as xContext-events-seasons but for unattended/scripted writes -- dry-run by default, prints the full id-migration plan, only writes with an explicit --apply flag. Trigger on "script a season update," "automate an event redate," or any Events & Seasons write that needs to run without Claude in the loop. Use xContext-events-seasons instead for an interactive chat-turn change via the connected MCP.
---

# xContext-events-seasons-api (direct RM API)

Unattended sibling of xContext-events-seasons. Same `custom_date_ranges` two-layer model, same id-sharing behavior, same blank-id protocol — reproduced in full below (see "The two-layer model" and "Decision quick-reference"), not just cross-referenced, because a session generating or troubleshooting a script may never open the sibling file, and getting the id-lifecycle decision wrong here is worse than a bad value: it can silently detach a listing from an Event/Season other listings share by id, or leave a rule pointing at nothing. What differs for a script, beyond that reproduced content, is auth/transport and the confirmation-replacement mechanism below.

**Before generating any script, check `${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** for terminology ambiguity in the client's request.

## Why this needs its own dry-run discipline, specifically

Events & Seasons writes carry a risk the other two write surfaces (preferences, Custom Rates) don't: **the blank-id protocol changes the identifier itself**, not just a value. An unattended script that gets rule-value-only vs. definition-change wrong doesn't just write a bad number — it can silently detach listings from an Event/Season they share by id (so future UI bulk edits of it skip them), or leave a rule pointing at an id that no longer has a matching `custom_date_ranges` entry (an orphaned reference), and nothing about the write itself fails or errors when this happens. This is exactly the kind of mistake that's cheap to catch in a printed diff and expensive to catch after the fact across a client's whole portfolio.

**Dry-run by default, explicit `--apply` to write** — same mechanism as xContext-preferences-api:

1. Fetch full current preferences for every listing in scope.
2. Determine whether the requested change is rule-value-only or a definition change (same decision table as the interactive skill).
3. For a definition change, enumerate **every** rule across every in-scope listing that references the id being changed, walking every reference path listed under "Where `seasonal`/`event` rules can live" below (not just one example array) — this is the step most worth getting right in dry-run output, since it's the part a client can't easily verify by eye afterward.
4. Print the full plan: which `custom_date_ranges` entries change, whether existing ids are reused or a blank-id migration will mint new ones, which rules (by reference path) will be migrated to the new id vs. left as-is, and — for any blank-id redate/rename — the **listings that will be detached from the shared Event/Season** (no longer included in its future UI bulk edits).
5. Stop there without `--apply`.
6. With `--apply`: re-fetch (state may have shifted since the dry-run), re-derive the plan, execute the sequence (definition PUT → read the assigned id straight off that PUT's response body → rule-migration PUT), and print exactly what happened including the actual new id values assigned by the server.

Never let a script guess an id client-side and write it in place of the server-assigned one unless the client explicitly asked for that (see xContext-events-seasons's note on this) — the default path is always create-then-read-back. **Live-tested 2026-09-15** (a `hypothetical`-channel test listing): the "read-back" step is a single response parse, not a second network call — `PUT /preferences/{listing_id}` returns the full updated preferences object, and a newly-created `custom_date_ranges` entry's server-assigned id (a UUID) is present in that same response body. A script does not need a follow-up `GET` to learn the id, which also means one fewer call against the 60/min rate limit per create-then-reference sequence. A follow-up `GET` is still worth doing if the script wants to confirm persistence independently, but it's a verification step, not a requirement for obtaining the id.

## The two-layer model (identical to xContext-events-seasons, reproduced here)

- **Layer 1 — `custom_date_ranges`:** the named date-range definition, inside a listing's preferences (`custom_date_ranges` array on `GET`/`PUT /preferences/{listing_id}`). Shape:

  ```
  {
    id?: string,                 // omit only when creating new -- server assigns one
    name: string,                // required
    type: "event" | "seasonal",  // required
    yearly: boolean,              // required
    date_ranges: [                // required, supports multiple ranges per entry
      { start_date: string (ISO date, required), end_date: string (ISO date, required) }
    ]
  }
  ```

  `id` is optional on write but always returned as a string on read. Preserve the existing `id` when updating an entry to keep it linked to what it already means; omit only when creating new. Treat `id` as a string throughout in a script, even though rule `id` fields accept both string and integer for backward compatibility.

  **Live-tested 2026-09-15** (a `hypothetical`-channel test listing): confirmed the assigned id comes back directly in the create PUT's own response body (see the dry-run steps above for the call-count implication) — verified by writing a throwaway test entry, reading its assigned id off the response, then cleaning it up with a second PUT and re-reading to confirm the listing reverted to its pre-test state.

- **Layer 2 — the referencing rule:** a `seasonal`- or `event`-type entry inside one of the reference paths listed below, shaped `{type: "seasonal"|"event", id, value | day_of_week_values}` — `value` **or** `day_of_week_values` (7 entries, index 0 = Sunday), never both; a script must handle both forms when reading and migrating rules. `priority` is read-only and server-assigned (ignored if submitted) — omit it from rules the script writes. The rule's `id` must match a `custom_date_ranges` entry's `id` — a script cannot tell what dates or name an existing rule corresponds to from the rule object alone; always fetch full preferences first.

**Where `seasonal`/`event` rules can live (verified against the OpenAPI spec)** — hard-code these reference paths and walk all of them for both the id-migration plan and orphaned-reference detection:

- Top-level rule arrays: `minimum_price_rules_v3`, `maximum_price_rules_v3`, `minimum_stay_rules_v3`, `demand_sensitivity_rules`, `historical_anchoring_rules`
- `checkin_checkout.check_in_rules`, `checkin_checkout.check_out_rules`
- `long_term_discounts.rules` (an object keyed by length-of-stay threshold, e.g. `"7"`, `"28"` — walk every key's array), plus the deprecated `long_term_discounts.weekly_rules` / `long_term_discounts.monthly_rules`
- Nested `.rules` arrays under `last_minute_discount`, `far_future_premium`, `seasonality_adjustment`, and `day_of_week` (rules apply under `type` `"ADJ"` or `"CUS"` for `day_of_week` and `seasonality_adjustment`, and under `"CUS"` for the other two; on an `ADJ` listing these rules are live, so migrate them like any other); any of these objects may be `null`

**id sharing:** each listing stores its own copy of every Event or Season it belongs to, and entries for the same event/season **share the same `id` across listings — that shared `id` is what links them and enables bulk adjustments in the Wheelhouse UI** (confirmed in the API spec). Writing a listing's entry with a new or changed `id` (including a blank-id rewrite) means that listing's entry is **no longer linked** to the others and won't be included in future UI bulk edits of the original Event or Season. Rules referencing an id are always listing-scoped even when the `custom_date_ranges` id is shared. A script iterating over a client's whole portfolio must not assume writing one listing's entry is safe to treat as authoritative for any other listing sharing the same id.

**Portfolio-wide same-id mode (unverified — needs a test before relying on it):** to redate/rename an Event/Season for **every** listing sharing the id while preserving the link, the alternative to blank-id is to keep the existing `id` and write the new definition to each sharing listing (batch `PUT /preferences`). The spec confirms the linkage but does not document what happens when an existing id is resubmitted with new dates/name, so this path must be verified first (e.g. two `hypothetical` listings sharing an id: write new dates with the same id to both, confirm via `GET /preferences?listing_ids[]=...`, then check the UI still groups them). A script may offer it only as an explicit, opt-in config mode carrying that caveat — never as the default.

## Decision quick-reference (identical to xContext-events-seasons, reproduced here — this is the table a script must encode directly, not just point at)

| Client wants... | Reuse existing `id`? | Notes |
|---|---|---|
| Different price/stay value, same season/event | Yes | Rule-value-only change — affects only the listing being written |
| Rename only, dates unchanged (this listing only) | No — blank-id protocol | Name is part of the definition. Detaches the listing from the shared Event/Season — list it under "detached" in the dry-run |
| Redate (dates or `yearly` flag change) (this listing only) | No — blank-id protocol | Even if not currently shared with other listings. Detaches the listing from the shared Event/Season — list it under "detached" in the dry-run |
| Redate/rename for **every** listing sharing the id | Yes — keep the id and write the new definition to each sharing listing, preserving the link | **Unverified** portfolio-wide same-id mode — opt-in only, pending the test described above |
| New season/event from scratch | N/A — omit `id` on creation | Two sequential writes (create, then reference) unless the script assigns the id client-side and accepts responsibility for its uniqueness |
| Delete a season/event | Omit the entry from `custom_date_ranges` on next write | Fetch-then-merge applies — check first whether any rule (at any of the reference paths above) still references its id; a dangling reference should be flagged in the dry-run output, not left pointing at nothing |

Classify the requested change against this table **before** deciding anything about ids — a rule-value-only change never touches the id, and running a blank-id migration for one anyway is the single most common way this skill's automation goes wrong.

## Placement — is this actually a `seasonal`/`event` entry, or something else? (condensed from xContext-events-seasons)

- Single recurring month → `monthly` rule, not a Season — doesn't touch this skill.
- Recurring annual period with its own identity → `seasonal`, tied to a Season entry.
- Named one-off or recurring specific event → `event`, reusing an existing entry if the dates already match one rather than creating a duplicate.
- Truly one-off date range with no recurring identity → `custom` rule — doesn't touch this skill at all.
- Before generating a new entry, check whether an existing one already covers the same or overlapping dates; flag an apparent near-duplicate in the dry-run output rather than silently creating one.

## Endpoints

Same as xContext-preferences-api — `custom_date_ranges` is a field within the preferences object, not a separate resource:

- **Read:** `GET /preferences/{listing_id}?channel={channel}`
- **Single-listing write:** `PUT /preferences/{listing_id}?channel={channel}`
- **Batch write:** `PUT /preferences?channel={channel}`, `{"listing_preferences": [...]}`

Base URL, auth header, rate-limit headers, and `Retry-After` handling are identical to xContext-preferences-api — see that skill for the full detail rather than duplicating it here.

- **API key:** before writing the script, ask the client where it will run, and use the method that fits. An environment variable (e.g. `WHEELHOUSE_RM_API_KEY`) suits servers, containers, CI and most schedulers. A key file read from a path the client passes in (e.g. `--key-file path/to/key`) suits a desktop or a synced working folder. Support the one they choose; if they aren't sure, support both, checking the environment variable first and then the key file, and stop with a plain error if neither is set. Never take the key itself as a command-line value, never ask the client to paste it into chat, never print or log it, and never hardcode it in a script. Keep a key file out of version control.

## Script structure (recommended shape)

```
usage: events_seasons_update.py [--apply] [--send-feedback DRAFT.json] [--listing LISTING_ID] [--channel CHANNEL] [--config path/to/change.json]
```

- `--config` should describe the change declaratively: which listing(s), the target `custom_date_ranges` entry (matched by current `id` or by name+dates if creating new), what's changing (name/dates/yearly vs. just a referencing rule's value), and — for a definition change — an explicit list of which referencing rules the client wants migrated. The portfolio-wide same-id mode (above) must be a separate, explicit opt-in field, never the default.
- The dry-run output for a definition change must show the **id migration plan** as its own clearly labeled section, not buried in a generic diff, including a "listings that will be detached from the shared Event/Season" list — this is the part most likely to have a consequence the client didn't anticipate (e.g. discovering the id is shared with three other listings they'd forgotten about).
- Exit non-zero and explain plainly on: `403` (read-only key), an orphaned-reference detection (a rule's `id`, at any of the hard-coded reference paths above, doesn't match any current `custom_date_ranges` entry — this can indicate a prior run left things inconsistent and is worth surfacing rather than silently working around), or a `warnings` array entry after write.
- Log every applied write, including explicit before/after `id` values for any definition change, to a file — this is the one write type in this plugin where a log entry needs to record an identifier change, not just a value change.

## Running from a scheduled/unattended task

Whatever runs the schedule (cron, Windows Task Scheduler, a CI job, a cloud function, or an AI client's scheduled tasks), each run must be able to reach the API key, the `--config` file and the log location on its own: nothing from an earlier run or chat carries over. Some clients grant a scheduled run access to a local folder only when it asks again each time (for example, Claude's Cowork mode re-mounts the folder with `request_cowork_directory` as the run's first step); follow whatever the client requires. **If the key, the config or the folder isn't available, the script must stop and report that plainly rather than proceed** -- never let a missing `--config` fall through to a default that looks like success. Because this skill's writes can change identifiers shared across listings, a missing file is a hard stop, never a silent skip.

## Feedback to Wheelhouse

If a Wheelhouse RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Scripts never send feedback on their own.** When a call fails or returns something the docs don't explain, the script stops as described above and also prints a `FEEDBACK DRAFT` block (`category`, `endpoint`, `listing_id`, `message`) built from the request and response, with the API key and any personal data left out. Feedback goes to Wheelhouse only after the user has read the draft and said yes: in a chat session with the Wheelhouse MCP connected, send it with `wheelhouse_rmPostFeedback`; otherwise the script's `--send-feedback <draft.json>` mode posts it to `POST /feedback` (same base URL and `X-Integration-Api-Key` header, key read the same way as the script's other calls; read-only keys are accepted). An unattended run only saves the draft next to its log for the user to review.
- After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer. Each user can send 30 items an hour and 100 a day; on a `429` from `/feedback`, stop sending feedback and don't retry.

In this skill, watch especially for:

- A `PUT` that omits a `custom_date_ranges` `id` but returns no server-assigned id in the response, or a different id on the next read: `bug`, endpoint `PUT /preferences/{listing_id}`.
- A `seasonal`/`event` rule rejected, or silently dropped, even though its `id` matches an entry in the same listing's `custom_date_ranges`: `bug`.
- The script needs to redate an Event/Season for every listing sharing its id, and the docs don't say what resubmitting an existing id with new dates does: `confusing_docs`. Send this only when the user actually needs that path.

## See also

- **xContext-events-seasons** — the interactive MCP sibling; same two-layer model, decision table, and placement logic, reproduced above for the scripted case, with the full interactive write protocol and rationale there.
- **xContext-preferences-api** — fetch-then-merge mechanics that apply to `custom_date_ranges` exactly like any other rule array.
- **`${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** — terminology ambiguity, load before generating any script from a client request.
