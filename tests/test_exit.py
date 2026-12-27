import datetime
import unittest

from _load import load

ex = load("trader-exit", "exit")
size = load("trader-budget", "size")

NOW = datetime.datetime(2026, 12, 28, 10, 15)   # IST
SIGNAL = {"symbol": "NIFTY", "direction": "long", "spot": 26012.4, "trigger_level": 26020,
          "setup": "orb", "opening_range": {"high": 26020, "low": 25960, "mid": 25990}}


class Exit(unittest.TestCase):
    def test_levels_on_tick_and_never_under_r(self):
        e, s, t1, t2, r = ex.option_levels(102.47, 30, 1.6, 2.6)
        self.assertEqual((e, s), (102.45, 71.70))
        self.assertEqual(r, 30.75)
        self.assertGreaterEqual((t1 - e) / r, 1.6)
        self.assertGreaterEqual((t2 - e) / r, 2.6)
        for x in (s, t1, t2):
            self.assertAlmostEqual(x * 20, round(x * 20), places=6)

    def test_long_signal_builds_atm_ce_plan(self):
        p = ex.build_option_plan(SIGNAL, 102.5, "2026-12-29", 75, {}, NOW)
        self.assertEqual((p["side"], p["strike"]), ("CE", 26000))
        self.assertEqual(p["trigger"], {"spot_above": 26020})
        self.assertEqual(p["valid_until"], "2026-12-28T11:45:00")
        self.assertEqual(p["exit_by"], "2026-12-28T15:15:00")
        self.assertIn("below 25990", p["invalidation"])
        self.assertEqual(size.size_option(p, {}, "2026-12-28")["lots"], 1)

    def test_short_signal_buys_pe_and_offset_is_otm(self):
        s = dict(SIGNAL, direction="short", trigger_level=25960)
        p = ex.build_option_plan(s, 95, "2026-12-29", 75, {}, NOW, offset=1)
        self.assertEqual((p["side"], p["strike"]), ("PE", 25950))
        self.assertEqual(p["trigger"], {"spot_below": 25960})

    def test_validity_is_cut_at_flat_by(self):
        p = ex.build_option_plan(SIGNAL, 102.5, "2026-12-29", 75, {}, datetime.datetime(2026, 12, 28, 14, 30))
        self.assertEqual(p["valid_until"], "2026-12-28T15:15:00")

    def test_refusals(self):
        with self.assertRaises(ex.ExitError):
            ex.build_option_plan(SIGNAL, 30, "2026-12-29", 75, {}, NOW)          # premium under 40
        with self.assertRaises(ex.ExitError):
            ex.build_option_plan(SIGNAL, 100, "2026-12-29", None, {}, NOW)       # no lot size
        with self.assertRaises(ex.ExitError):
            ex.build_option_plan(dict(SIGNAL, symbol="RELIANCE"), 100, "2026-12-29", 250, {}, NOW)

    def test_stock_plan(self):
        sig = {"symbol": "NSE:RELIANCE", "direction": "long", "price": 1252.3,
               "opening_range": {"high": 1250, "low": 1238}}
        p = ex.build_stock_plan(sig, {}, NOW)
        self.assertEqual(p["stop"], 1244.0)
        self.assertEqual(p["target"], 1268.9)       # 1252.30 + 2 x 8.30
        with self.assertRaises(ex.ExitError):
            ex.build_stock_plan(dict(sig, direction="short"), {}, NOW)


if __name__ == "__main__":
    unittest.main()
