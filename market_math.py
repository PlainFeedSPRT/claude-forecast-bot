"""Realistic price ranges from history, for questions about market prices. No AI, standard library only.

Method: take past daily moves, divide each by how jumpy the market was at the time, then replay random
past days at today's jumpiness. If anything fails, the bot simply carries on without this hint.
"""
import csv
import io
import json
import math
import random
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

QS = (.05, .1, .25, .5, .75, .9, .95)
NAMES = [("s&p 500 futures", "ES=F"), ("nasdaq-100 futures", "NQ=F"), ("nasdaq 100 futures", "NQ=F"),
         ("crude oil futures", "CL=F"), ("wti", "CL=F"), ("brent", "BZ=F"), ("gold", "GC=F"), ("silver", "SI=F"),
         ("natural gas", "NG=F"), ("s&p 500", "^GSPC"), ("dow jones", "^DJI"), ("nasdaq composite", "^IXIC"),
         ("russell 2000", "^RUT"), ("nikkei", "^N225"), ("ftse 100", "^FTSE"), ("10y yield", "^TNX"), ("10-year treasury", "^TNX"),
         ("bitcoin", "BTC-USD"), ("btc", "BTC-USD"), ("ethereum", "ETH-USD"), ("solana", "SOL-USD"),
         ("nvidia", "NVDA"), ("apple", "AAPL"), ("microsoft", "MSFT"), ("alphabet", "GOOGL"), ("amazon", "AMZN"),
         ("tesla", "TSLA"), ("palantir", "PLTR"), ("eur/usd", "EURUSD=X"), ("usd/jpy", "JPY=X")]
PRICE = re.compile(r"clos|price|return|yield|settle|trade (above|below|at)|market cap|vix|exchange rate|value of", re.I)
YIELDS = ("^TNX",)
# New York Stock Exchange holidays
CLOSED = {date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26), date(2027, 5, 31),
          date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6), date(2027, 11, 25), date(2027, 12, 24)}


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def yahoo(sym):
    """{day: close} for five years. The last entry can be today's live price."""
    d = json.loads(fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym) + "?range=5y&interval=1d"))
    r = d["chart"]["result"][0]
    return {datetime.fromtimestamp(t, timezone.utc).date(): c
            for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c}


def vix():
    """[(day, high, close)] since 1990, from Cboe."""
    rows = csv.DictReader(io.StringIO(fetch("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv")))
    return [(datetime.strptime(r["DATE"], "%m/%d/%Y").date(), float(r["HIGH"]), float(r["CLOSE"])) for r in rows]


def scaled(moves):
    """Each day's move divided by the jumpiness known the day before, plus today's jumpiness."""
    base = sum(m * m for m in moves[:60]) / 60
    fast, z, hist = base, [], list(moves[:60])
    for i, m in enumerate(moves):
        if i >= 60:
            year = moves[max(0, i - 250):i]
            sd = math.sqrt(0.5 * fast + 0.5 * sum(x * x for x in year) / len(year)) or 1e-9
            z.append(m / sd)
            fast = 0.94 * fast + 0.06 * min(m * m, 16 * sd * sd)
    lean = 0.75 * sum(z) / len(z)  # a five-year boom says little about the next two weeks
    z = [x - lean for x in z]
    year = moves[-250:]
    return z, math.sqrt(0.5 * fast + 0.5 * sum(x * x for x in year) / len(year))


def simulate(series, days, rnd, n=3000):
    """series: lists of daily moves on the same days. -> n total moves per series, same random days for all."""
    done = [scaled(m) for m in series]
    size = min(len(z) for z, _ in done)
    out = []
    for _ in range(n):
        pick = [rnd.randrange(size) for _ in range(days)]
        out.append([sum(z[-size + i] for i in pick) * sd for z, sd in done])
    return out


def moves(closes, sym):
    return ([b - a for a, b in zip(closes, closes[1:])] if sym in YIELDS
            else [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0])


def spots(v, qs=QS):
    v = sorted(v)
    return [v[min(int(q * len(v)), len(v) - 1)] for q in qs]


def level(closes, sym, days, rnd):
    last = closes[-1]
    return [last + m[0] if sym in YIELDS else last * math.exp(m[0]) for m in simulate([moves(closes, sym)], days, rnd)]


def gap(a, b, days, rnd):
    """Percent return of a minus percent return of b."""
    return [100 * (math.exp(x) - math.exp(y)) for x, y in simulate([moves(a, ""), moves(b, "")], days, rnd)]


def vix_ahead(rows, days, peak):
    """VIX over the next `days` (highest point, or the last close), from past stretches that began near today's level."""
    now = rows[-1][2]
    pool = sorted(((max(h for _, h, _ in rows[i + 1:i + 1 + days]) if peak else rows[i + days][2]) / rows[i][2],
                   math.exp(-(math.log(rows[i][2] / now) / 0.2) ** 2 / 2)) for i in range(len(rows) - days))
    tot, run, out, qs = sum(w for _, w in pool), 0, [], list(QS)
    for r, w in pool:
        run += w / tot
        while qs and run >= qs[0]:
            out.append(now * r)
            qs.pop(0)
    return out + [now * pool[-1][0]] * len(qs)


def days_left(end, sym, today):
    n = (end - today).days
    if sym.endswith("-USD"):
        return max(n, 1)
    return max(sum((day := today + timedelta(d)).weekday() < 5 and day not in CLOSED for d in range(1, n + 1)), 1)


def since(last, today):
    """Count from the day of the last price, so tonight's run before a Monday still counts Monday."""
    return max(min(last, today), today - timedelta(5))


def assets(q):
    """Symbols named in the question, in the order they appear."""
    title = q["title"]
    low, hits = title.lower(), {}
    for m in re.finditer(r"\((?:NASDAQ|NYSE|Nasdaq|NYSEARCA|AMEX)\s*:\s*([A-Z.\-]{1,6})\)", title):
        hits[m.start()] = m[1].replace(".", "-")
    for name, sym in NAMES:
        m = re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z]| medal)", low)
        if m and sym not in hits.values() and not (sym == "^GSPC" and "ES=F" in hits.values()):
            hits[m.start()] = sym
    return [hits[k] for k in sorted(hits)]


def line(vals, unit=""):
    return ", ".join(f"{int(q * 100)}%: {v:.4g}{unit}" for q, v in zip(QS, vals))


def hint(q, today=None):
    """Text for the forecaster, or an empty string."""
    title = q["title"]
    if not PRICE.search(title) or re.search(r"\bratio\b", title, re.I):
        return ""
    today = today or datetime.now(timezone.utc).date()
    end = q.get("scheduled_resolve_time")
    end = datetime.fromisoformat(end.replace("Z", "+00:00")).date() if end else today + timedelta(10)
    if not 0 <= (end - today).days <= 400:
        return ""
    rnd, out = random.Random(7), []
    if re.search(r"\bvix\b", title, re.I):
        rows = vix()
        n = days_left(end, "", since(rows[-1][0], today))
        if re.search(r"max|highest|peak|high", title, re.I):
            out.append(f"Highest VIX over the next {n} trading days, last close {rows[-1][2]:g} on {rows[-1][0]}: {line(vix_ahead(rows, n, True))}")
        else:
            out.append(f"VIX close {n} trading days from now, last close {rows[-1][2]:g}: {line(vix_ahead(rows, n, False))}")
    else:
        syms = assets(q)[:2]
        if not syms:
            return ""
        data = {s: yahoo(s) for s in syms}
        for s in syms:
            c, n = [data[s][d] for d in sorted(data[s])], days_left(end, s, since(max(data[s]), today))
            out.append(f"{s}, {n} {'days' if s.endswith('-USD') else 'trading days'} from now, last {c[-1]:.6g}: {line(spots(level(c, s, n, rnd)))}")
        if len(syms) == 2 and re.search(r"exceed|outperform|more than|higher than|versus|vs", title, re.I):
            both = sorted(set(data[syms[0]]) & set(data[syms[1]]))
            n = days_left(end, syms[0], since(both[-1], today))
            g = gap([data[syms[0]][d] for d in both], [data[syms[1]][d] for d in both], n, rnd)
            out.append(f"Percent return of {syms[0]} minus {syms[1]} over {n} trading days: {line(spots(g))}")
    return ("# Computed ranges (from price history, not a view)\n" + "\n".join(out) +
            "\nThese run from the latest price to the question's end date. Check that they match the question's own dates and "
            "definition, and widen or shift only for a known reason such as earnings, a Fed meeting or option prices.\n")
