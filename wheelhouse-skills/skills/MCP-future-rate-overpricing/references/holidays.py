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
