"""Turns model estimates into the exact shapes Metaculus accepts. Standard library only.

Number rules follow the documented Metaculus limits. The smooth curve + 5% floor idea comes from
the MIT-licensed m-ad/claude_forecasting_auto post-mortem; this is a separate implementation.
"""
import math
from bisect import bisect_right
from datetime import datetime, timezone

PCTS = (1, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 99)
FLOOR = 0.05          # share of the in-range mass spread evenly over the question's range
P_LO, P_HI = 0.02, 0.98
OPEN = 0.0012         # mass kept outside an open bound (site minimum 0.001)
MIN_TOTAL = 0.0115    # site needs 0.01 of total rise spread over the grid
PMF_MAX = 40          # discrete questions up to this many outcomes are asked outcome by outcome


def num(x):
    if isinstance(x, str):
        s = x.strip().replace(",", "").replace("$", "")
        x = float(s[:-1]) / 100 if s.endswith("%") else float(s)
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError(f"not a number: {x!r}")
    return float(x)


def value(q, x):
    """A number, or for date questions a date like 2027-03-01 turned into the site's time number."""
    if q["type"] == "date" and isinstance(x, str) and "-" in x.strip()[1:]:
        d = datetime.fromisoformat(x.strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    return num(x)


def day(v):
    return datetime.fromtimestamp(v, timezone.utc).strftime("%Y-%m-%d")


def size(q):
    return int(q["scaling"].get("inbound_outcome_count") or 200)


def loc(s, v):
    """Where v sits on the question's 0..1 axis (log axis when zero_point is set)."""
    lo, hi, zp = float(s["range_min"]), float(s["range_max"]), s.get("zero_point")
    if zp is None:
        return (v - lo) / (hi - lo)
    r = (hi - zp) / (lo - zp)
    a = (v - lo) * (r - 1) / (hi - lo) + 1
    return math.log(a) / math.log(r) if a > 0 else -1.0


def outcomes(q):
    """The values a discrete question can take, as numbers."""
    s, n = q["scaling"], size(q)
    lo, hi = float(s["range_min"]), float(s["range_max"])
    return [round(lo + (hi - lo) * (i + 0.5) / n, 6) for i in range(n)]


def uses_pmf(q):
    return q["type"] == "discrete" and size(q) <= PMF_MAX and q["scaling"].get("zero_point") is None


def key(v):
    return f"{v:g}"


# ---------------------------------------------------------------- curves
def pchip(xs, ys):
    """Monotone cubic through the points, with exponential tails outside them."""
    h = [b - a for a, b in zip(xs, xs[1:])]
    d = [(b - a) / w for a, b, w in zip(ys, ys[1:], h)]
    m = [d[0]]
    for i in range(1, len(xs) - 1):
        a, b = d[i - 1], d[i]
        w0, w1 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
        m.append((w0 + w1) / (w0 / a + w1 / b) if a > 0 and b > 0 else 0.0)
    m.append(d[-1])

    def f(x):
        if x <= xs[0]:
            return ys[0] * math.exp((x - xs[0]) * m[0] / ys[0]) if ys[0] > 0 else 0.0
        if x >= xs[-1]:
            up = 1 - ys[-1]
            return 1 - up * math.exp(-(x - xs[-1]) * m[-1] / up) if up > 0 else 1.0
        i = bisect_right(xs, x) - 1
        t = (x - xs[i]) / h[i]
        return ((2*t**3 - 3*t**2 + 1) * ys[i] + (t**3 - 2*t**2 + t) * h[i] * m[i]
                + (-2*t**3 + 3*t**2) * ys[i+1] + (t**3 - t**2) * h[i] * m[i+1])
    return f


def finish(raw, q, floor=FLOOR):
    """Pin the ends, add the floor, cap the steps, so the site accepts the curve."""
    s, n = q["scaling"], len(raw) - 1
    raw = [min(max(v, 0.0), 1.0) for v in raw]
    lo_open = bool(s.get("open_lower_bound", q.get("open_lower_bound")))
    hi_open = bool(s.get("open_upper_bound", q.get("open_upper_bound")))
    lo = max(raw[0], OPEN) if lo_open else 0.0
    hi = min(raw[-1], 1 - OPEN) if hi_open else 1.0
    if hi - lo < MIN_TOTAL:                       # nearly everything sits outside the range
        if hi_open and (not lo_open or lo > 0.5):
            lo = hi - MIN_TOTAL if lo_open else lo
        hi = max(hi, lo + MIN_TOTAL)
        if hi_open and hi > 1 - OPEN:
            hi, lo = 1 - OPEN, 1 - OPEN - MIN_TOTAL
    span = raw[-1] - raw[0]
    shape = [(v - raw[0]) / span if span > 1e-12 else i / n for i, v in enumerate(raw)]
    w = max(floor, 1.05 * 0.01 / (hi - lo))
    w = min(w, 1.0)
    out = [lo + (hi - lo) * ((1 - w) * v + w * i / n) for i, v in enumerate(shape)]
    cap = 0.2 * 200 / n * 0.98
    st = [b - a for a, b in zip(out, out[1:])]
    for _ in range(200):
        over = sum(x - cap for x in st if x > cap)
        if over < 1e-13:
            break
        room = [i for i, x in enumerate(st) if x < cap]
        tot = sum(st[i] for i in room)
        st = [min(x, cap) for x in st]
        for i in room:
            st[i] += over * st[i] / tot
    res = [out[0]]
    for x in st:
        res.append(res[-1] + x)
    res[-1] = out[-1]
    return [round(v, 10) for v in res]


def from_percentiles(q, est, floor=FLOOR):
    n = size(q)
    pts = sorted((float(p) / 100, loc(q["scaling"], v)) for p, v in est.items())
    xs, ys, gap = [], [], 1 / (n * 40)
    for p, u in pts:
        u = min(max(u, -3.0), 4.0)
        if xs and u < xs[-1] + gap:
            u = xs[-1] + gap
        xs.append(u)
        ys.append(p)
    f = pchip(xs, ys)
    return finish([f(i / n) for i in range(n + 1)], q, floor)


def from_pmf(q, est, floor=FLOOR):
    vals = outcomes(q)
    below, above = est.get("below", 0.0), est.get("above", 0.0)
    probs = [est.get(key(v), 0.0) for v in vals]
    tot = below + above + sum(probs)
    if not 0.9 < tot < 1.1:
        raise ValueError(f"outcome probabilities sum to {tot:.3f}")
    run = [below / tot]
    for p in probs:
        run.append(run[-1] + p / tot)
    return finish(run, q, floor)


def check(cdf, q):
    """The site's own rules, checked before sending."""
    s, n = q["scaling"], size(q)
    st = [b - a for a, b in zip(cdf, cdf[1:])]
    lo_open = bool(s.get("open_lower_bound", q.get("open_lower_bound")))
    hi_open = bool(s.get("open_upper_bound", q.get("open_upper_bound")))
    bad = []
    if len(cdf) != n + 1:
        bad.append("length")
    if min(st) < 0.01 / n - 1e-9:
        bad.append("step too small")
    if max(st) > 0.2 * 200 / n + 1e-9:
        bad.append("step too big")
    if (cdf[0] < 0.001) if lo_open else cdf[0] != 0:
        bad.append("lower end")
    if (cdf[-1] > 0.999) if hi_open else cdf[-1] != 1:
        bad.append("upper end")
    if bad:
        raise ValueError("curve breaks site rules: " + ", ".join(bad))
    return cdf


# ---------------------------------------------------------------- estimates
def parse(q, raw):
    """One model's raw answer -> clean estimate (probability, dict, or finished curve)."""
    try:
        t = q["type"]
        if t == "binary":
            p = num(raw)
            p = p / 100 if p > 1 else p
            if not 0 <= p <= 1:
                raise ValueError("probability out of range")
            return min(max(p, P_LO), P_HI)
        if t == "multiple_choice":
            v = [max(num(raw[o]), 0.0) for o in q["options"]]
            if sum(v) <= 0:
                raise ValueError("all options zero")
            return normal([x / sum(v) for x in v], q["options"])
        if uses_pmf(q):
            est = {(k if k in ("below", "above") else key(num(k))): num(v) for k, v in raw.items()}
            known = {key(v) for v in outcomes(q)} | {"below", "above"}
            if set(est) - known:
                raise ValueError(f"unknown outcomes {sorted(set(est) - known)[:4]}")
            return check(from_pmf(q, est), q)
        est = {p: value(q, raw[str(p)]) for p in PCTS}
        vals = [est[p] for p in PCTS]
        if any(b < a for a, b in zip(vals, vals[1:])):
            raise ValueError("percentiles go down")
        if not -1.0 <= loc(q["scaling"], est[50]) <= 2.0:
            raise ValueError("middle value is far outside the question's range, check the unit")
        return check(from_percentiles(q, est), q)
    except (KeyError, TypeError, AttributeError, ZeroDivisionError, OverflowError) as e:
        raise ValueError(f"malformed estimate: {e!r}") from e


def normal(v, options, floor=0.01):
    v = [max(x, floor) for x in v]
    return {o: x / sum(v) for o, x in zip(options, v)}


def average(q, ests, weights=None):
    """Weighted average of the runs. Odds are averaged for yes/no and choices, finished curves for numbers."""
    w = weights or [1.0] * len(ests)
    w = [x / sum(w) for x in w]
    if q["type"] == "binary":
        z = sum(x * math.log(p / (1 - p)) for x, p in zip(w, ests))
        return min(max(1 / (1 + math.exp(-z)), P_LO), P_HI)
    if q["type"] == "multiple_choice":
        v = [math.exp(sum(x * math.log(e[o]) for x, e in zip(w, ests))) for o in q["options"]]
        return normal([x / sum(v) for x in v], q["options"])
    return check([round(sum(x * p for x, p in zip(w, col)), 10) for col in zip(*ests)], q)


def payload(q, ans):
    t = q["type"]
    return {"probability_yes": round(ans, 4) if t == "binary" else None,
            "probability_yes_per_category": ans if t == "multiple_choice" else None,
            "continuous_cdf": ans if t in ("numeric", "discrete", "date") else None}


def pretty(v):
    """8,271,780 or 4.12, never 8.27e+06."""
    return f"{v:,.0f}" if abs(v) >= 10000 else f"{v:.5g}"


def middle(q, cdf, p=0.5):
    """Value at probability p, for the written comment."""
    s, n = q["scaling"], len(cdf) - 1
    lo, hi, zp = float(s["range_min"]), float(s["range_max"]), s.get("zero_point")
    say, less, more = (day, "before", "after") if q["type"] == "date" else (pretty, "below", "above")
    if p <= cdf[0]:
        return f"{less} {say(lo)}"
    if p >= cdf[-1]:
        return f"{more} {say(hi)}"
    i = max(bisect_right(cdf, p) - 1, 0)
    u = (i + (p - cdf[i]) / (cdf[i + 1] - cdf[i])) / n
    if zp is None:
        return say(lo + (hi - lo) * u)
    r = (hi - zp) / (lo - zp)
    return say(lo + (hi - lo) * (r ** u - 1) / (r - 1))
