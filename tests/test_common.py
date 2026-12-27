import datetime
import unittest

from _load import load

india = load("common", "india")
data = load("common", "data")


class Clock(unittest.TestCase):
    def test_ist_round_trip(self):
        utc = india.parse_now("2026-12-28 09:15")
        self.assertEqual(utc, datetime.datetime(2026, 12, 28, 3, 45))
        self.assertEqual(india.to_ist(utc), datetime.datetime(2026, 12, 28, 9, 15))
        self.assertEqual(india.parse_now("2026-12-28T03:45:00Z"), utc)

    def test_holidays_and_strict_years(self):
        self.assertEqual(india.trading_day(datetime.date(2026, 12, 25)), (False, "NSE holiday: Christmas"))
        self.assertFalse(india.trading_day(datetime.date(2027, 3, 10))[0])
        self.assertTrue(india.trading_day(datetime.date(2026, 12, 28))[0])
        with self.assertRaises(india.IndiaError):
            india.trading_day(datetime.date(2028, 1, 3))
        self.assertEqual(india.next_trading_day(datetime.date(2026, 12, 24)), datetime.date(2026, 12, 28))
        self.assertEqual(india.previous_trading_day(datetime.date(2026, 12, 28)), datetime.date(2026, 12, 24))

    def test_market_status(self):
        d = datetime.date(2026, 12, 28)
        f = lambda h, m: india.market_status(datetime.datetime.combine(d, datetime.time(h, m)))[0]
        self.assertEqual([f(8, 59), f(9, 0), f(9, 15), f(15, 29), f(15, 30)],
                         ["closed", "pre-open", "open", "open", "closed"])


class Symbols(unittest.TestCase):
    def test_parse_and_yahoo(self):
        self.assertEqual(india.parse_symbol("reliance"), ("NSE", "RELIANCE", False))
        self.assertEqual(india.parse_symbol("BSE:500325"), ("BSE", "500325", False))
        self.assertEqual(india.parse_symbol("NIFTY"), ("NSE", "NIFTY", True))
        self.assertEqual(india.yahoo_symbol("NSE:M&M"), "M&M.NS")
        self.assertEqual(india.yahoo_symbol("SENSEX"), "^BSESN")
        self.assertEqual(india.yahoo_symbol("INDIAVIX"), "^INDIAVIX")
        with self.assertRaises(india.IndiaError):
            india.parse_symbol("AAPL.US")

    def test_strikes(self):
        self.assertEqual(india.atm_strike(25474, 50), 25450)
        self.assertEqual(india.pick_strike(25474, 50, "CE", 1), 25500)
        self.assertEqual(india.pick_strike(25474, 50, "PE", 1), 25400)
        with self.assertRaises(india.IndiaError):
            india.pick_strike(25474, 50, "CE", 2)
        self.assertEqual(india.option_name("NIFTY", "2026-12-29", 25500.0, "CE"), "NIFTY 29-Dec-2026 25500 CE")


class Money(unittest.TestCase):
    def test_inr_grouping(self):
        self.assertEqual(india.inr(1234567.5), "₹12,34,567.50")
        self.assertEqual(india.inr(2500), "₹2,500")
        self.assertEqual(india.inr(-950), "-₹950")
        self.assertEqual(india.inr(100000000), "₹10,00,00,000")

    def test_ticks(self):
        self.assertEqual(india.tick_round(102.47), 102.45)
        self.assertEqual(india.tick_ceil(151.71), 151.75)
        self.assertEqual(india.tick_floor(71.79), 71.75)

    def test_costs(self):
        self.assertEqual(india.round_trip_costs(6500, 8000, 1), 120.0)
        c = india.round_trip_costs(6500, 8000, 1, True, {"costs": {"model": "itemised"}})
        self.assertGreater(c, 40)
        self.assertLess(c, 70)

    def test_lots(self):
        self.assertEqual(india.lots_for_risk(2500, 65, 100, 70), 1)
        self.assertEqual(india.lots_for_risk(2500, 65, 140, 100), 0)


class Data(unittest.TestCase):
    def test_dhan_chain_and_bars_parse(self):
        doc = {"data": {"last_price": 25474.2, "oc": {
            "25500.000000": {"ce": {"last_price": 80.5, "top_bid_price": 80.4, "top_ask_price": 80.7, "oi": 1000,
                                    "greeks": {"delta": 0.45}}, "pe": {"last_price": 104.0}},
            "25450.000000": {"ce": {"last_price": 101.0}, "pe": {"last_price": 79.0}}}}}
        c = data.parse_dhan_chain(doc)
        self.assertEqual([r["strike"] for r in c["rows"]], [25450.0, 25500.0])
        self.assertEqual(c["rows"][1]["ce"]["delta"], 0.45)
        bars = data.parse_dhan_bars({"open": [1], "high": [2], "low": [0.5], "close": [1.5], "volume": [10],
                                     "timestamp": [1798515900]})
        self.assertEqual(bars[0]["t"], datetime.datetime(2026, 12, 29, 9, 15))

    def test_require_fresh(self):
        now = datetime.datetime(2026, 12, 28, 4, 45)
        ok = {"source": "dhan", "delayed": False, "as_of": "2026-12-28T10:14:55"}
        self.assertAlmostEqual(data.require_fresh(ok, 15, now), 5.0)
        with self.assertRaises(data.DataError):
            data.require_fresh(dict(ok, as_of="2026-12-28T10:14:00"), 15, now)
        with self.assertRaises(data.DataError):
            data.require_fresh(dict(ok, delayed=True), 15, now)

    def test_nse_date(self):
        self.assertEqual(data.nse_date("16-Jan-2025 20:20:21"), datetime.date(2025, 1, 16))
        self.assertEqual(data.nse_date("24-DEC-2026"), datetime.date(2026, 12, 24))


if __name__ == "__main__":
    unittest.main()
