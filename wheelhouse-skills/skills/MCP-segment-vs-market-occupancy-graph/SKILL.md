---
name: MCP-segment-vs-market-occupancy-graph
description: "Builds an interactive month-by-month occupancy line chart for one Wheelhouse portfolio segment against the high performers of a market (or of the neighborhoods its listings are in) — current on-the-books position only, no last-year comparison — live through the connected Wheelhouse MCP, in Wheelhouse brand colors. Use for 'how are we pacing against the market right now', a current occupancy graph by month, or a two-line segment-vs-market chart. For a night-by-night view use MCP-occ-heatmap-segment-market; for pace vs. last year use MCP-stly-pacing-calculations."
---

# Segment vs. market occupancy graph (current only)

Two lines, one point per calendar month:

| Series | What it is |
|---|---|
| `<Segment name>` | The segment's adjusted occupancy **on the books today** |
| `<Market> high performers` | The benchmark's adjusted occupancy on the books today |

Nothing else. **No last-year lines, no final actuals, no year-over-year.** If
the user wants a comparison with last year, that is `MCP-stly-pacing-calculations`
(on-the-books pace vs. the same time last year). Don't bolt last-year series
onto this chart.

Both series toggle from the legend and the y-axis rescales to what is left on.
Delivered as a self-contained HTML page (an artifact, where the client supports them).

Needs the Wheelhouse MCP connected and at least one Pro tier listing in the
chosen market - market and neighborhood reports are Pro-gated (otherwise empty,
or a `404` "Market not accessible").
No API key, no files, no cache.

## The benchmark is high performers

`performance: "high"` on the market series, every time, unless the user says
otherwise. The point of this chart is "how do we pace against the homes that win
this market," not against a market average dragged down by listings nobody is
competing with.

Don't ask about the tier - just use it, and say which benchmark you used in the
reply. The endpoint also accepts `average` and `low`, and omitting `performance`
gives the whole market; switch only when the user asks for one of those in
words ("against the whole market", "versus average listings"). When you do
switch, relabel the series, the eyebrow and the footer to match - a chart
labelled "high performers" showing whole-market numbers is the worst failure
this skill has.

The tier is a **subset** of the market's listings, so it is narrower and noisier
than the whole market. Quote how narrow in the reply (see below).

**Market or neighborhoods.** The default benchmark is the chosen market's high
performers. The user can instead pick the high performers of **the neighborhoods
the segment's listings are in** within that market (neighborhoods are called
Sub-Markets in the Wheelhouse app): closer to the segment's own locations, but
thinner. Offer it as an option in question 2 below; don't switch on your own.
Label the series, eyebrow and footer "high performers in the segment's
neighborhoods of `<market>`" so it can't be mistaken for the market line.

## Ask first - three things

Ask all three together (in one question tool call, if your client has one). Don't start pulling until they
are answered.

1. **Which segment.** Call `wheelhouse_rmGetSegments` and show the real id /
   name list. The chosen segment's **name goes on the artifact** - never "my
   segment", never "your portfolio".
2. **Which market.** Pull `wheelhouse_rmGetSegmentListings` for the chosen
   segment and collect the distinct `market_id` values with a listing count
   each; those are the natural candidates. Get their names from
   `wheelhouse_rmGetMarketReport` (takes a country; the segment's listings carry
   `location.country`). A single-market segment with one obvious answer can skip
   straight to it; say which one you used. A multi-market segment benchmarked
   against one market is legitimate but must be said out loud. In the same
   question, offer the neighborhood alternative (see "Market or neighborhoods")
   and say how many neighborhoods the segment's listings in that market cover
   (count the distinct `neighborhood_id` values).
3. **Which months.** Ask for calendar months. The market time series runs
   **3 years back to 1 year forward**, so a month more than ~12 months out has
   no benchmark at all. Three to six months reads best.

Unattended and unable to ask: use the default segment, its dominant market and
the next four months, and state all three assumptions at the top of the reply.

**No segment, or just one listing?** A saved segment isn't required. If the
user wants one listing (or a few they name), or the account has no segments,
resolve them with `wheelhouse_rmGetListings`, take the market from their
`market_id`, and run Step 1 with `IDS` set to their `wheelhouse_id`s instead of
the segment's. Never create a segment to get here: `wheelhouse_rmPostSegments` is
a write to the user's account that this read skill doesn't need. Label the
line with the listing's name (or "N listings") instead of a segment name.

## Step 1 - the segment, month by month

Read the segment's nights from its price calendars with
`wheelhouse_rmBulkGetPriceCalendar` (up to 100 listings per call, **31 nights
at most** per call) and roll them up per month, through the MCP's `execute`
tool. Roll-up: `booked` = rows with `is_booked`, `bookable` = booked + rows with
`is_available` (blocked nights are left out, which makes it adjusted occupancy),
`occ_adj = booked / bookable`. Test `is_booked` before `is_available`, and count
every row of a multi-unit listing (one row per unit per date).

```python
import datetime as dt
SEG = 12345                                     # example value
START, END = "2026-09-01", "2026-12-31"         # first night of the first month, last night of the last

def unwrap(r):
    return r["result"] if isinstance(r, dict) and "result" in r else r

L, page = [], 1                                 # page until a short page
while True:
    r = unwrap(await call_tool("wheelhouse_rmGetSegmentListings",
                {"segment_id": SEG, "exclude_inactive": True, "per_page": 100, "page": page}))
    L += r
    if len(r) < 100: break
    page += 1
hidden = sum(1 for x in L if x.get("is_hidden"))
IDS = [str(x["wheelhouse_id"]) for x in L if not x.get("is_hidden")]   # hidden listings are still returned
# No segment? Skip the paging above and set IDS to the listings' wheelhouse_ids (strings).

out, fails, calls = {}, [], 0
for i in range(0, len(IDS), 100):               # at most 100 listings per call
    s, e = dt.date.fromisoformat(START), dt.date.fromisoformat(END)
    while s <= e:
        w = min(e, s + dt.timedelta(days=30))   # 31 nights per call
        c = unwrap(await call_tool("wheelhouse_rmBulkGetPriceCalendar",
              {"channel": "wheelhouse", "listing_ids": IDS[i:i + 100],
               "start_date": str(s), "end_date": str(w)}))
        calls += 1
        fails += c.get("errors") or []          # listings it couldn't read; the rest still return
        for blk in c.get("data") or []:
            for n in blk.get("price_calendar") or []:
                m = out.setdefault(n["stay_date"][:7], {"booked": 0, "bookable": 0})   # "2026-09", same key as step 2
                if n.get("is_booked"):      m["booked"] += 1; m["bookable"] += 1
                elif n.get("is_available"): m["bookable"] += 1
        s = w + dt.timedelta(days=1)
for m in out.values():
    m["occ_adj"] = m["booked"] / m["bookable"] if m["bookable"] else None
fails = list({f.get("listing_id"): f for f in fails}.values())   # one entry per listing, not per window
return {"months": out, "fails": fails, "listings": len(IDS),
        "hidden_skipped": hidden, "calendar_calls": calls}
```

Four months is four calls per 100 listings and a few seconds. Report any
listing in `fails` (it carries `listing_id`, `status` and `error`; it is left
out of the line) and mention `hidden_skipped` if it isn't zero.

Keep `booked` and `bookable` for every month. They go in the tooltip, and they
are what tells a reader whether a low figure is a problem or three nights of
noise.

**Don't use `wheelhouse_rmGetSegmentAggregatedMetrics` (or the monthly KPIs) as
the source.** In testing (December 2026) both reported fewer than half the
booked nights for future months that the same listings' calendars and accepted
reservations showed, with freshly computed stats. They are fine as a cross-check;
if you use them, call once per month: `dates` takes an array but only honours
the last entry, without an error.

**One listing or a few named listings (no segment):** resolve them with
`wheelhouse_rmGetListings`, set `IDS` to their `wheelhouse_id`s as strings, and
run the same block without the paging.

## Step 2 - the benchmark

`wheelhouse_rmGetMarketTimeSeries` returns **daily** rows; aggregate to months
yourself.

```python
def roll(r):
    agg = {}
    for row in r["data"]:
        m = row["stay_date"][:7]
        a = agg.setdefault(m, {"n":0,"wb":0.0,"woa":0.0})
        nb = row.get("nights_bookable") or 0
        a["n"] += 1; a["wb"] += nb
        a["woa"] += (row.get("occupancy_adjusted") or 0) * nb
    return {m: {"occ_adj": v["woa"]/v["wb"], "bookable_avg": v["wb"]/v["n"]}
            for m, v in agg.items()}

hi = await call_tool("wheelhouse_rmGetMarketTimeSeries",
      {"market_id": 678, "start_date": "2026-09-01", "end_date": "2026-12-31",
       "performance": "high"})
allm = await call_tool("wheelhouse_rmGetMarketTimeSeries",
      {"market_id": 678, "start_date": "2026-09-01", "end_date": "2026-12-31"})
return {"updated_at": hi.get("updated_at"), "high": roll(hi), "whole": roll(allm)}
```

**Neighborhood benchmark (if the user picked it).** Same roll-up, but over the
high-performer series of each neighborhood the segment's listings occupy in the
chosen market, pooled by `nights_bookable` (so a bigger neighborhood counts for
more, as days do within one series). Not bedroom-matched, like the market line.

```python
MARKET, START, END = 678, "2026-09-01", "2026-12-31"   # example values
# NBS = distinct neighborhood_id values of the segment's listings in MARKET

def unwrap(r):
    return r["result"] if isinstance(r, dict) and "result" in r else r

def roll_many(rowsets):
    agg, days = {}, {}
    for rows in rowsets:
        for row in rows:
            m = row["stay_date"][:7]
            a = agg.setdefault(m, {"wb": 0.0, "woa": 0.0})
            days.setdefault(m, set()).add(row["stay_date"])
            nb = row.get("nights_bookable") or 0
            a["wb"] += nb
            a["woa"] += (row.get("occupancy_adjusted") or 0) * nb
    return {m: {"occ_adj": v["woa"] / v["wb"] if v["wb"] else None,
                "bookable_avg": v["wb"] / len(days[m])} for m, v in agg.items()}

hi, whole, skipped, h = [], [], [], None
for nb in NBS:
    p = {"market_id": MARKET, "neighborhood_id": nb, "start_date": START, "end_date": END}
    try:
        h = unwrap(await call_tool("wheelhouse_rmGetNeighborhoodTimeSeries", dict(p, performance="high")))
        w = unwrap(await call_tool("wheelhouse_rmGetNeighborhoodTimeSeries", p))
    except Exception as e:                       # 404 "Market not accessible" = no Pro listing there
        skipped.append([nb, str(e)[-160:]]); continue   # the end holds the reason
    if not (h or {}).get("data"):
        skipped.append([nb, "no high-performer rows"]); continue
    hi.append(h["data"]); whole.append((w or {}).get("data") or [])
return {"updated_at": (h or {}).get("updated_at"), "high": roll_many(hi),
        "whole": roll_many(whole), "used": len(hi), "skipped": skipped}
```

Two calls per neighborhood at about 1–5 seconds each in testing (six
neighborhoods took about 23 seconds in one run; three took about 29 seconds in
another), so keep to about three neighborhoods per `execute` block and split
beyond that; returning `rowsets` per block and
pooling at the end gives the same result. If more than a dozen neighborhoods
are involved, say it will take a few minutes, or suggest the market benchmark.
Report `skipped` neighborhoods and how many of the segment's listings they hold;
if they hold a large share, recommend the market benchmark instead. The chart
needs no neighborhood names; if you show any (from
`wheelhouse_rmGetMarketNeighborhoods`, whose ids and names sit in each GeoJSON
Feature's `properties`), credit "© OpenStreetMap contributors".

**Omit `metric`, or pass exactly one value.** The MCP keeps only the last value
of an array parameter, with no error (checked live on 2026-12-15: a single
`metric` returns that field, a list of two returns only the second). This
roll-up needs both `occupancy_adjusted` and `nights_bookable`, so omit `metric`
and take every field. If the market line comes back flat at zero, a `metric`
list is the likely cause: only its last field came back.

Weight each day by `nights_bookable`, never a plain mean of daily rates: market
inventory moves day to day and an unweighted average quietly overweights thin
days.

The second call (no `performance`) is the whole market, pulled **only** to
compare `bookable_avg` so the reply can say how narrow the tier is. It never
goes on the chart.

The two market calls fit one `execute` block for a four-to-six month window
(each takes several seconds). Blocks have timed out at **30 seconds** in earlier
testing (longer ones have also finished, so the limit may vary): split when a
block would run longer. The sandbox has basic
standard-library modules (`asyncio`, `datetime`, `json`, `math`, `re`,
`statistics`) but no third-party packages, and `call_tool` may wrap results in
`{"result": ...}`.

`bedrooms` and `property_type` are available if the user asks for a
bedroom-matched benchmark; `bedrooms` is an enum read from
`wheelhouse_rmGetMarketBedroomGroups`, not a free number.

## Step 3 - the page

If your client has `dataviz` or `artifact-design` skills, load them before
writing it. Publish it as an artifact where the client supports them;
otherwise save it as an HTML file and give the user the path.

**Colors - Wheelhouse brand, light only.** The brand rule is a white ground,
never a dark page, so commit to one theme and paint every color explicitly
rather than shipping half a dark palette.

| Role | Hex |
|---|---|
| Segment | `#DF00B8` (brand magenta), solid, 2.5px |
| Benchmark | `#57534E` (warm stone), solid, 2.5px |
| Header band | `linear-gradient(90deg, #FF32DB, #DF00B8)` |
| Page / surface | `#FAF9F8` / `#FFFFFF` |
| Ink / secondary / muted | `#121212` / `#57534E` / `#78716C` |
| Rules / grid / axis | `#E7E5E4` / `#EFEDEB` / `#D6D3D1` |
| Table header fill | `#FCE7F6` |

Two series, two hues, no dashes and no light tints - lighter tints would only be
needed to mark last year, and there is no last year here. Both
hexes clear 3:1 on white and clear the CVD and normal-vision gates as a pair.
Magenta is the segment because it is Wheelhouse's "this is you" accent; the
benchmark is a deliberate warm neutral because a benchmark should recede.

**Layout - these seven things and nothing else:**

1. Brand gradient band, an eyebrow reading `<Market> - high performers`, the
   title, and one sentence naming the segment and defining adjusted occupancy.
2. A gap strip above the chart: one small tile per month showing the segment's
   lead or deficit in **percentage points**, signed, magenta when ahead and
   muted grey when behind. Never red - the brand rule is that green means up
   and red is not a brand color. Percentage *points*, always: 42% against a
   benchmark at 55% is -13pp, not -24%.
3. Legend of two toggle chips. Never let the last one be turned off - guard it,
   an empty chart is a bug.
4. The line chart: recessive grid, month labels with the year beneath, 4-5px
   markers with a 2px white ring. Direct labels at the right edge - a short
   colored stroke, the final value in ink, the series short name in muted -
   pushed apart on collision, clamped inside the plot, and dropped below ~580px
   in favour of the legend.
5. Crosshair tooltip listing both visible series at the hovered month, value
   first and series name second, plus the segment's `booked / bookable` night
   counts and the gap in pp. Same readout on keyboard arrow keys.
6. A "Show data table" toggle with every figure including the gap row, so
   nothing lives only in a tooltip. A one-line footer stamp: the benchmark used,
   "on the books, not a forecast", the series' `updated_at`, and the date the
   segment was read.
7. Redraw on resize against measured pixel width - a fixed viewBox scaled down
   turns 12px axis text into 6px on a phone.

**No prose block on the page.** No "what the lines say", no "about this data",
no takeaways, no caveats panel. The artifact is the gap strip, the chart, the
legend, the table and the one-line footer. Everything else - interpretation
*and* caveats - goes in the chat reply.

## Read it out in the chat

Name the benchmark in the first sentence: high performers in `<market>` (or in
the segment's neighborhoods of `<market>`), not the whole market. Then which months the segment leads, which it trails, and
where the gap is widest. Then the caveats that did not go on the page:

- **How narrow the benchmark is** - quote the tier's average `nights_bookable`
  against the whole market's from step 2.
- **A month already underway is not pace.** If the window starts in the current
  month, most of it is settled actuals with only the remaining nights still
  sellable. Say so rather than letting it sit on the same line as forward
  months.
- **Long lead times make small absolute gaps look dramatic.** If the benchmark
  itself is only single-digit occupied, say that before drawing a conclusion -
  at 5% benchmark occupancy a 5pp gap is a handful of bookings.
- **A small segment swings on single bookings.** Quote the segment's bookable
  nights so the reader can size one booking's effect.

Offer two follow-ups in one line each: the whole-market version (a single re-run
with `performance` omitted), and `MCP-occ-heatmap-segment-market` if they want
to see which individual nights are soft.

Occupancy alone doesn't diagnose. Behind the benchmark could be price, minimum
stay, listing quality or a calendar opened late - offer
`MCP-future-rate-overpricing` or `MCP-stly-pacing-calculations` rather than implying a cause.

## When it comes back wrong

- **Segment line far below the calendars** - the segment aggregate or monthly
  KPIs were charted instead of the Step 1 calendar roll-up; they can undercount
  future booked nights. (If you cross-check with the aggregate and get one month
  back instead of several, `dates` was passed as an array: one date per call.)
- **Market line flat at zero, or only `nights_bookable` in the rows** - the
  `metric` parameter was passed. Omit it.
- **Market data empty** - no Pro tier listing in that market, or the window
  falls outside 3 years back / 1 year forward.
- **`404` "Market not accessible"** on a market or neighborhood series - the
  account has no Pro listing in that market. Expected: say so, and pick a
  covered market or drop those neighborhoods (and say how many listings they
  hold).
- **`400` "The date range may cover at most 31 nights"** - a bulk calendar call
  was longer than 31 nights; split the window.
- **Neighborhood line far noisier than expected** - a neighborhood's
  high-performer tier can be very thin. Quote `bookable_avg` against the whole
  neighborhoods' figure, and offer the market benchmark.
- **Benchmark looks suspiciously like the whole market** - the whole-market
  call's result was charted instead of the `performance: "high"` one. They are
  two variables in the same block; check which one reached the page.
- **`TimeoutError ... > 30s`** - too many calls in one `execute` block. Split
  it; don't retry unchanged.
- **`ModuleNotFoundError`** - an import of a module the sandbox doesn't have
  (anything beyond basic standard-library modules).
- **Segment occupancy differs from the app** - the Step 1 figure is adjusted
  occupancy (blocked nights excluded), the right like-for-like against the
  benchmark's `occupancy_adjusted`; the app may be showing unadjusted
  occupancy, or monthly stats that undercount (see Step 1).
- **Four lines on the page** - last year crept in. This skill is two series.

## Feedback to Wheelhouse

If a Wheelhouse MCP tool or RM API call misbehaves in a way the docs don't explain, offer to report it to the Wheelhouse team with `wheelhouse_rmPostFeedback` (the MCP tool for `POST /feedback`). It is for problems with the Wheelhouse API and MCP only: not this skill's own instructions, not the user's pricing questions, and not account support.

- **Report** one issue per item: an error or status code the docs don't explain, or a result that contradicts the docs or itself (`bug`); docs or a tool description that were unclear or wrong and led to a guess or a mistake (`confusing_docs`); something the user needed that no tool or field can do (`missing_capability`). Never send `praise`.
- **Don't report** expected behavior (a `403` on a read-only key, a `429` with `Retry-After`, a documented `warnings` entry), the user's own input mistakes, or data that is simply absent from the account.
- **Write it for someone who wasn't in this conversation:** the tool or endpoint called and its key parameters, what came back, and what you expected and why (quote the doc line if you have it). Set `endpoint` to the method and path when you know it (e.g. `GET /listings/{listing_id}/custom_rates`); otherwise name the MCP tool in the message. Set `listing_id` when the issue is about one listing. At most 4,000 characters. Leave out guest names, contact details and other personal data, API keys and tokens, and any account figures the issue doesn't need.
- **Ask before sending.** Show the user the category, endpoint and message, and send only after they say yes; if they say no, drop it. Raise it at a natural pause, never in the middle of a confirm-and-write step. After sending, pass on the `note` from the response. Nobody replies to feedback, so don't promise a fix or an answer.
- Each user can send 30 items an hour and 100 a day. If this tool returns `429`, stop sending feedback; don't retry.
