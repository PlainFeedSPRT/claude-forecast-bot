"""python -m unittest discover tests   (no internet, no keys, no Claude needed)"""
import contextlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot
import curve
import data_server
import learn
import market_math

FOLDER = os.environ.get("QUESTION_FOLDER")  # optional: a folder of saved questions, for a bigger run
QS = ([json.loads(p.read_text(encoding="utf-8"))["question"] for p in Path(FOLDER).glob("*.json")] if FOLDER
      else json.loads((Path(__file__).parent / "fixtures" / "questions.json").read_text(encoding="utf-8")))
USE = {"model": "x", "seconds": 1, "lookups": 3, "usd_equiv": 0.5}


def fake(q, rnd, spread=1.0):
    if q["type"] == "binary":
        return rnd.random()
    if q["type"] == "multiple_choice":
        v = [rnd.random() for _ in q["options"]]
        return {o: x / sum(v) for o, x in zip(q["options"], v)}
    if curve.uses_pmf(q):
        ks = [curve.key(v) for v in curve.outcomes(q)]
        v = [rnd.random() ** 6 for _ in ks]
        return {k: x / sum(v) for k, x in zip(ks, v)}
    s = q["scaling"]
    lo, hi = s["range_min"], s["range_max"]
    c, w = lo + (hi - lo) * rnd.uniform(0.05, 0.95), (hi - lo) * rnd.uniform(0.001, 0.3) * spread
    return {str(p): c + w * (p - 50) / 50 for p in curve.PCTS}


def reply(q, est, before="Notes {not json}. "):
    return before + "```json\n" + json.dumps({"report": "because", "estimate": est}) + "\n```"


class Curves(unittest.TestCase):
    def test_every_question_gives_a_valid_answer(self):
        rnd = random.Random(1)
        for q in QS:
            for spread in (1.0, 0.0, 8.0):
                a, b = curve.parse(q, fake(q, rnd, spread)), curve.parse(q, fake(q, rnd, spread))
                m = curve.average(q, [a, b, a])
                if q["type"] == "binary":
                    self.assertTrue(0.02 <= m <= 0.98)
                elif q["type"] == "multiple_choice":
                    self.assertAlmostEqual(sum(m.values()), 1, 6)
                    self.assertGreater(min(m.values()), 0.005)
                else:
                    curve.check(m, q)
                json.dumps(curve.payload(q, m), allow_nan=False)

    def test_middle_stays_where_the_model_put_it(self):
        q = {"type": "numeric", "scaling": {"range_min": 0, "range_max": 100, "zero_point": None, "inbound_outcome_count": 200,
                                            "open_lower_bound": True, "open_upper_bound": True}}
        c = curve.parse(q, {str(p): 40 + (p - 50) / 5 for p in curve.PCTS})
        self.assertAlmostEqual(float(curve.middle(q, c)), 40, delta=0.6)
        self.assertEqual(curve.pretty(8271780.4), "8,271,780")

    def test_wrong_unit_is_refused(self):
        q = {"type": "numeric", "scaling": {"range_min": 100, "range_max": 200, "zero_point": None, "inbound_outcome_count": 200}}
        with self.assertRaises(ValueError):
            curve.parse(q, {str(p): 150_000_000 + p for p in curve.PCTS})

    def test_bad_answers_are_refused(self):
        b = {"type": "binary"}
        for raw in (None, "maybe", float("nan"), 250, -1, True, {}):
            with self.assertRaises(ValueError):
                curve.parse(b, raw)
        self.assertEqual(curve.parse(b, "70%"), 0.7)
        self.assertEqual(curve.parse(b, 0), 0.02)


class Forecasts(unittest.TestCase):
    def setUp(self):
        web = mock.patch.object(market_math, "fetch", side_effect=OSError("no internet in tests"))
        web.start()
        self.addCleanup(web.stop)
        self.err = io.StringIO()
        p = contextlib.redirect_stderr(self.err)
        p.__enter__()
        self.addCleanup(p.__exit__, None, None, None)

    def test_all_types_end_to_end(self):
        rnd = random.Random(2)
        for q in QS:
            ans, text, uses = bot.forecast(q, "main", lambda *a: (reply(q, fake(q, rnd)), dict(USE)), left=170)
            self.assertEqual(len(uses), 6)
            self.assertLess(len(text), 10_000)
            self.assertIn("Final forecast", text)
            kept = json.loads(text.split("\nruns: ")[1])
            self.assertEqual([r["start"] for r in kept], ["source", "history", "news", "markets", "skeptic", "lead"])
            for r in kept:
                curve.parse(q, r["estimate"])  # can be scored later

    def test_failed_members_still_leave_an_answer(self):
        q = next(q for q in QS if q["type"] == "binary")

        def asker(prompt, model, web, seconds):
            if any(bot.START[s] in prompt for s in ("history", "markets", "skeptic")):
                raise RuntimeError("down")
            return reply(q, 0.3), dict(USE)
        ans, _, uses = bot.forecast(q, "main", asker, left=170)
        self.assertAlmostEqual(ans, 0.3)
        self.assertEqual(len(uses), 3)  # two members and the lead

    def test_malformed_answer_is_fixed_once(self):
        q, n = next(q for q in QS if q["type"] == "binary"), []

        def asker(prompt, model, web, seconds):
            n.append(web)
            return ("I think 40 percent" if len(n) == 1 else reply(q, 0.4)), dict(USE)
        _, _, ans, use = bot.one_run(q, "x", "opus", 60, asker)
        self.assertEqual((round(ans, 3), n), (0.4, [True, False]))
        self.assertEqual(use["usd_equiv"], 1.0)

    def test_limit_stops_without_an_answer(self):
        q = QS[0]

        def asker(*a):
            raise bot.LimitReached("full")
        with self.assertRaises(bot.LimitReached):
            bot.forecast(q, "main", asker, left=170)

    def test_lead_sees_the_team_and_counts_half(self):
        q, seen = next(q for q in QS if q["type"] == "binary"), []

        def asker(prompt, model, web, seconds):
            lead = "You lead a forecasting team" in prompt
            seen.append(prompt if lead else None)
            return reply(q, 0.8 if lead else 0.2), dict(USE)
        ans, _, _ = bot.forecast(q, "main", asker, left=170)
        self.assertAlmostEqual(ans, 0.5)
        lead = [p for p in seen if p]
        self.assertEqual((len(lead), lead[0].count("<member_")), (1, 5))

    def test_smaller_team_when_the_plan_is_running_low(self):
        q = next(q for q in QS if q["type"] == "binary")
        with mock.patch.object(bot.LOGINS, "used", 0.7):
            _, _, uses = bot.forecast(q, "main", lambda *a: (reply(q, 0.5), dict(USE)), left=170)
        self.assertEqual(len(uses), 3)

    def test_little_time_left_means_one_quick_run(self):
        q = next(q for q in QS if q["type"] == "binary")
        _, _, uses = bot.forecast(q, "main", lambda *a: (reply(q, 0.5), dict(USE)), left=10)
        self.assertEqual(len(uses), 1)

    def test_logs_never_show_a_forecast(self):
        q = dict(next(q for q in QS if q["type"] == "binary"), status="open", my_forecasts=None,
                 scheduled_close_time=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat())
        sent = []

        def api(method, path, body=None, **k):
            sent.append((path, body))
            return {"id": 5, "question": q}
        with mock.patch.object(bot, "api", api), mock.patch.object(bot, "ask_any", None), \
                mock.patch.object(bot.forecast, "__defaults__", (lambda *a: (reply(q, 0.3719), dict(USE)), None)):
            bot.handle(5, "main")
        self.assertEqual([p for p, _ in sent], ["posts/5/", "questions/forecast/", "comments/create/"])
        self.assertEqual(sent[1][1][0]["probability_yes"], 0.3719)
        self.assertTrue(sent[2][1]["is_private"])
        self.assertNotIn("37", self.err.getvalue().replace(datetime.now(timezone.utc).strftime("%H:%M"), "").split("answered")[1])


class Prices(unittest.TestCase):
    def test_finds_the_right_assets(self):
        f = lambda t: market_math.assets({"title": t})
        self.assertEqual(f("How much will Nvidia's stock price returns exceed Apple's?"), ["NVDA", "AAPL"])
        self.assertEqual(f("How much will Crude Oil Futures total price returns exceed S&P 500 Futures?"), ["CL=F", "ES=F"])
        self.assertEqual(f("What will CoreWeave (NASDAQ: CRWV) close at?"), ["CRWV"])
        self.assertEqual(f("How many gold medals will Australia win?"), [])

    def test_ranges_from_made_up_history(self):
        rnd, day, c, hist = random.Random(1), datetime(2026, 1, 1).date(), 100.0, {}
        for i in range(900):
            c *= 1 + rnd.gauss(0, 0.01)
            hist[day - timedelta(899 - i)] = c
        q = {"title": "What will Nvidia's closing price be?", "scheduled_resolve_time": "2026-01-15T00:00:00Z"}
        with mock.patch.object(market_math, "yahoo", lambda s: hist):
            t = market_math.hint(q, day)
        v = [float(x.split(": ")[1]) for x in t.split("last ")[1].split(": ", 1)[1].split("\n")[0].split(", ")]
        self.assertEqual(v, sorted(v))
        self.assertTrue(1.5 < 100 * (v[5] - v[1]) / c / 2.56 < 5)  # 10 days at 1% a day is about 3%

    def test_other_questions_get_no_hint(self):
        self.assertEqual(market_math.hint({"title": "Will it snow in Minneapolis?"}), "")


FAKE = """import json, sys, time
text = sys.stdin.read()
say = lambda d: print(json.dumps(d), flush=True)
say({"type": "system"})
print("not json", flush=True)
if "HANG" in text: time.sleep(60)
over = "EXTRA" in text
say({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "isUsingOverage": over, "unifiedWindows": {"five_hour": {"utilization": 0.1}}}})
if over: time.sleep(60)
say({"type": "assistant", "message": {"content": [{"type": "text", "text": "hm"}, {"type": "tool_use", "name": "WebSearch"}]}})
bad = "BROKE" in text
import os
if "PICKY" in text and os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
    say({"type": "result", "is_error": True, "result": "Failed to authenticate. API Error: 401 Invalid bearer token"}); sys.exit()
say({"type": "result", "is_error": bad, "result": "Credit balance is too low" if bad else "got %d \u00e9 %s" % (len(text), "--tools" in sys.argv), "total_cost_usd": 0.25, "num_turns": 2})
"""


class FakeClaude(unittest.TestCase):
    """Runs a stand-in program, so starting, reading, timing out and stopping are really tested."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        py = Path(d.name) / "fake.py"
        py.write_text(FAKE, encoding="utf-8")
        exe = Path(d.name) / ("claude.cmd" if os.name == "nt" else "claude")
        exe.write_text(f'@"{sys.executable}" "{py}" %*\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n')
        exe.chmod(0o755)
        p = mock.patch.dict(os.environ, {"CLAUDE_EXE": str(exe), "ANTHROPIC_API_KEY": "", "CLAUDE_CODE_OAUTH_TOKEN": "tok-plan-123"})
        p.start()
        self.addCleanup(p.stop)
        bot.LOGINS.dead.clear()
        self.addCleanup(bot.LOGINS.dead.clear)

    def test_normal_answer_with_a_long_prompt(self):
        text, use = bot.ask("x" * 200_000, "opus", True, 30, "CLAUDE_CODE_OAUTH_TOKEN")
        self.assertEqual(text, "got 200000 \u00e9 True")
        self.assertEqual((use["usd_equiv"], use["lookups"]), (0.25, 1))

    def test_hanging_claude_is_stopped(self):
        t = time.time()
        with self.assertRaises(RuntimeError):
            bot.ask("HANG", "opus", True, 2, "CLAUDE_CODE_OAUTH_TOKEN")
        self.assertLess(time.time() - t, 12)

    def test_extra_usage_stops_it_at_once(self):
        t = time.time()
        with self.assertRaises(bot.LimitReached):
            bot.ask("EXTRA", "opus", True, 50, "CLAUDE_CODE_OAUTH_TOKEN")
        self.assertLess(time.time() - t, 12)

    def test_wrong_key_falls_back_to_the_normal_sign_in(self):
        with contextlib.redirect_stderr(io.StringIO()) as e, mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            text, _ = bot.ask_any("PICKY", "opus", False, 30)
        self.assertTrue(text.startswith("got 5"))
        self.assertIn("login refused", e.getvalue())

    def test_empty_credits_fall_back_to_the_plan(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "key-credits-1", "GITHUB_ACTIONS": "true"}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(bot.LOGINS.order(), ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"])
            with self.assertRaises(bot.LimitReached):
                bot.ask_any("BROKE", "opus", False, 30)
            self.assertEqual(bot.LOGINS.order(), [])


class Learning(unittest.TestCase):
    def test_scores_the_saved_runs_of_every_type(self):
        rnd = random.Random(4)
        for q in QS:
            _, text, _ = bot.forecast(q, "main", lambda *a: (reply(q, fake(q, rnd)), dict(USE)), left=170)
            runs = learn.saved_runs([{"text": "older"}, {"text": text}])
            res = {"binary": "yes", "multiple_choice": (q.get("options") or [""])[0]}.get(q["type"]) or str((q["scaling"]["range_min"] + q["scaling"]["range_max"]) / 2)
            who, mix = learn.compare([(dict(q, resolution=res), runs)])
            self.assertEqual(len(who), 6)
            self.assertAlmostEqual(mix[0.0][0], 0, 3)
            self.assertIn("lead", learn.table(who, mix))

    def test_the_better_member_ranks_higher(self):
        q = {"type": "binary", "resolution": "yes"}
        who, _ = learn.compare([(q, [{"start": "news", "model": "a", "estimate": 0.9}, {"start": "history", "model": "b", "estimate": 0.3}])])
        self.assertGreater(who["news (a)"][0], 0)
        self.assertLess(who["history (b)"][0], 0)

    def test_cancelled_questions_are_ignored(self):
        self.assertEqual(learn.compare([({"type": "binary", "resolution": "annulled"}, [{"start": "news", "model": "a", "estimate": 0.9}])])[0], {})


class DataTools(unittest.TestCase):
    def test_speaks_the_tool_language(self):
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read_page", "arguments": {"url": "http://127.0.0.1/"}}}]
        r = subprocess.run([sys.executable, str(bot.HERE / "data_server.py")], input="\n".join(map(json.dumps, msgs)) + "\n",
                           capture_output=True, text=True, encoding="utf-8", timeout=30)
        got = {d["id"]: d["result"] for d in map(json.loads, r.stdout.splitlines())}
        self.assertEqual(sorted(got), [1, 2, 3])
        self.assertEqual(len(got[2]["tools"]), 6)
        self.assertTrue(got[3]["isError"])

    def test_private_and_blocked_addresses_are_refused(self):
        for u in ("file:///etc/passwd", "http://127.0.0.1/", "http://10.0.0.5/", "http://[::1]/", "http://169.254.169.254/x",
                  "https://www.metaculus.com/questions/1", "https://user:pw@example.com/", "ftp://example.com"):
            with self.assertRaises(ValueError, msg=u):
                data_server.public(u)

    def test_broken_feed_does_not_crash_it(self):
        with mock.patch.object(data_server, "get", side_effect=OSError("down")):
            for name, args in (("fred", {"series_id": "X"}), ("us_weather", {"station": "KMSP"}), ("odds", {"query": "x"}), ("news", {"query": "x"})):
                r = data_server.answer({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
                self.assertTrue(r["result"]["content"][0]["text"])


class Safety(unittest.TestCase):
    def test_answered_questions_are_skipped(self):
        base = {"status": "open", "type": "binary"}
        ps = [{"id": 1, "question": dict(base)}, {"id": 2, "question": dict(base, my_forecasts={"latest": {"forecast_values": [.5, .5]}})},
              {"id": 3, "question": dict(base, status="closed")}, {"id": 4, "question": dict(base, type="date")}, {"id": 5}]
        self.assertEqual([i for i, _ in bot.todo(ps)], [1])

    def test_claude_never_sees_the_metaculus_key(self):
        with mock.patch.dict(os.environ, {"METACULUS_TOKEN": "mmmmmmmmmm", "CLAUDE_CODE_OAUTH_TOKEN": "cccccccccc", "OTHER_SECRET": "zz"}):
            env = bot.child_env("CLAUDE_CODE_OAUTH_TOKEN")
        self.assertNotIn("mmmmmmmmmm", env.values())
        self.assertNotIn("OTHER_SECRET", env)
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "cccccccccc")

    def test_keys_are_hidden_in_logs(self):
        with mock.patch.dict(os.environ, {"METACULUS_TOKEN": "supersecret123"}), contextlib.redirect_stderr(io.StringIO()) as e:
            bot.log("bad token supersecret123")
        self.assertNotIn("supersecret123", e.getvalue())

    def test_extra_usage_stops_the_bot(self):
        f = bot.over_limit
        self.assertIsNone(f({"rate_limit_info": {"status": "allowed", "isUsingOverage": False, "unifiedWindows": {"five_hour": {"utilization": .5}}}}))
        self.assertTrue(f({"rate_limit_info": {"status": "allowed", "isUsingOverage": True}}))
        self.assertTrue(f({"rate_limit_info": {"status": "rejected"}}))
        self.assertTrue(f({"rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": .95}}}}))

    def test_nothing_is_sent_unless_live(self):
        with mock.patch.dict(os.environ, {"LIVE": ""}), mock.patch.object(bot, "api", side_effect=AssertionError):
            with self.assertRaises(SystemExit):
                bot.run()

    def test_contest_setting(self):
        with mock.patch.dict(os.environ, {"CONTESTS": "33121:main, minibench:mini"}):
            self.assertEqual(bot.contests(), [("33121", "main"), ("minibench", "mini")])


if __name__ == "__main__":
    unittest.main()
