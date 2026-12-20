#!/usr/bin/env python3
"""Compare today's indicators with the eve of past Israel/US-Iran rounds.
Every indicator is measured the same way for "now" and for the day before each round, from sources
that keep history (Yahoo daily closes, IMF PortWatch, IODA), so the numbers are comparable.
Usage: python3 compare.py OUT_DIR [PREV_compare.json]
Past rounds never change, so they are taken from the previous file when present; only "now" is re-measured.
"""
import json, sys, time, calendar, datetime as dt, urllib.request, urllib.parse

UA = {"User-Agent": "Mozilla/5.0 (situation-room compare)"}
VER = 3
DAY = 86400
# the day before each round (UTC); the round itself starts the next morning
ROUNDS = [
    {"id": "jun25", "name": "מלחמת 12 הימים", "date": "2025-06-13", "note": "ישראל תוקפת באיראן"},
    {"id": "feb26", "name": "פתיחת מלחמת 2026", "date": "2026-02-28", "note": "ארה״ב וישראל תוקפות באיראן"},
    {"id": "jul26", "name": "קריסת הפסקת האש", "date": "2026-07-08", "note": "חידוש הלחימה בין ארה״ב לאיראן"},
]
# key, Hebrew label, unit, which direction is alarming (+1 up, -1 down)
IND = [
    ("brent7", "נפט ברנט · שינוי בשבוע", "%", 1),
    ("gold7", "זהב · שינוי בשבוע", "%", 1),
    ("vix", "מדד הפחד VIX", "", 1),
    ("ils7", "דולר / שקל · שינוי בשבוע", "%", 1),
    ("ta7", "ת״א 35 · שינוי בשבוע", "%", -1),
    ("def7", "מניות ביטחוניות מול S&P 500 · שבוע", "%", 1),
    ("net", "אינטרנט באיראן · מול שבוע קודם", "%", -1),
    ("hormuz", "ספינות ביום במצר הורמוז (ממוצע שבועי)", "", -1),
]
# a move smaller than this is ordinary noise and does not count as a sign
FLOOR = {"def7": 1.5, "brent7": 2, "gold7": 1.5, "vix": 3, "ils7": 0.7, "ta7": 1.5, "net": 2, "hormuz": 0}
CONTEXT = {"hormuz"}  # a standing condition (the strait has been nearly shut for months), shown but not counted as a sign
NORMAL = {"def7": 0, "brent7": 0, "gold7": 0, "vix": 16, "ils7": 0, "ta7": 0, "hormuz": 90, "net": 100}

def get(url, timeout=30, raw=False):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                b = r.read()
            return b if raw else json.loads(b)
        except Exception as e:
            if attempt == 2: raise
            time.sleep(6 if getattr(e, "code", None) == 429 else 2)

def ts(d): return calendar.timegm(time.strptime(d, "%Y-%m-%d"))
def ymd(t): return time.strftime("%Y-%m-%d", time.gmtime(t))
def med(v): v = sorted(v); return v[len(v) // 2] if v else None

def yahoo_closes(sym, end):
    q = urllib.parse.urlencode({"period1": end - 30 * DAY, "period2": end + DAY, "interval": "1d"})
    r = get(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?{q}")["chart"]["result"][0]
    return [(t, c) for t, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []) if c is not None and t < end]

def chg7(sym, end):
    c = yahoo_closes(sym, end)
    last_t, last = c[-1]
    past = [v for t, v in c if t <= last_t - 7 * DAY]
    return round((last / past[-1] - 1) * 100, 2) if past else None

def def7(end):
    sp = chg7("^GSPC", end); v = [x for x in (chg7(s, end) for s in ("ESLT", "LMT", "RTX", "NOC")) if x is not None]
    return round(sum(v) / len(v) - sp, 2) if v and sp is not None else None

def vix(end): return round(yahoo_closes("^VIX", end)[-1][1], 1)

def hormuz(end):
    q = urllib.parse.urlencode({"where": f"portid='chokepoint6' AND date<'{ymd(end)}' AND date>='{ymd(end - 14 * DAY)}'",
                                "outFields": "date,n_total", "orderByFields": "date DESC", "resultRecordCount": 20, "f": "json"})
    d = get("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Chokepoints_Data/FeatureServer/0/query?" + q)
    v = [f["attributes"]["n_total"] or 0 for f in d.get("features", [])][:7]  # PortWatch runs a few days behind
    return round(sum(v) / len(v), 1) if len(v) >= 4 else None

def net(end):
    d = get(f"https://api.ioda.inetintel.cc.gatech.edu/v2/signals/raw/country/IR?from={end - 8 * DAY}&until={end}&datasource=ping-slash24")
    v = [x for x in d["data"][0][0]["values"] if isinstance(x, (int, float))]
    if len(v) < 50: return None
    day = len(v) // 8
    return round(100 * med(v[-day:]) / med(v[:-day]), 1)

def measure(end):
    """All indicators for the 24 hours before `end` (UTC seconds)."""
    out, err = {}, {}
    jobs = {"brent7": lambda: chg7("BZ=F", end), "gold7": lambda: chg7("GC=F", end), "vix": lambda: vix(end),
            "ils7": lambda: chg7("ILS=X", end), "ta7": lambda: chg7("TA35.TA", end), "def7": lambda: def7(end), "hormuz": lambda: hormuz(end),
            "net": lambda: net(end)}
    for k, fn in jobs.items():
        try: out[k] = fn()
        except Exception as e: out[k] = None; err[k] = str(e)[:100]
    return out, err

def alarm(k, v):
    """0 = normal, 1 = as alarming as it gets on this scale; the sign follows the alarming direction."""
    d = [x for x in IND if x[0] == k][0][3]
    return (v - NORMAL[k]) * d

def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    prev = {}
    if len(sys.argv) > 2:
        try: prev = json.load(open(sys.argv[2], encoding="utf8"))
        except Exception: prev = {}
    old = {r["id"]: r for r in prev.get("rounds", [])} if prev.get("v") == VER else {}
    rounds = []
    for r in ROUNDS:
        o = old.get(r["id"])
        if o and sum(1 for v in o["vals"].values() if v is not None) >= len(IND) - 1: rounds.append(o); continue
        vals, err = measure(ts(r["date"]))
        rounds.append(dict(r, vals=vals, err=err))
    now_t = int(time.time())
    if prev.get("v") == VER and prev.get("now") and now_t - prev["now"]["t"] < 3 * 3600:
        now = prev["now"]
    else:
        vals, err = measure(now_t)
        now = {"t": now_t, "vals": vals, "err": err}
    # per round: how many indicators are now at or past that round's eve level (in the alarming direction)
    for r in rounds:
        hit = tot = 0
        for k, *_ in IND:
            if k in CONTEXT: continue
            a, b = now["vals"].get(k), r["vals"].get(k)
            if a is None or b is None or alarm(k, b) <= FLOOR[k]: continue  # that indicator was calm before the round: says nothing
            tot += 1; hit += alarm(k, a) >= alarm(k, b)
        r["match"] = {"hit": hit, "of": tot}
    res = {"v": VER, "ts": now_t, "ind": [{"k": k, "name": n, "unit": u, "dir": d, "ctx": k in CONTEXT} for k, n, u, d in IND], "normal": NORMAL, "floor": FLOOR, "now": now, "rounds": rounds}
    with open(f"{out_dir}/compare.json", "w", encoding="utf8") as fh: json.dump(res, fh, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({"now": now["vals"], "rounds": {r["id"]: [r["vals"], r["match"]] for r in rounds}}, ensure_ascii=False))

if __name__ == "__main__":
    main()
