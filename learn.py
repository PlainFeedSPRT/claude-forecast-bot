"""Scores every team member on finished questions, so weights can come from results instead of opinion.

  python bot.py learn

Only finished questions are used. It reads the numbers each run left in the bot's own private comments.
"""
import json
import math

import curve


def bucket(q, res):
    """Which step of the curve the result fell in: -1 below, n above."""
    n, s = curve.size(q), q["scaling"]
    if res == "below_lower_bound":
        return -1
    if res == "above_upper_bound":
        return n
    u = curve.loc(s, float(res))
    return -1 if u < 0 else n if u > 1 else min(int(u * n + 1e-9), n - 1)


def chance(q, est, res):
    """Probability an estimate gave to what happened. None when the question has no usable result."""
    if res in (None, "", "ambiguous", "annulled"):
        return None
    if q["type"] == "binary":
        return est if res == "yes" else 1 - est
    if q["type"] == "multiple_choice":
        return est.get(res)
    i, n = bucket(q, res), curve.size(q)
    return max(est[0] if i == -1 else 1 - est[-1] if i == n else est[i + 1] - est[i], 1e-6)


def saved_runs(comments):
    for c in comments:
        head, mark, tail = (c.get("text") or "").rpartition("\nruns: ")
        if mark:
            try:
                return json.loads(tail.strip().splitlines()[0])
            except ValueError:
                continue
    return None


def compare(items, lead_weights=(0.0, 0.25, 0.5, 0.75, 1.0)):
    """items: [(question, runs)]. -> ({member: [points vs the team average]}, {lead weight: [points vs the team average]})"""
    who, mix = {}, {w: [] for w in lead_weights}
    for q, runs in items:
        ests = [(r, curve.parse(q, r["estimate"])) for r in runs]
        team = [e for r, e in ests if r["start"] != "lead"]
        lead = [e for r, e in ests if r["start"] == "lead"]
        if not team:
            continue
        base = chance(q, curve.average(q, team), q.get("resolution"))
        if not base:
            continue
        for r, e in ests:
            who.setdefault(f"{r['start']} ({r['model']})", []).append(100 * math.log(chance(q, e, q["resolution"]) / base))
        if lead:
            for w in lead_weights:
                p = curve.average(q, team + lead, [max((1 - w) / len(team), 1e-9)] * len(team) + [max(w, 1e-9)])
                mix[w].append(100 * math.log(chance(q, p, q["resolution"]) / base))
    return who, mix


def table(who, mix):
    def row(name, v):
        m = sum(v) / len(v)
        se = (sum((x - m) ** 2 for x in v) / max(len(v) - 1, 1) / len(v)) ** 0.5
        return f"  {name:28s} {m:+6.1f} points a question, give or take {2 * se:.1f} ({len(v)} questions)"
    out = ["Each member against the plain team average:"] + [row(k, v) for k, v in sorted(who.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))]
    out += ["Weight on the lead:"] + [row(f"{w:.0%}", v) for w, v in mix.items() if v]
    return "\n".join(out + ["Do not change anything on fewer than about 60 questions, or when the give-or-take is bigger than the gain."])
