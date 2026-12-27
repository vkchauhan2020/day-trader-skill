import datetime
import random
import unittest

from _load import load

tm = load("trader-timemachine", "timemachine")


def fake_sessions(n=25, drift=0.0, seed=3):
    rng = random.Random(seed)
    out = {}
    d = datetime.date(2026, 10, 1)
    while len(out) < n:
        if d.weekday() < 5:
            t = datetime.datetime.combine(d, datetime.time(9, 15))
            p, bars = 25000.0, []
            for i in range(tm.SESSION_BARS):
                c = p * (1 + drift + rng.uniform(-0.001, 0.001))
                bars.append({"t": t + datetime.timedelta(minutes=5 * i), "o": p, "h": max(p, c) * 1.0005,
                             "l": min(p, c) * 0.9995, "c": c, "v": 0})
                p = c
            out[d] = bars
        d += datetime.timedelta(days=1)
    return out


class TimeMachine(unittest.TestCase):
    def test_full_sessions_need_75_bars(self):
        s = fake_sessions(3)
        bars = [b for v in s.values() for b in v][:-1]       # last session one bar short
        self.assertEqual(len(tm.full_sessions(bars, datetime.date(2027, 1, 1))), 2)

    def test_slot(self):
        self.assertEqual(tm.slot_of(datetime.time(9, 15)), 0)
        self.assertEqual(tm.slot_of(datetime.time(15, 25)), 74)

    def test_same_seed_same_numbers_and_drift_matters(self):
        s = fake_sessions(25, drift=0.0004)
        pool = tm.build_pool(s)
        a = tm.simulate(pool, 6, 71, 25000, 24950, 25100, 2000, 19)
        b = tm.simulate(pool, 6, 71, 25000, 24950, 25100, 2000, 19)
        self.assertEqual(a, b)
        self.assertGreater(a["target"], a["stop"])
        short = tm.simulate(pool, 6, 71, 25000, 25050, 24900, 2000, 19)
        self.assertGreater(short["stop"], short["target"])

    def test_exit_price_is_the_level_hit(self):
        pool = tm.build_pool(fake_sessions(25, drift=0.002))
        r = tm.simulate(pool, 6, 71, 25000, 24000, 25010, 200, 1)
        self.assertEqual(r["target"], 200)
        self.assertEqual(r["final_median"], 25010)

    def test_verdict(self):
        self.assertTrue(tm.verdict({"target": 50, "stop": 50, "neither": 0}, 1.0).startswith("Close to break-even"))
        self.assertTrue(tm.verdict({"target": 80, "stop": 20, "neither": 0}, 1.0).startswith("Strongly toward the target"))

    def test_option_plan_uses_spot_levels(self):
        plan = {"index": "NIFTY", "trigger": {"spot_below": 25418.4}, "date": "2026-12-24"}
        sym, e, s, t = tm.levels_from_plan(plan, {"opening_range": {"mid": 25457.25}}, 2.0)
        self.assertEqual((sym, e, s), ("NIFTY", 25418.4, 25457.25))
        self.assertAlmostEqual(t, 25340.7, places=2)


if __name__ == "__main__":
    unittest.main()
