import datetime
import unittest

from _load import load

check = load("trader-risk", "check")
india = load("common", "india")

TODAY = "2026-12-28"          # Monday, a trading day
EXPIRY = "2026-12-29"
DAY_OK = {"date": TODAY, "status": "OK"}


def at(hhmm, day=TODAY):
    return india.ist_to_utc(datetime.datetime.fromisoformat("%s %s" % (day, hhmm)))


def order(**kw):
    o = {"exchange": "NFO", "instrument": "OPT", "underlying": "NIFTY", "expiry": EXPIRY,
         "strike": 26000, "option_type": "CE", "side": "BUY", "product": "MIS", "order_type": "LIMIT",
         "lot_size": 75, "qty": 75, "price": 140.0, "stop": 100.0, "target": 200.0, "t2": 240.0,
         "plan": {"spot": 26010, "quote": {"bid": 139.5, "ask": 140.5, "bid_qty": 300, "ask_qty": 300,
                                           "live": True, "age_s": 3}}}
    o.update(kw)
    return o


def run(orders, now="10:15", day=DAY_OK, **kw):
    return check.check(orders, kw.pop("cfg", {}), kw.pop("portfolio", None), kw.pop("state", None), day,
                       kw.pop("ban", None), None, at(now))


def reasons(res, i=0):
    return " | ".join(res["results"][i]["reasons"])


class Risk(unittest.TestCase):
    def test_loss_cap_blocks(self):
        res = run([order()])
        # one lot: 75 x (140 - 100) = 3000, over the 2500 cap
        self.assertEqual(res["results"][0]["max_loss"], 3000.0)
        self.assertEqual(res["block"], 1)
        self.assertIn("loss:", reasons(res))

    def test_tight_stop_passes(self):
        res = run([order(price=100.0, stop=70.0, target=150.0, t2=180.0)])
        self.assertEqual(res["pass"], 1, reasons(res))
        self.assertEqual(res["results"][0]["max_loss"], 2250.0)

    def test_stop_band(self):
        res = run([order(price=100.0, stop=90.0, target=120.0, t2=130.0)])
        self.assertIn("stop:", reasons(res))

    def test_targets_in_r(self):
        res = run([order(price=100.0, stop=70.0, target=130.0, t2=150.0)])
        self.assertIn("T1", reasons(res))
        self.assertIn("T2", reasons(res))

    def test_window_and_closed_market(self):
        good = dict(price=100.0, stop=70.0, target=150.0, t2=180.0)
        self.assertIn("before 09:30", reasons(run([order(**good)], now="09:20")))
        self.assertIn("after 14:45", reasons(run([order(**good)], now="14:50")))
        res = check.check([order(**good)], {}, None, None, {"date": "2026-12-25", "status": "OK"}, None, None,
                          at("10:15", "2026-12-25"))
        self.assertIn("Christmas", reasons(res))

    def test_expiry_day_half_size_and_cutoff(self):
        good = dict(expiry=TODAY, price=100.0, stop=70.0, target=150.0, t2=180.0)
        res = run([order(**good)])          # 1 lot, full size 1 -> half 0
        self.assertIn("expiry:", reasons(res))
        res = run([order(**dict(good, price=50.0, stop=35.0, target=75.0, t2=90.0))], now="14:10")
        self.assertIn("after 14:00 IST on expiry day", reasons(res))

    def test_day_status(self):
        good = dict(price=100.0, stop=70.0, target=150.0, t2=180.0)
        self.assertIn("BLOCKED", reasons(run([order(**good)], day={"date": TODAY, "status": "BLOCKED"})))
        self.assertIn("no brief", reasons(run([order(**good)], day=None)))
        gap = {"date": TODAY, "status": "GAP RULE (open check pending)"}
        self.assertIn("not confirmed", reasons(run([order(**good)], day=gap)))
        gap["gap_checked"] = {"NIFTY": {"ok": True, "open": 26050, "prev_close": 26000}}
        self.assertEqual(run([order(**good)], day=gap)["pass"], 1)

    def test_long_options_only_and_lot_multiple(self):
        res = run([order(side="SELL", price=100.0, stop=None)])
        self.assertIn("long options only", reasons(res))
        res = run([order(qty=80, price=100.0, stop=70.0, target=150.0, t2=180.0)])
        self.assertIn("whole number of lots", reasons(res))

    def test_liquidity_and_freshness(self):
        good = dict(price=100.0, stop=70.0, target=150.0, t2=180.0)
        wide = order(**good)
        wide["plan"]["quote"].update(bid=95.0, ask=105.0)
        self.assertIn("spread", reasons(run([wide])))
        stale = order(**good)
        stale["plan"]["quote"]["age_s"] = 40
        self.assertIn("no live data", reasons(run([stale], cfg={"require_live_quote": True})))
        self.assertIn("premium", reasons(run([order(price=30.0, stop=21.0, target=45.0, t2=55.0)])))

    def test_strike_band(self):
        res = run([order(strike=26200, price=100.0, stop=70.0, target=150.0, t2=180.0)])
        self.assertIn("strike:", reasons(res))

    def test_day_limits(self):
        good = dict(price=100.0, stop=70.0, target=150.0, t2=180.0)
        state = {"orders": [{"date": TODAY, "status": "filled", "kind": "entry", "contract": "X",
                             "side": "BUY", "realised_pnl": -5000, "closed": True}]}
        self.assertIn("day stop", reasons(run([order(**good)], state=state)))
        state["orders"][0]["realised_pnl"] = 9600
        self.assertIn("profit lock", reasons(run([order(**good)], state=state)))
        port = {"positions": [{"contract": "NIFTY 2026-12-29 25900 CE", "qty": 75}]}
        self.assertIn("positions:", reasons(run([order(**good)], portfolio=port)))

    def test_exit_is_never_blocked_by_day_limits(self):
        port = {"positions": [{"contract": "NIFTY 2026-12-29 26000 CE", "qty": 75}]}
        res = run([order(side="SELL", price=90.0, stop=None)], now="15:10", portfolio=port)
        self.assertEqual(res["pass"], 1, reasons(res))
        self.assertEqual(res["results"][0]["kind"], "exit")

    def test_ban_list_for_stock_options(self):
        o = order(underlying="IDEA", strike=10, price=100.0, stop=70.0, target=150.0, t2=180.0,
                  plan={"quote": {}})
        res = run([o], cfg={"underlyings": []}, ban=["IDEA"])
        self.assertIn("ban:", reasons(res))

    def test_fingerprint_changes_with_the_order(self):
        a, b = order(), order(qty=150)
        self.assertNotEqual(check.fingerprint(a), check.fingerprint(b))


if __name__ == "__main__":
    unittest.main()
