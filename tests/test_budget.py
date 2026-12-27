import unittest

from _load import load

size = load("trader-budget", "size")
check = load("trader-risk", "check")

PLAN = {"instrument": "OPT", "index": "NIFTY", "expiry": "2026-12-29", "side": "CE", "strike": 26000,
        "trigger": {"spot_above": 26020}, "valid_from": "2026-12-28T09:30:00",
        "valid_until": "2026-12-28T11:00:00", "entry_limit": 100.0, "stop_premium": 70.0,
        "t1_premium": 150.0, "t2_premium": 180.0, "lot_size": 75, "exit_by": "2026-12-28T15:15:00",
        "spot": 26010}


class Budget(unittest.TestCase):
    def test_lots_from_the_rupee_cap(self):
        res = size.size_option(PLAN, {}, "2026-12-28")
        self.assertEqual(res["lots"], 1)          # 2500 / (75 x 30) = 1.11
        self.assertEqual(res["qty"], 75)
        self.assertEqual(res["max_loss"], 2250.0)
        self.assertEqual(res["costs"], 120.0)
        self.assertEqual(res["order"]["exchange"], "NFO")
        res = size.size_option(PLAN, {"max_loss_per_trade_inr": 7000}, "2026-12-28")
        self.assertEqual(res["lots"], 3)

    def test_expiry_day_half_size(self):
        res = size.size_option(PLAN, {"max_loss_per_trade_inr": 7000}, "2026-12-29")
        self.assertEqual(res["lots"], 1)
        with self.assertRaises(size.SizeError):
            size.size_option(PLAN, {}, "2026-12-29")   # 1 lot // 2 = 0: no trade

    def test_zero_lots_and_bad_targets_refuse(self):
        with self.assertRaises(size.SizeError):
            size.size_option(dict(PLAN, entry_limit=200.0, stop_premium=140.0, t1_premium=300.0,
                                  t2_premium=360.0), {}, "2026-12-28")
        with self.assertRaises(size.SizeError):
            size.size_option(dict(PLAN, t1_premium=120.0), {}, "2026-12-28")

    def test_sensex_goes_to_bfo(self):
        res = size.size_option(dict(PLAN, index="SENSEX", lot_size=20), {}, "2026-12-28")
        self.assertEqual(res["order"]["exchange"], "BFO")

    def test_opt_plan_keeps_paper_sim_keys_only(self):
        res = size.size_option(PLAN, {}, "2026-12-28")
        p = size.opt_plan(PLAN, res)
        self.assertEqual(set(p), set(size.OPT_PLAN_KEYS))
        self.assertEqual(p["lots"], 1)

    def test_equity_sizing(self):
        res = size.size_equity({"symbol": "RELIANCE", "entry": 1250.0, "stop": 1240.0, "target": 1270.0},
                               {"capital_inr": 100000, "max_position_pct": 50})
        self.assertEqual(res["bound_by"], "position")   # 50000 / 1250 = 40 < 250 by risk
        self.assertEqual(res["qty"], 40)
        res = size.size_equity({"symbol": "RELIANCE", "entry": 1250.0, "stop": 1240.0}, {}, {"cash": 30000})
        self.assertEqual(res["bound_by"], "cash")
        self.assertEqual(res["qty"], 24)
        self.assertEqual(res["order"]["exchange"], "NSE")

    def test_budget_order_is_what_risk_reads(self):
        o = size.size_option(PLAN, {}, "2026-12-28")["order"]
        o["plan"]["quote"] = {"bid": 99.5, "ask": 100.5, "bid_qty": 300, "ask_qty": 300, "live": True, "age_s": 2}
        import datetime
        now = datetime.datetime(2026, 12, 28, 4, 45)  # 10:15 IST
        res = check.check([o], {}, None, None, {"date": "2026-12-28", "status": "OK"}, None, None, now)
        self.assertEqual(res["pass"], 1, res["results"][0]["reasons"])


if __name__ == "__main__":
    unittest.main()
