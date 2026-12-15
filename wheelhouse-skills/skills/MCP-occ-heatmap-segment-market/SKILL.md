---
name: MCP-occ-heatmap-segment-market
description: "Builds a night-by-night occupancy heatmap for one Wheelhouse portfolio segment against a bedroom-matched benchmark (the market, or the neighborhoods its listings are in), live through the connected Wheelhouse MCP, in Wheelhouse brand colors. Use when the user wants an occupancy heatmap or calendar, a night-by-night 'occupancy vs market' view for a segment, or asks where the soft nights are in a month. For a month-by-month line chart against market high performers use MCP-segment-vs-market-occupancy-graph; for pace vs. last year use MCP-stly-pacing-calculations."
---

# Segment vs. market occupancy heatmap

One heatmap: every night of the chosen month(s) as a cell, colored by the
segment's booked share **minus** the market's for the same bedroom mix, in
percentage points. Delivered as a self-contained HTML page (an artifact, where the client supports them).

Needs the Wheelhouse MCP connected, plus at least one Pro tier listing in the
segment's market — market and neighborhood benchmarks are Pro-gated (a `404`
"Market not accessible" otherwise). No API key, no files.

## Ask first: which segment, which months

Neither has a safe default. A guessed segment silently reports on the wrong
listings; "the next few months" means something different every week.

Call `wheelhouse_rmGetSegments`, show the real id / name list, let the user pick
one. Ask for calendar months — one to four reads well. Calendars are read in
bulk (100 listings × 31 nights per call), so neither extra months nor extra
listings cost much.

Also ask **which benchmark**: the **market** (default) or the **neighborhoods**
the segment's listings are in (called Sub-Markets in the Wheelhouse app; see
Step 2b). The neighborhood is closer to each listing and is usually the fairer
comparison; the market is larger and steadier. Offer the neighborhood option
only when the segment's listings carry a `neighborhood_id`.

**No segment, or just one listing?** A saved segment isn't required. If the
user wants one listing (or a handful they name), or the account has no
segments, skip `wheelhouse_rmGetSegments` and resolve the listing(s) with
`wheelhouse_rmGetListings` instead: build `L` from those listing objects and
run Steps 1-3 unchanged. One listing is a "segment" of one, so its bedroom
mix is just its own bedroom group. Never create a segment to get here —
`wheelhouse_rmPostSegments` is a write to the user's account that this read
skill doesn't need. With one listing every night is 0% or 100% booked, so
say that cells read as "booked or not" against the market, not as a share.

## Cap: 75 listings

Count the segment before pulling anything.

- **75 or fewer** — pull them all.
- **More** — sample 75, spread across the bedroom buckets in proportion to the
  segment's own mix (not the first 75 the API returns; listing order is not
  random and skews the comparison). Then **label every figure as a sample** —
  in the chat, under the title, and in the footer: "75 of 240 listings,
  sampled". An unlabelled sample looks identical to full coverage, which is the
  worst thing this skill can produce.

For portfolios in the hundreds or thousands, say plainly that the result is a
sample and offer to narrow to a smaller segment instead.

## Step 1 — the segment's nights

Use the Wheelhouse MCP's `execute` tool. It takes Python and runs it in the
MCP's own sandbox — **not a script on anyone's machine**, just the tool's input
language. It is the only way to loop over listings without putting every night
into the conversation: a month for 75 listings is ~2,300 night objects, and
aggregating in the block returns about 30 numbers instead.

```python
import datetime as dt
SEG, START, END = 12345, "2026-09-01", "2026-10-31"   # example values

def unwrap(r):
    return r["result"] if isinstance(r, dict) and "result" in r else r

L, page = [], 1                                # page until a short page
while True:
    r = unwrap(await call_tool("wheelhouse_rmGetSegmentListings",
                {"segment_id": SEG, "exclude_inactive": True, "per_page": 100, "page": page}))
    L += r
    if len(r) < 100: break
    page += 1
hidden = sum(1 for x in L if x.get("is_hidden"))
L = [x for x in L if not x.get("is_hidden")]   # hidden listings are still returned; leave them out

mix, markets = {}, {}          # bedroom counts -> benchmark weights (mapped to groups in step 2)
for x in L:
    b = x.get("num_bedrooms"); k = "unknown" if b is None else int(b)
    mix[k] = mix.get(k, 0) + 1
    m = x.get("market_id");    markets[m] = markets.get(m, 0) + 1

def windows(start, end, size=31):              # the bulk calendar takes at most 31 nights
    s, e, out = dt.date.fromisoformat(start), dt.date.fromisoformat(end), []
    while s <= e:                              # (a list, not a generator: the sandbox has no yield)
        w = min(e, s + dt.timedelta(days=size - 1))
        out.append((str(s), str(w)))
        s = w + dt.timedelta(days=1)
    return out

ids = [str(x["wheelhouse_id"]) for x in L]    # Wheelhouse id + channel "wheelhouse" works on every channel
day, fails, calls = {}, [], 0
for i in range(0, len(ids), 100):              # at most 100 listings per call
    for ws, we in windows(START, END):
        try:
            c = unwrap(await call_tool("wheelhouse_rmBulkGetPriceCalendar",
                  {"channel": "wheelhouse", "listing_ids": ids[i:i + 100],
                   "start_date": ws, "end_date": we}))
            calls += 1
        except Exception as e:
            fails.append([ws, "batch of %d" % len(ids[i:i + 100]), str(e)[:80]]); continue
        for f in c.get("errors") or []:        # listings it couldn't read; the rest still return
            fails.append([f.get("listing_id"), f.get("status"), str(f.get("error"))[:80]])
        for blk in c.get("data") or []:
            for n in blk.get("price_calendar") or []:
                d = day.setdefault(n["stay_date"], {"bk": 0, "av": 0, "bl": 0})
                if n.get("is_booked"):      d["bk"] += 1
                elif n.get("is_available"): d["av"] += 1
                else:                       d["bl"] += 1

fails = list({str(f[0]): f for f in fails}.values())   # one entry per listing, not per window
return {"n": len(L), "hidden_skipped": hidden, "mix": mix, "markets": markets,
        "fails": fails, "calendar_calls": calls, "counts": day}
```

Three things that will bite otherwise: the sandbox has only basic
standard-library modules (`asyncio`, `datetime`, `json`, `math`, `re`,
`statistics`; no third-party packages), `call_tool` wraps results in
`{"result": ...}` (the bulk calendar returns `data` and `errors` unwrapped,
which `unwrap` passes through), and blocks have timed out at **30 seconds** in
earlier testing (longer ones have also finished, so the limit may vary): keep each
block under it. The bulk calendar is fast — 53 listings × 31 nights took about
3 seconds in one call in testing (December 2026) — so this block fits in one
`execute` call for any segment up to the cap below, and uses one call per 100
listings per 31 nights instead of one per listing. Never parallelise; the API
allows 60 requests/minute and concurrency just hits the ceiling sooner.

Return the raw `bk / av / bl` counts, not a finished share. They drive the
tooltip and are what make a surprising cell interpretable.

**Booked share** = `booked / (booked + available)`. Blocked nights are excluded
from both sides — that is what makes it *adjusted* occupancy. Classify in this
order: `is_booked` → booked, else `is_available` → open, else blocked. Testing
availability first inflates occupancy.

A multi-unit listing returns one row per unit per date; count every row, don't
de-duplicate by date.

**Hidden listings** (`is_hidden`) are still returned with `exclude_inactive`,
so the block drops them and reports `hidden_skipped`; mention the count if it
isn't zero. Include them only if the user asks.

The block pages through the segment (`per_page` 100) until a page comes back
short. Listings the bulk calendar can't read come back in its `errors` (with a
`status` such as `404`) while the rest still return; they land in `fails`
alongside any failed call, so report them the same way.

**Don't substitute a KPI endpoint.** `rmGetListingKpis` and
`rmGetBulkListingKpis` give rolling windows, not per-night values.
`rmGetSegmentAggregatedMetrics` is your own listings, monthly, and it lags — on
a live segment it showed 11 booked nights where the calendars showed 20. Fine
as a sanity check, never as the source.

## Step 2 — the market benchmark

First call `wheelhouse_rmGetMarketBedroomGroups` for the market. Bedroom groups
differ from market to market (one market might use `0`, `1`, `2+`; another goes
up to `6+`) and can change when the report is regenerated, so never hard-code
them. Map each bedroom count from step 1 into its group: the exact group if one
exists, otherwise the `N+` group it falls under. Passing a value that isn't one
of the market's groups returns a 400.

Then call `wheelhouse_rmGetMarketTimeSeries` once per bedroom group present in
the segment and read `occupancy_adjusted` from each daily row. This is the
whole-market series, not a neighborhood one — don't relabel it (for the
neighborhood benchmark, use Step 2b instead).

Pass `metric` as **one** value (`"occupancy_adjusted"`) or omit it to get every
field. Never pass two or more: the MCP keeps only the last value of an array
parameter, without an error, so `["occupancy", "occupancy_adjusted"]` comes
back with `occupancy_adjusted` only (checked live on 2026-12-15). That is what
an earlier "occupancy fields missing" result was.

These calls have taken about **7–12 seconds each** in testing, so keep to 2 per block (two plus
the bedroom-groups call took about 31 seconds) — five in one block times out. Split across two blocks and return the raw daily series.

A bucket can come back with an **empty `data` array** without raising, usually
where the market has no Pro coverage. Check it. Never treat a missing series as
zero: that paints the month green and reads as huge outperformance.

## Step 2b — the neighborhood benchmark (optional)

Use this instead of Step 2 when the user picked the neighborhood benchmark.
Every listing carries `neighborhood_id` (`null` when it isn't in one). A segment
usually spans several neighborhoods, so this benchmarks **each listing against
its own neighborhood's bedroom-matched series** and blends them by listing share,
exactly as Step 3 blends bedroom buckets. Each neighborhood has **its own
bedroom groups** — never reuse the market's.

```python
START, END = "2026-09-01", "2026-10-31"        # same window as step 1
# L = the listings from step 1 (re-read them, or paste wheelhouse_id, market_id,
# neighborhood_id and num_bedrooms for each)

def unwrap(r):
    return r["result"] if isinstance(r, dict) and "result" in r else r

def pick_group(groups, b):                     # exact group, else highest N+ at or below b,
    if b is None: return None                  # else None = all bedrooms (bedrooms omitted)
    exact = [g for g in groups if g == str(int(b))]
    if exact: return exact[0]
    plus = [int(g[:-1]) for g in groups if g.endswith("+") and int(g[:-1]) <= b]
    return (str(max(plus)) + "+") if plus else None

nb_groups, nb_fail, no_nbhd, bucket = {}, {}, 0, {}
for x in L:
    m, nb = x.get("market_id"), x.get("neighborhood_id")
    if m is None or nb is None:
        no_nbhd += 1; continue
    key = (m, nb)
    if key not in nb_groups and key not in nb_fail:
        try:
            g = unwrap(await call_tool("wheelhouse_rmGetNeighborhoodBedroomGroups",
                       {"market_id": m, "neighborhood_id": nb}))
            nb_groups[key] = [r["bedrooms"] for r in (g or {}).get("bedroom_groups", [])]
        except Exception as e:                 # 404 "Market not accessible" = no Pro listing there
            nb_fail[key] = str(e)[-160:]           # the end of the message holds the reason
    if key in nb_fail: continue
    bk = (m, nb, pick_group(nb_groups[key], x.get("num_bedrooms")))
    bucket[bk] = bucket.get(bk, 0) + 1

series, empty = {}, []
for bk in bucket:
    m, nb, grp = bk
    p = {"market_id": m, "neighborhood_id": nb, "metric": "occupancy_adjusted",
         "start_date": START, "end_date": END}
    if grp is not None: p["bedrooms"] = grp
    try:
        rows = (unwrap(await call_tool("wheelhouse_rmGetNeighborhoodTimeSeries", p)) or {}).get("data") or []
    except Exception as e:
        rows = []; nb_fail[(m, nb)] = str(e)[-160:]
    if not rows: empty.append([m, nb, grp]); continue
    series["%s|%s|%s" % (m, nb, grp or "all")] = {"weight": bucket[bk],
        "occ": {r["stay_date"]: r.get("occupancy_adjusted") for r in rows}}

return {"series": series, "empty": empty, "no_neighborhood": no_nbhd,
        "inaccessible": [[k[0], k[1], v] for k, v in nb_fail.items()]}
```

- **Cost.** One bedroom-groups call per neighborhood plus one series call per
  neighborhood × bedroom group: in testing about 1–3 seconds each, so a 17-listing
  segment across 16 neighborhoods took 33 calls and about 50 seconds. Keep to
  roughly 5 neighborhoods per block, which stays under the 30-second target
  (split `L` across blocks beyond that; each block's `series` merge into one), and
  above ~50 calls in total tell the user it will take a few minutes against the
  60 requests/minute limit, or offer the market benchmark instead.
- **Weights.** Each series' `weight` is its listing count; Step 3 divides by the
  total of the weights that have a series, so dropped listings renormalise away.
- **Dropped listings.** Listings with no `neighborhood_id`, in a neighborhood the
  account can't read (`404` "Market not accessible": no Pro listing in that
  market), or whose series came back empty are left out of the benchmark (their
  nights still count on the segment side). Report how many. If many were left
  out for a reason other than `404` (no neighborhood, empty series), recommend
  the market benchmark instead; a `404` market is Pro-gated for the market
  benchmark too, so there say the benchmark covers only part of the segment.
- **"All bedrooms" fallback.** A listing whose bedroom count has no matching or
  lower `N+` group is benchmarked against the whole neighborhood (`bedrooms`
  omitted); say how many in the footer.
- **Names.** The benchmark is "the neighborhoods the listings are in", so it
  needs no names. If you do show neighborhood names (from
  `wheelhouse_rmGetMarketNeighborhoods`, a GeoJSON list whose ids and names are
  in each Feature's `properties`), credit "© OpenStreetMap contributors" on the
  page.

## Step 3 — blend, then difference

The market series is far broader than one segment, so an unfiltered comparison
mostly measures composition. Weight each bedroom bucket's market series by that
bucket's share of the segment:

```
benchmark(night) = Σ  (listings in bucket / total listings) × market_bucket(night)
difference       = segment booked share − benchmark          → percentage POINTS
```

Worked example — six homes (one 1BR, one 2BR, one 3BR, three 4BR+), Fri 18 Sep,
market at 22.3 / 23.4 / 22.1 / 26.5%:

```
(0.223 × 1/6) + (0.234 × 1/6) + (0.221 × 1/6) + (0.265 × 3/6) = 0.246
segment 33.3% − benchmark 24.6% = +8.8pp
```

With the neighborhood benchmark (Step 2b) the buckets are the `series` keys and
the weights their listing counts; the formula is the same.

If a bucket has no market series, drop it **and renormalise** so the remaining
weights still sum to 1 — otherwise the benchmark comes out low and every cell
drifts green.

Percentage **points**, always: 42% against a market at 55% is −13pp, not −24%.
Label it "pp" and say "percentage points" in the footer.

Do this arithmetic in the artifact's JavaScript — inline the day counts, the mix
weights and the raw series, and let the page compute on load, so every figure on
it is auditable from its own inputs.

A ratio view (segment ÷ market, hotel-RM's Market Penetration Index) was built
and deliberately removed: on a near-empty market it swung to 24× off three
bookings. Don't re-add it without a reason.

## Colors — Wheelhouse brand

Seven bands cut at **±3, ±10, ±20 pp**. Magenta behind the market, grey level,
brand green ahead. Magenta is deliberate: it is Wheelhouse's "where I'd focus
next" accent, and the brand rule is that green means up and never marks a
declining metric. Don't swap in red.

| Band | Light bg / text | Dark bg / text |
|---|---|---|
| below −20 | `#7A0064` / `#FFFFFF` | `#FBA8E4` / `#121212` |
| −20 to −10 | `#DF00B8` / `#FFFFFF` | `#DF00B8` / `#FFFFFF` |
| −10 to −3 | `#FBA8E4` / `#121212` | `#5C0A4C` / `#FCE7F6` |
| within ±3 | `#EDEBEE` / `#3A3A3A` | `#2B2830` / `#D6D2DA` |
| +3 to +10 | `#8FE0C0` / `#121212` | `#12503B` / `#E8F7F0` |
| +10 to +20 | `#1AA179` / `#FFFFFF` | `#22C58B` / `#0B1013` |
| above +20 | `#0B5C42` / `#FFFFFF` | `#8DE6C4` / `#0B1013` |

Give each band a **paired** background and text token (`--b3` / `--b3t`) and
define all 14 in each theme state — bare `:root`, `prefers-color-scheme: dark`
guarded as `:root:not([data-theme="light"])`, and `:root[data-theme="dark"]`.
One shared "text on dark" token puts unreadable text on at least one band,
because the ramp inverts between themes.

Page chrome, from the Wheelhouse email spec: banner
`linear-gradient(120deg, #FF32DB, #DF00B8)` with an uppercase letter-spaced
`WHEELHOUSE · REVENUE SUCCESS` eyebrow in `#FFE3F6`; page `#F4F2F5`; white
cards with `#EDEBEE` borders; footer `#FAF7FB`; text `#121212` / `#3A3A3A` /
`#6B6B6B`; section headings led by a colored dot (magenta `#DF00B8`, green
`#22C58B`, blue `#2D9CDB`); up figures `#1AA179`, flat or down grey `#8A8590`,
never red. Dark mode grounds on `#121212` and brightens the magenta to
`#FF32DB`.

## The page

Brand banner, coverage tags, a four-figure stat strip, the heatmap, a few
read-out notes, provenance footer.

The grid is one row per month, columns 1–31, month label at left, weekday
initials above when the window is a single month. Days past a month's end are
empty cells, not zeros. A small dot on Friday and Saturday cells, with
"· dot = Fri/Sat" in the legend.

Hover any night for the long date, both booked shares, the difference in pp, and
the `booked / open / blocked` counts — those counts are what tell a reader
whether a −30pp cell is a problem or four nights of noise.

Footer carries provenance: which benchmark (market, or the listings'
neighborhoods), endpoints, call count, the benchmark's `updated_at`, listings
the calendar couldn't read, listings left out of a neighborhood benchmark, and
nights with no benchmark.

If your client has `dataviz` or `artifact-design` skills, load them before
writing the page.

## Say these out loud rather than hiding them

- **Long lead times make the scale forgiving.** Three months out the benchmark
  can sit at 2–10%, so a night with nothing booked scores only −2pp and lands
  in the grey band. Name the lead time, and don't let grey imply a night is fine
  when the counts say zero booked.
- **A uniformly ahead or behind segment saturates the scale.** Seen live: all 30
  nights ahead, 26 by more than 20pp, every cell pinned, only 2 nights in a
  middle band. Correct and useless. When it happens, say so and name the
  narrowest nights in prose.
- **The cut points are unvalidated.** ±3/±10/±20 have only run against a
  six-listing sample portfolio. On the first real
  segment, check how nights spread across the bands and move them if everything
  still bunches at the ends.
- **A small segment swings on single bookings.** At six listings one booking
  moves the figure 17 points.
- **Occupancy alone doesn't diagnose.** Behind the market could be price,
  minimum stay, listing quality, or a calendar opened late. Offer
  `MCP-future-rate-overpricing` or `MCP-stly-pacing-calculations` rather than
  implying a cause.
- With the market benchmark: bedroom-matched but **market-wide geography**, and a
  multi-market segment is blended by listing share — no single cell is one
  market's story. With the neighborhood benchmark: each listing is compared with
  its own neighborhood, but a neighborhood's bedroom group can be thin, so it is
  noisier night to night than the market.

## When it comes back wrong

- `ModuleNotFoundError` → an import of a module the sandbox doesn't have
  (anything beyond basic standard-library modules).
- `TimeoutError ... > 30s` → too many calls in one block. Cut it, don't retry.
- `400 bedrooms does not have a valid value` → use a group returned by
  `wheelhouse_rmGetMarketBedroomGroups` for that market.
- Occupancy fields missing from market rows → `metric` was passed with several
  values (only the last is kept) or without `occupancy_adjusted`; pass that one
  value or omit `metric`.
- Every cell green → missing benchmark treated as zero, or weights not
  renormalised after dropping a bucket.
- Every cell empty → benchmark returned nothing; check Pro coverage.
- `404` "Market not accessible" on a neighborhood or market report → the account
  has no Pro listing in that market. Expected, not a bug: leave those listings out
  of the benchmark and say so (or offer the market benchmark of a covered market).
- `400` "The date range may cover at most 31 nights" → a bulk calendar window
  was longer than 31 nights; use the `windows` helper.
- Occupancy too high → availability tested before booked.
- Disagrees with the app → same segment? same `exclude_inactive`? or the app is
  showing the monthly aggregate, which lags.

## Feedback to Wheelhouse

If a Wheelhouse MCP tool or RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Ask before sending.** Show the user the category, endpoint and message, and send only after they say yes; if they say no, drop it. Raise it at a natural pause, never in the middle of a confirm-and-write step. After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer.
- Each user can send 30 items an hour and 100 a day. If this tool returns `429`, stop sending feedback; don't retry.
