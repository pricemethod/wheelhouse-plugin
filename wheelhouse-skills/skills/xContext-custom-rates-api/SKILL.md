---
name: xContext-custom-rates-api
description: Use when a Wheelhouse client wants a script calling the RM API directly (X-Integration-Api-Key) to set, replace, combine, or remove a Custom Rate, outside a live chat turn. Covers the same fixed-vs-adjustment semantics, overlap/split behavior, and compounding math as xContext-custom-rates but for unattended/scripted writes -- dry-run by default, prints the computed combined value and overlap impact, only writes with an explicit --apply flag. Trigger on "script a custom rate update," "automate rate overrides," or any Custom Rate write that needs to run without Claude in the loop. Use xContext-custom-rates instead for an interactive chat-turn change via the connected MCP.
---

# xContext-custom-rates-api (direct RM API)

Unattended sibling of xContext-custom-rates. Same `fixed`/`adjustment` semantics, same overlap/split behavior, same compounding formulas. This skill covers what differs for a script — but the combine-vs-replace protocol and the compounding math are reproduced in full below (see "Combining values" further down), not just cross-referenced, because a session generating or troubleshooting a script may never open the sibling file, and this is exactly the piece a client expects to work the same regardless of which interface they used.

**Before generating any script, check `${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** for terminology ambiguity in the client's request — confirm this is genuinely a Custom Rate, not a preference rule, before writing anything.

## Why this needs its own dry-run discipline, specifically

Custom Rates carry a risk the interactive skill's per-call confirmation exists specifically to catch: **overlap behavior is silent and automatic.** Writing a new rate over an existing one's date range shortens, splits, or replaces it with no separate confirmation from the API — the MCP skill's mandatory "state the plan and get explicit confirmation of the specific values" step is the only thing standing between a client's intent and an unreviewed change to what was already there. An unattended script has no equivalent unless it's built in explicitly, which is what dry-run mode is for.

**Dry-run by default, explicit `--apply` to write:**

1. Fetch current custom rates for the target listing(s) (`GET /listings/{listing_id}/custom_rates`).
2. Detect any overlap between the requested date range(s) and existing rates.
3. If overlap exists, determine adjust-vs-replace from the script's config (never assume — this must be an explicit input the client set, not inferred; see "Combining values" below for how that input should have been captured in the first place and the exact formula to apply).
4. Print the full plan: listing, exact date range(s), rate type, existing value (if any), computed new value, mode used, and — critically — **exactly which existing rate period(s) will be shortened, split, or replaced**, with their resulting before/after date ranges shown explicitly (a mid-period deletion or overlap splits one period into two; show both resulting periods, not just "modified").
5. Stop there without `--apply`.
6. With `--apply`: re-fetch (rates may have changed since the dry-run — especially likely if this runs on any kind of regular schedule), recompute, print again, then write.

## Combining values — inlined here in full, not just cross-referenced

This is the one piece of xContext-custom-rates most likely to matter for a script, and the least safe to leave behind a "read that skill first" pointer — a fresh session invoked to generate or run a script may never open the sibling file, and a client expects the compounding behavior to work the same whether they're going through the MCP or a script hitting the API directly. Nothing below should depend on that cross-reference having been followed.

**Capture the choice at config-authoring time, not as a silent default.** If a script's config is being written or edited to change a rate for a listing/date range that could plausibly overlap an existing one, ask the client directly — "adjust the existing rate on top of what's already there, or replace it outright?" — before finalizing `on_overlap`, the same moment the interactive skill asks it. Don't default `on_overlap` to `replace` for convenience, and don't leave the field for the client to discover unprompted and hope they realize it matters; offering the choice explicitly at this point is what makes the distinction "stick" independent of whether anyone reads the sibling skill.

**The math itself is interface-independent — the API never compounds on its own, whether called through the MCP or directly:**
- **`adjustment`-type rates combine additively on percentage points.** Existing rate is 110 (+10%). Client requests +10% more. Submit **120** (+20% total) — not 110 × 1.10 = 121. Formula: `new_value = existing_value + requested_delta_points`.
- **`fixed`-type rates combine multiplicatively on the dollar value.** Existing rate is $100. Client requests +10%. Submit **$110** (100 × 1.10). Formula: `new_value = round(existing_value × (1 + requested_delta_pct / 100))`.

These are opposite operations — confirm `rate_type` before computing, and never apply one formula to the other type.

**At runtime, if overlap is detected and the config never captured a choice**, the script must stop and report that a decision is needed — never guess adjust-vs-replace and never silently fall back to one. Treat this as a hard stop equivalent to a missing `currency` on a `fixed`-type write, not a warning to log past.

## Endpoints (verified against the live RM API docs)

- **Base URL:** `https://api.usewheelhouse.com/ss_api/v1`
- **Auth header:** `X-Integration-Api-Key`
- **API key:** before writing the script, ask the client where it will run, and use the method that fits. An environment variable (e.g. `WHEELHOUSE_RM_API_KEY`) suits servers, containers, CI and most schedulers. A key file read from a path the client passes in (e.g. `--key-file path/to/key`) suits a desktop or a synced working folder. Support the one they choose; if they aren't sure, support both, checking the environment variable first and then the key file, and stop with a plain error if neither is set. Never take the key itself as a command-line value, never ask the client to paste it into chat, never print or log it, and never hardcode it in a script. Keep a key file out of version control.
- **Get current rates:** `GET /listings/{listing_id}/custom_rates?channel={channel}`
- **Single rate create/replace:** `PUT /listings/{listing_id}/custom_rates?channel={channel}`
- **Bulk create/replace:** `PUT /listings/{listing_id}/bulk_custom_rates?channel={channel}`, body `{"custom_rates": [...]}` — **a distinct path from the single-rate endpoint** (`bulk_custom_rates`, not `custom_rates/bulk`), not the same URL with an array body.
- **Single deletion:** `DELETE /listings/{listing_id}/custom_rates?channel={channel}&start_date={YYYY-MM-DD}&end_date={YYYY-MM-DD}` — `start_date` and `end_date` are **required query parameters** (both inclusive), no request body.
- **Bulk deletion:** `DELETE /listings/{listing_id}/bulk_custom_rates`, body `{"channel": "{channel}", "delete_ranges": [{"start_date": "...", "end_date": "..."}, ...]}` — `listing_id` is the only path parameter; **`channel` goes in the request body** next to `delete_ranges`, not in the query string.
- **Custom rate history** (not current state): `GET /preferences/{listing_id}/changelog?channel={channel}`, filter `event` for `Custom rates` entries — the Custom Rates endpoints themselves report only currently-active, future-affecting rates.

Rate-limit headers, `Retry-After` handling, and read-only-key behavior are identical to xContext-preferences-api — see that skill rather than duplicating here.

## Script structure (recommended shape)

```
usage: custom_rates_update.py [--apply] [--send-feedback DRAFT.json] [--listing LISTING_ID] [--channel CHANNEL] [--config path/to/change.json]
```

- `--config` should declare: listing(s), date range(s), `rate_type`, per-weekday values or a single flat value applied to all seven days, `currency` (required for `fixed`), optional `expires_at`, and — when overlap is possible — an explicit `on_overlap: adjust|replace` field. This field should be filled in by *asking the client which they want* while helping set up the config (see "Combining values" above), not left as a default or an unexplained option in a template. Never default it silently; if `--config` omits it and the dry-run detects overlap, the script should stop and report that a decision is needed rather than guessing either direction.
- The dry-run output must show computed values with the formula used spelled out (e.g. `"existing 110 + requested +10pts = 120 (additive, adjustment-type)"`), not just the final number — a client reviewing this before `--apply` needs to be able to check the math, not just trust it.
- Exit non-zero and explain plainly on: `403` (read-only key), a missing `currency` on a `fixed`-type write, or a `207`/`424` from a bulk call — report exactly which date ranges/listings succeeded vs. failed, never a blanket "some failed."
- Log every applied write (listing, date range, rate type, previous value if any, new value, mode used, expires_at if set) to a file, including a record of any existing rate period that was shortened or split as a side effect.

## Running from a scheduled/unattended task

Whatever runs the schedule (cron, Windows Task Scheduler, a CI job, a cloud function, or an AI client's scheduled tasks), each run must be able to reach the API key, the `--config` file and the log location on its own: nothing from an earlier run or chat carries over. Some clients grant a scheduled run access to a local folder only when it asks again each time (for example, Claude's Cowork mode re-mounts the folder with `request_cowork_directory` as the run's first step); follow whatever the client requires. **If the key, the config or the folder isn't available, the script must stop and report that plainly rather than proceed** -- never let a missing `--config` fall through to a default that looks like success. Because this script can silently split or replace a client's existing rate periods, also consider whether a scheduled Custom Rates script should even run unattended at all vs. always requiring a human to review the dry-run output and re-run with `--apply` manually — flag this tradeoff to the client when helping them set up the schedule rather than defaulting to full automation without discussion.

## Feedback to Wheelhouse

If a Wheelhouse RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Scripts never send feedback on their own.** When a call fails or returns something the docs don't explain, the script stops as described above and also prints a `FEEDBACK DRAFT` block (`category`, `endpoint`, `listing_id`, `message`) built from the request and response, with the API key and any personal data left out. Feedback goes to Wheelhouse only after the user has read the draft and said yes: in a chat session with the Wheelhouse MCP connected, send it with `wheelhouse_rmPostFeedback`; otherwise the script's `--send-feedback <draft.json>` mode posts it to `POST /feedback` (same base URL and `X-Integration-Api-Key` header, key read the same way as the script's other calls; read-only keys are accepted). An unattended run only saves the draft next to its log for the user to review.
- After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer. Each user can send 30 items an hour and 100 a day; on a `429` from `/feedback`, stop sending feedback and don't retry.

In this skill, watch especially for:

- An overlapping write or a delete that shortens, splits or removes existing periods differently from what the docs describe (compare the re-fetch with the dry-run plan): `bug`, endpoint `PUT` or `DELETE /listings/{listing_id}/custom_rates`.
- A `207`/`424` bulk response that doesn't say which date ranges or listings succeeded and which failed: `bug`, endpoint `PUT /listings/{listing_id}/bulk_custom_rates`.
- A rate written successfully that doesn't appear on the next `GET /listings/{listing_id}/custom_rates`: `bug`.

## See also

- **xContext-custom-rates** — the interactive MCP sibling; same fixed/adjustment semantics and combine-vs-replace protocol, reproduced above for the scripted case, with the full interactive walkthrough and rationale there.
- **xContext-preferences-api** — for changing what the engine recommends going forward instead of overriding it for specific dates.
- **`${CLAUDE_PLUGIN_ROOT}/references/lexicon-disambiguation.md`** — terminology ambiguity, load before generating any script from a client request.
