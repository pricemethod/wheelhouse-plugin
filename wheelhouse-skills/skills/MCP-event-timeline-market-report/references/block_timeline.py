# Timeline block - market + events for the 12-month timeline. Paste into ONE Wheelhouse
# `execute` call. Fill in the CONFIG values. Nothing else should need editing.
# Returns compact JSON (daily arrays, no raw rows) - save it as report.json.
import datetime

# ---------------- CONFIG ----------------
MARKET_ID = 0                 # market_id from wheelhouse_rmGetMarketReport
TODAY = "YYYY-MM-DD"          # today's date
COUNTRY = "US"                # market country (ISO 2-letter, the country_code used with rmGetMarketReport);
                              # picks the holiday table that is left out of baselines
EXTRA_HOLIDAY_NIGHTS = []     # optional ISO dates (nights) the user wants treated as holidays too
EVENTS = [
    # {"name": "Great American Beer Festival", "dates_label": "Oct 2027 (TBA)",
    #  "next_start": "2027-10-09", "next_end": "2027-10-10", "tba": True, "note": "",
    #  "editions": [{"label": "\u201924", "start": "2024-10-10", "end": "2024-10-12"},
    #               {"label": "\u201925", "start": "2025-10-09", "end": "2025-10-11"}]},
    # Season-long context (drawn as a thin bar, not rated, not in the tables):
    # {"name": "National Western Stock Show", "dates_label": "Jan 9-24, 2027",
    #  "next_start": "2027-01-09", "next_end": "2027-01-24", "context": True},
]
# ----------------------------------------
HIGH_SCORE = 20      # tier thresholds (see SKILL.md, "Scoring")
MID_SCORE = 8
BASE_WEEKS = 4       # same-weekday baseline, weeks either side

D = datetime.date
ONE = datetime.timedelta(days=1)
def P(s): return D.fromisoformat(s)
def S(d): return d.isoformat()
def add_months(d, n):
    y = d.year + (d.month - 1 + n) // 12
    m = (d.month - 1 + n) % 12 + 1
    return D(y, m, 1)
def unwrap(r):
    if isinstance(r, dict) and "result" in r and "data" not in r:
        return r["result"]
    return r

today = P(TODAY)
tl_start = today + ONE                                  # rolling 12 months:
tl_end = today + datetime.timedelta(days=364)           # the API rejects end dates past today + 364
LY_SHIFT = datetime.timedelta(days=364)                 # 52 weeks back keeps weekdays aligned

def ev_nights(start, end):
    # night before day one through the night before the last day
    s = P(start); e = P(end)
    n = max((e - s).days, 0) + 1
    return [s - ONE + datetime.timedelta(days=k) for k in range(n)]

# --- HOLIDAYS START (identical in every skill that uses it; edit all copies together) ---
# National holiday NIGHTS to leave out of "normal demand" baselines, by market country
# (ISO 3166 alpha-2, from the listing's location.country). A night is the date a guest
# sleeps there, so a Monday holiday weekend is the Fri, Sat and Sun nights before it.
# National holidays only: regional ones (states, provinces, cities) and school holidays
# are not included. Countries without a table return an empty set; say so in the output
# ("no built-in holiday table for XX") and never fall back to the US table.
# extra_nights: dates the user supplies (local holidays, events), as datetime.date objects.
import datetime as _dt
_ONE = _dt.timedelta(days=1)

def _easter(y):
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4
    f = (b + 8) // 25; g = (b - f + 1) // 3; h = (19 * a + b - d - g + 15) % 30
    i = c // 4; k = c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31; dy = (h + l - 7 * m + 114) % 31 + 1
    return _dt.date(y, mo, dy)

def _nth_wd(y, m, wd, n):          # wd: Mon=0 .. Sun=6
    d = _dt.date(y, m, 1)
    while d.weekday() != wd: d += _ONE
    return d + _dt.timedelta(days=7 * (n - 1))

def _last_wd(y, m, wd):
    d = (_dt.date(y + (m == 12), m % 12 + 1, 1)) - _ONE
    while d.weekday() != wd: d -= _ONE
    return d

def _span(a, b):                    # nights a..b inclusive
    return {a + _dt.timedelta(days=k) for k in range((b - a).days + 1)}

def _mon_weekend(mon):              # Fri, Sat, Sun nights before a Monday holiday
    return _span(mon - _dt.timedelta(days=3), mon - _ONE)

def _day(d):                        # the night before a single-day holiday and the night of it
    return {d - _ONE, d}

HOLIDAY_COUNTRIES = ("US", "CA", "MX", "BR", "GB", "AU", "IT")

def holiday_nights(y, country, extra_nights=()):
    c = (country or "").upper()
    E = _easter(y)
    D = _dt.date
    xmas = _span(D(y, 12, 20), D(y, 12, 31)) | {D(y, 1, 1)}   # Christmas - New Year
    out = set()
    if c == "US":
        th = _nth_wd(y, 11, 3, 4)                              # Thanksgiving: Wed-Sat nights
        out |= _span(th - _ONE, th + _dt.timedelta(days=2)) | xmas
        out |= _span(D(y, 7, 1), D(y, 7, 5))                   # July 4th
        out |= _mon_weekend(_last_wd(y, 5, 0)) | _mon_weekend(_nth_wd(y, 9, 0, 1))  # Memorial, Labor Day
        out |= _mon_weekend(_nth_wd(y, 1, 0, 3)) | _mon_weekend(_nth_wd(y, 2, 0, 3))  # MLK, Presidents Day
        out |= _span(E - _dt.timedelta(days=2), E - _ONE)      # Easter weekend (Fri, Sat nights)
    elif c == "CA":
        out |= xmas | _span(E - _dt.timedelta(days=3), E)      # Good Friday - Easter
        vic = _dt.date(y, 5, 24)
        while vic.weekday() != 0: vic -= _ONE                  # Victoria Day: Monday on or before May 24
        out |= _mon_weekend(vic) | _day(D(y, 7, 1))            # Canada Day
        out |= _mon_weekend(_nth_wd(y, 8, 0, 1)) | _mon_weekend(_nth_wd(y, 9, 0, 1))  # Civic, Labour Day
        out |= _mon_weekend(_nth_wd(y, 10, 0, 2))              # Thanksgiving
    elif c == "MX":
        out |= xmas | _span(E - _dt.timedelta(days=7), E - _ONE)  # Semana Santa
        out |= _mon_weekend(_nth_wd(y, 2, 0, 1)) | _mon_weekend(_nth_wd(y, 3, 0, 3))  # Constitution, Juarez
        out |= _mon_weekend(_nth_wd(y, 11, 0, 3))              # Revolution Day
        out |= _span(D(y, 9, 14), D(y, 9, 16)) | _span(D(y, 10, 31), D(y, 11, 2))  # Independence, Day of the Dead
    elif c == "BR":
        out |= xmas | _span(E - _dt.timedelta(days=51), E - _dt.timedelta(days=47))  # Carnival Fri-Tue nights
        out |= _span(E - _dt.timedelta(days=3), E - _ONE)      # Holy Thursday - Saturday nights
        cc = E + _dt.timedelta(days=60)                        # Corpus Christi (Thu) and the long weekend
        out |= _span(cc - _ONE, cc + _dt.timedelta(days=2))
        for m, d in ((4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20)):
            out |= _day(D(y, m, d))
    elif c == "GB":
        out |= xmas | _span(E - _dt.timedelta(days=3), E)      # Good Friday - Easter Monday
        out |= _mon_weekend(_nth_wd(y, 5, 0, 1)) | _mon_weekend(_last_wd(y, 5, 0))  # May bank holidays
        out |= _mon_weekend(_last_wd(y, 8, 0))                 # Summer bank holiday
    elif c == "AU":
        out |= xmas | _day(D(y, 1, 26)) | _span(E - _dt.timedelta(days=3), E)  # Australia Day, Easter
        out |= _day(D(y, 4, 25)) | _mon_weekend(_nth_wd(y, 6, 0, 2))  # Anzac Day, King's Birthday (most states)
    elif c == "IT":
        out |= xmas | _day(D(y, 1, 6)) | _span(E - _dt.timedelta(days=2), E)  # Epiphany, Easter - Pasquetta
        for m, d in ((4, 25), (5, 1), (6, 2), (11, 1), (12, 8)):
            out |= _day(D(y, m, d))
        out |= _span(D(y, 8, 10), D(y, 8, 17))                 # Ferragosto week
    out |= {d for d in extra_nights if d.year == y}
    return out
# --- HOLIDAYS END ---

# ---- every date the report needs ----
blocked = set()
all_nights = []
for ev in EVENTS:
    if ev.get("context"): continue
    for ed in ev.get("editions", []):
        ns = ev_nights(ed["start"], ed["end"])
        ed["_n"] = ns
        all_nights += ns
        blocked.update(ns)
for y in range(today.year - 4, today.year + 2):
    blocked.update(holiday_nights(y, COUNTRY, [P(s) for s in EXTRA_HOLIDAY_NIGHTS]))
holiday_note = (None if (COUNTRY or "").upper() in HOLIDAY_COUNTRIES else
                "No built-in holiday table for %s: only the events listed and any holiday nights you supplied are left out of baselines." % (COUNTRY or "this country"))

earliest_ok = today - datetime.timedelta(days=365 * 3 - 5)   # API keeps 3 years back
ref_start = add_months(today.replace(day=1), -12)
start = min(tl_start - LY_SHIFT, ref_start)
if all_nights:
    start = min(start, min(all_nights) - datetime.timedelta(days=7 * BASE_WEEKS))
start = max(start, earliest_ok)

r = unwrap(await call_tool("wheelhouse_rmGetMarketTimeSeries",
           {"market_id": MARKET_ID, "start_date": S(start), "end_date": S(tl_end)}))
currency = r.get("currency")
updated_at = r.get("updated_at")
def clean(rows):
    out = {}
    for row in rows:
        if row.get("occupancy_adjusted") is not None and (row.get("nights_bookable") or 0) > 0:
            out[row["stay_date"]] = row
    return out
day = clean(r.get("data", []))

def agg(dates, src):
    rows = [src[S(d)] for d in dates if S(d) in src]
    if not rows: return None
    b = sum(x["nights_bookable"] for x in rows)
    booked = sum(x["occupancy_adjusted"] * x["nights_bookable"] for x in rows)
    avail = b - booked
    adr = None
    if booked > 0:
        adr = sum((x.get("adr_w_fees") or 0) * x["occupancy_adjusted"] * x["nights_bookable"] for x in rows) / booked
    ask = None
    if avail > 0:
        ask = sum((x.get("asking_rate_w_fees") or 0) * (1 - x["occupancy_adjusted"]) * x["nights_bookable"] for x in rows) / avail
    return {"occ": booked / b, "adr": adr, "ask": ask, "booked": booked,
            "bookable": b, "listings": b / len(rows), "days": len(rows)}

def month_dates(m0):
    m1 = add_months(m0, 1)
    return [m0 + datetime.timedelta(days=k) for k in range((m1 - m0).days)]
def rnd(v, n):
    return None if v is None else round(v, n)

# ---- trailing-12-month reference ----
ref = []
for i in range(12):
    m0 = add_months(ref_start, i)
    a = agg(month_dates(m0), day)
    if a: ref.append({"month": S(m0)[:7], "occ": a["occ"], "listings": a["listings"],
                      "booked": a["booked"], "bookable": a["bookable"]})
ref_avg = None
reference = None
if ref:
    ref_avg = sum(x["booked"] for x in ref) / sum(x["bookable"] for x in ref)
    pk = max(ref, key=lambda x: x["occ"]); sf = min(ref, key=lambda x: x["occ"])
    reference = {"from": ref[0]["month"], "to": ref[-1]["month"], "avg_occ": rnd(ref_avg, 3),
                 "peak": {"month": pk["month"], "occ": rnd(pk["occ"], 3)},
                 "soft": {"month": sf["month"], "occ": rnd(sf["occ"], 3)},
                 "listings": round(sum(x["listings"] for x in ref) / len(ref))}

# ---- daily series for the chart ----
cur_occ = []; ly_occ = []; ly_adr = []; cur_bk = []
d = tl_start
while d <= tl_end:
    c = day.get(S(d)); l = day.get(S(d - LY_SHIFT))
    cur_occ.append(rnd(c["occupancy_adjusted"], 3) if c else None)
    cur_bk.append(round(c["nights_bookable"]) if c else None)
    ly_occ.append(rnd(l["occupancy_adjusted"], 3) if l else None)
    ly_adr.append(round(l["adr_w_fees"]) if (l and l.get("adr_w_fees")) else None)
    d += ONE
months = []                                             # axis labels: weighted month figures
m0 = tl_start.replace(day=1)
while m0 <= tl_end:
    ds = [x for x in month_dates(m0) if tl_start <= x <= tl_end]
    a1 = agg(ds, day); a2 = agg([x - LY_SHIFT for x in ds], day)
    months.append({"month": S(m0)[:7], "days": len(ds),
                   "occ": rnd(a1["occ"], 3) if a1 else None, "occ_ly": rnd(a2["occ"], 3) if a2 else None})
    m0 = add_months(m0, 1)

# ---- events ----
events = []; unrated = []; context = []
for ev in EVENTS:
    if ev.get("context"):
        context.append({"name": ev["name"], "dates_label": ev.get("dates_label", ""),
                        "next_start": ev["next_start"], "next_end": ev.get("next_end", ev["next_start"])})
        continue
    eds = []
    for ed in ev.get("editions", []):
        ns = [n for n in ed["_n"] if n < today]
        if not ns or len(ns) < len(ed["_n"]):
            continue                                   # edition not fully in the past
        base = set()
        for n in ns:
            for k in range(1, BASE_WEEKS + 1):
                for sg in (-1, 1):
                    c = n + datetime.timedelta(days=7 * k * sg)
                    if c not in blocked and c < today: base.add(c)
        a = agg(ns, day); b = agg(sorted(base), day)
        if a is None or b is None: continue
        eds.append({"label": ed["label"], "start": ed["start"], "end": ed["end"],
                    "occ": a["occ"], "base": b["occ"], "adr": a["adr"],
                    "base_adr": b["adr"], "booked": a["booked"], "listings": a["listings"],
                    "nights": len(ns), "base_nights": len(base)})
    if not eds:
        unrated.append({"name": ev["name"], "dates_label": ev.get("dates_label", ""),
                        "next_start": ev.get("next_start", ""), "next_end": ev.get("next_end", ev.get("next_start", "")),
                        "tba": bool(ev.get("tba")), "note": ev.get("note", ""),
                        "reason": "No past edition inside the market data"})
        continue
    occ = sum(e["occ"] for e in eds) / len(eds)
    base = sum(e["base"] for e in eds) / len(eds)
    lift = (occ - base) * 100
    bk = sum(e["booked"] for e in eds)
    adr = sum((e["adr"] or 0) * e["booked"] for e in eds) / bk if bk else None
    prems = [e["adr"] / e["base_adr"] - 1 for e in eds if e["adr"] and e["base_adr"]]
    prem = sum(prems) / len(prems) * 100 if prems else 0
    level = (occ - ref_avg) * 100 if ref_avg is not None else 0
    score = lift + 0.4 * prem + 0.3 * level
    tier = "high" if score >= HIGH_SCORE else ("mid" if score >= MID_SCORE else "low")
    events.append({"name": ev["name"], "dates_label": ev.get("dates_label", ""),
                   "next_start": ev.get("next_start", ""), "next_end": ev.get("next_end", ev.get("next_start", "")),
                   "tba": bool(ev.get("tba")), "note": ev.get("note", ""),
                   "occ": rnd(occ, 3), "base_occ": rnd(base, 3), "lift_pts": rnd(lift, 1),
                   "adr": rnd(adr, 0), "adr_prem": rnd(prem, 1), "score": rnd(score, 1), "tier": tier,
                   "listings": round(eds[-1]["listings"]),
                   "editions": [{"label": e["label"], "start": e["start"], "end": e["end"],
                                 "occ": rnd(e["occ"], 3), "base_occ": rnd(e["base"], 3),
                                 "lift_pts": rnd((e["occ"] - e["base"]) * 100, 1), "adr": rnd(e["adr"], 0),
                                 "adr_prem": rnd((e["adr"] / e["base_adr"] - 1) * 100, 1) if (e["adr"] and e["base_adr"]) else None,
                                 "nights": e["nights"], "base_nights": e["base_nights"]} for e in eds]})

events.sort(key=lambda e: e["next_start"])
return {"market_id": MARKET_ID, "currency": currency, "data_updated_at": updated_at,
        "data_from": S(start), "data_to": S(tl_end), "generated": TODAY,
        "reference": reference,
        "series": {"start": S(tl_start), "end": S(tl_end), "occ": cur_occ, "occ_ly": ly_occ,
                   "adr_ly": ly_adr, "bookable": cur_bk},
        "months": months, "events": events, "unrated": unrated, "context": context,
        "holiday_country": COUNTRY, "holiday_note": holiday_note}
