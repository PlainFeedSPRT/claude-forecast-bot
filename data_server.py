"""Direct data feeds for the forecaster, offered to Claude as tools (MCP over stdin/stdout). Read-only, no keys.

  python data_server.py                      started by bot.py, not by hand
  python data_server.py odds "fed january"   try one tool from the command line
"""
import csv
import html
import io
import ipaddress
import json
import random
import re
import socket
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import market_math as mm

UA = "claude-forecast-bot/1.0"
BROWSER = "Mozilla/5.0"
CAP = 3_000_000
BLOCKED = ("metaculus.com",)  # no copying the crowd


def public(url):
    """Only ordinary public web pages: nothing on this computer or its network."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or u.username:
        raise ValueError("only normal http(s) addresses are allowed")
    if any(host == b or host.endswith("." + b) for b in BLOCKED):
        raise ValueError("that site is off limits for this bot")
    for info in socket.getaddrinfo(host, u.port or 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise ValueError("only public addresses are allowed")
    return url


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


WEB = urllib.request.build_opener(Redirects)


def get(url, agent=UA, rng=None, timeout=25):
    head = {"User-Agent": agent, "Accept": "*/*"}
    if rng:
        head["Range"] = f"bytes={rng[0]}-{rng[1]}"
    with WEB.open(urllib.request.Request(public(url), headers=head), timeout=timeout) as r:
        return r.read(CAP), r.headers


def text(url, agent=UA):
    return get(url, agent)[0].decode("utf-8", "replace")


def q(s):
    return urllib.parse.quote(s)


def plain(t):
    t = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", " ", t)
    t = re.sub(r"(?i)</t[dh]>", " | ", t)
    t = re.sub(r"(?i)<(br|/p|/li|/h\d|/tr|/div)[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\xa0]+", " ", t)).strip()


# ---------------------------------------------------------------- tools
def news(query):
    out = []
    for url in (f"https://www.bing.com/news/search?q={q(query)}&format=rss", f"https://news.google.com/rss/search?q={q(query)}&hl=en-US&gl=US&ceid=US:en"):
        try:
            for it in re.findall(r"(?s)<item>(.*?)</item>", text(url, BROWSER))[:12]:
                f = {k: plain(html.unescape(m[1])) if (m := re.search(rf"(?s)<{k}[^>]*>(.*?)</{k}>", it)) else ""
                     for k in ("title", "link", "description", "pubDate", "News:Source", "source")}
                real = urllib.parse.parse_qs(urllib.parse.urlsplit(f["link"]).query).get("url", [f["link"]])[0]
                out.append(f"- {f['pubDate'][5:16]} | {f['News:Source'] or f['source']} | {f['title']}\n  {f['description'][:260]}\n  {real[:300]}")
        except Exception:
            continue
        if len(out) >= 5:
            break
    return "\n".join(out) or "No news found. Try fewer words."


def kalshi(query):
    d = json.loads(text(f"https://api.elections.kalshi.com/v1/search/series?query={q(query)}&page_size=6", BROWSER))
    out = []
    for e in d.get("current_page", []):
        rows = [f"    {m.get('yes_subtitle') or m['ticker']}: bid {m.get('yes_bid')}c, ask {m.get('yes_ask')}c, last {m.get('last_price')}c, closes {str(m.get('close_ts'))[:10]}"
                for m in e.get("markets", []) if not m.get("result")][:12]
        if rows:
            out.append(f"  {e.get('event_title')} ({e.get('event_subtitle')}), {e.get('total_volume', 0):,} contracts traded, ticker {e.get('event_ticker')}\n" + "\n".join(rows))
    return out[:5]


def polymarket(query):
    d = json.loads(text(f"https://gamma-api.polymarket.com/public-search?q={q(query)}&limit_per_type=6&events_status=active", BROWSER))
    out = []
    for e in d.get("events") or []:
        rows = []
        for m in e.get("markets") or []:
            if m.get("closed") or not m.get("outcomePrices"):
                continue
            names, prices = json.loads(m["outcomes"]), json.loads(m["outcomePrices"])
            rows.append(f"    {m.get('groupItemTitle') or m['question']}: {names[0]} {float(prices[0]):.1%} (${float(m.get('volume') or 0):,.0f} traded)")
        if rows and not e.get("closed"):
            rule = re.sub(r"\s+", " ", (e["markets"][0].get("description") or ""))[:350]
            out.append(f"  {e['title']}, ends {str(e.get('endDate'))[:10]}\n" + "\n".join(rows[:12]) + f"\n    Rules: {rule}")
    return out[:5]


def manifold(query):
    d = json.loads(text(f"https://api.manifold.markets/v0/search-markets?term={q(query)}&limit=6&filter=open"))
    return [f"  {m['question']}: {m['probability']:.0%} ({m.get('uniqueBettorCount', 0)} traders, play money)"
            for m in d if m.get("probability") is not None]


def odds(query):
    def safe(f):
        try:
            return "\n".join(f(query)) or "  nothing found"
        except Exception as e:
            return f"  not available ({type(e).__name__})"
    with ThreadPoolExecutor(3) as ex:
        k, p, m = ex.map(safe, (kalshi, polymarket, manifold))
    return f"Kalshi (real money):\n{k}\n\nPolymarket (real money):\n{p}\n\nManifold (play money):\n{m}\n\nCheck that the rules and dates match before using any of these."


def prices(symbol, end_date="", minus_symbol=""):
    today, rnd = datetime.now(timezone.utc).date(), random.Random(7)
    end = date.fromisoformat(end_date) if end_date else today + timedelta(14)
    if not 0 <= (end - today).days <= 400:
        raise ValueError("end_date must be within the next 400 days")
    n, sym = mm.days_left(end, symbol, today), symbol.upper()
    if sym in ("VIX", "^VIX"):
        rows = mm.vix()
        return ("Last closes: " + ", ".join(f"{d} {v:g} (high {h:g})" for d, h, v in rows[-8:]) +
                f"\nClose {n} trading days ahead: {mm.line(mm.vix_ahead(rows, n, False))}\nHighest point over those days: {mm.line(mm.vix_ahead(rows, n, True))}")
    data = mm.yahoo(sym)
    days = sorted(data)
    c = [data[d] for d in days]
    out = "Last closes: " + ", ".join(f"{d} {data[d]:.6g}" for d in days[-8:]) + " (the newest can be a live price)"
    out += f"\nRange on {end}, {n} trading days ahead, from past moves: {mm.line(mm.spots(mm.level(c, sym, n, rnd)))}"
    if minus_symbol:
        b = mm.yahoo(minus_symbol.upper())
        both = sorted(set(data) & set(b))
        out += f"\nPercent return of {sym} minus {minus_symbol.upper()} from now: {mm.line(mm.spots(mm.gap([data[d] for d in both], [b[d] for d in both], n, rnd)))}"
    return out


def fred(series_id, periods_ahead=1):
    k = int(periods_ahead)
    rows = [(r[0], float(r[1])) for r in list(csv.reader(io.StringIO(text(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={q(series_id.upper())}"))))[1:] if r[1] not in (".", "")]
    if len(rows) < k + 12:
        raise ValueError("too little history")
    v = [x for _, x in rows]
    ch = [b - a for a, b in zip(v, v[k:])][-120:]
    out = f"{series_id.upper()}, newest first: " + ", ".join(f"{d} {x:g}" for d, x in rows[:-25:-1])
    out += f"\nChange over {k} period(s), last {len(ch)} cases: " + mm.line(mm.spots(ch))
    if min(v[-120:]) > 0:
        pc = [100 * (b / a - 1) for a, b in zip(v, v[k:])][-120:]
        out += f"\nSame in percent: {mm.line(mm.spots(pc), '%')}"
    return out + "\nThese are today's revised values. A question may use the first published number."


def nbm(station):
    """One station's block from NOAA's 35 MB bulletin, found by jumping around the sorted file."""
    base = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/blend/prod/"
    now = datetime.now(timezone.utc)
    for back in range(1, 40):
        t = now - timedelta(hours=back)
        if t.hour not in (1, 7, 13, 19):
            continue
        url = f"{base}blend.{t:%Y%m%d}/{t:%H}/text/blend_nbptx.t{t:%H}z"
        try:
            size = int(get(url, rng=(0, 10))[1]["Content-Range"].split("/")[1])
            break
        except Exception:
            continue
    else:
        raise ValueError("no recent bulletin")
    head, lo, hi = re.compile(rb"(?m)^ *(\w+) +NBM +NBP GUIDANCE"), 0, size
    while hi - lo > 12000:
        mid = (lo + hi) // 2
        m = head.search(get(url, rng=(mid, min(mid + 12000, size - 1)))[0])
        if not m or m[1].decode() > station:
            hi = mid
        else:
            lo = mid
    b = get(url, rng=(max(lo - 200, 0), min(lo + 30000, size - 1)))[0].decode("ascii", "replace")
    m = re.search(rf"(?s)(?m:^) *{station} +NBM +NBP GUIDANCE.*?(?=\n *\w+ +NBM +NBP GUIDANCE|\Z)", b)
    if not m:
        raise ValueError("station not in the bulletin")
    keep = [x for x in m[0].splitlines()[:5]] + [x for x in m[0].splitlines()[5:] if re.match(r" *(TXN|Q24P|S24P|I24P)", x)]
    return "\n".join(keep)


def us_weather(station):
    s = station.upper().strip()
    if not re.fullmatch(r"[A-Z]{4}", s):
        raise ValueError("use the four-letter station, for example KMSP")

    def noaa():
        lon, lat = json.loads(text(f"https://api.weather.gov/stations/{s}"))["geometry"]["coordinates"]
        p = json.loads(text(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}"))["properties"]
        f = json.loads(text(p["forecast"]))["properties"]["periods"]
        return "\n".join(f"  {x['name']}: {x['temperature']}F, rain/snow chance {(x.get('probabilityOfPrecipitation') or {}).get('value') or 0}%, {x['detailedForecast'][:220]}" for x in f)

    def safe(f, *a):
        try:
            return f(*a)
        except Exception as e:
            return f"not available ({type(e).__name__}: {e})"
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(safe, noaa), ex.submit(safe, nbm, s)
    return (f"National Weather Service forecast for {s}:\n{a.result()}\n\nNational Blend of Models percentiles (P1=10%, P2=25%, P5=50%, P7=75%, P9=90%). "
            "TXN = high and low in F (the 00 UTC column is the day's high, 12 UTC the night's low). Q24 = 24-hour rain in 0.01 inch, "
            f"S24 = 24-hour snow in 0.1 inch, I24 = ice:\n{b.result()}")


def read_page(url, find=""):
    raw, head = get(url, BROWSER)
    kind = head.get("Content-Type", "")
    if "pdf" in kind or raw[:4] == b"%PDF":
        return "This is a PDF. Use WebFetch for it."
    t = raw.decode("utf-8", "replace")
    t = plain(t) if "html" in kind or t.lstrip()[:1] == "<" else t
    if find:
        at = [m.start() for m in re.finditer(re.escape(find), t, re.I)][:8]
        if not at:
            return f"'{find}' is not on the page. The page starts: {t[:1500]}"
        out, last = [], -1
        for i in at:
            if i > last:
                out.append(t[max(i - 700, 0):i + 1300])
                last = i + 1300
        return "\n[...]\n".join(out)[:14000]
    return t[:14000] + ("\n[cut, use find to jump to a word]" if len(t) > 14000 else "")


S = {"type": "string"}
TOOLS = {
    "news": (news, "Newest news headlines with dates, sources and links. A second source next to WebSearch.", {"query": S}, ["query"]),
    "odds": (odds, "Live odds for an event on Kalshi, Polymarket and Manifold. Use 2 to 4 plain words.", {"query": S}, ["query"]),
    "prices": (prices, "Recent closes of a stock, index, currency, crypto or future (Yahoo symbol such as NVDA, ^GSPC, CL=F, BTC-USD, ^TNX, VIX) and the range that past moves imply for end_date (YYYY-MM-DD). minus_symbol adds the gap between two returns.",
               {"symbol": S, "end_date": S, "minus_symbol": S}, ["symbol"]),
    "fred": (fred, "Any US economic series from FRED by its id (UNRATE, CPIAUCSL, ICSA, DGS10, MORTGAGE30US): newest values and how much it usually changes over periods_ahead.",
             {"series_id": S, "periods_ahead": {"type": "integer"}}, ["series_id"]),
    "us_weather": (us_weather, "Official US forecast and probability ranges for a weather station (KMSP, KORD, KNYC): highs, lows, rain, snow for about 10 days.", {"station": S}, ["station"]),
    "read_page": (read_page, "Exact text of a web page, not a summary. Use it when an exact number or rule matters. find jumps to a word on a long page.", {"url": S, "find": S}, ["url"]),
}


def call(name, args):
    fn, _, props, need = TOOLS[name]
    args = {k: v for k, v in (args or {}).items() if k in props and v not in (None, "")}
    missing = [k for k in need if k not in args]
    if missing:
        raise ValueError(f"missing {missing}")
    return fn(**args)


def answer(msg):
    """One request -> one reply, or None for notices."""
    if "id" not in msg:
        return None
    m, p, out = msg.get("method"), msg.get("params") or {}, {"jsonrpc": "2.0", "id": msg["id"]}
    if m == "initialize":
        out["result"] = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "data", "version": "1"}}
    elif m == "tools/list":
        out["result"] = {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": pr, "required": need},
                                    "annotations": {"readOnlyHint": True}} for n, (_, d, pr, need) in TOOLS.items()]}
    elif m == "tools/call" and p.get("name") in TOOLS:
        try:
            r, bad = call(p["name"], p.get("arguments")), False
        except Exception as e:
            r, bad = f"Did not work: {type(e).__name__}: {str(e)[:300]}. Use WebSearch or WebFetch instead.", True
        out["result"] = {"content": [{"type": "text", "text": r}], "isError": bad}
    elif m == "ping":
        out["result"] = {}
    else:
        out["error"] = {"code": -32601, "message": "unknown method"}
    return out


def serve():
    import threading
    lock = threading.Lock()

    def work(msg):
        r = answer(msg)
        if r:
            with lock:
                sys.stdout.write(json.dumps(r) + "\n")
                sys.stdout.flush()
    with ThreadPoolExecutor(6) as ex:
        for ln in sys.stdin:
            if ln.strip():
                ex.submit(work, json.loads(ln))


if __name__ == "__main__":
    for s in (sys.stdin, sys.stdout):
        s.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 2:
        names = list(TOOLS[sys.argv[1]][2])
        print(call(sys.argv[1], dict(zip(names, sys.argv[2:]))))
    else:
        serve()
