import datetime
import unittest

from _load import load

scan = load("trader-scanner", "scan")
NOW = datetime.datetime(2026, 12, 28, 8, 45)       # IST, before the open


def daily(closes, vol=1_000_000, end=datetime.date(2026, 12, 24)):
    out, d = [], end
    for c in reversed(closes):
        while d.weekday() >= 5:
            d -= datetime.timedelta(days=1)
        out.append({"t": datetime.datetime.combine(d, datetime.time(9, 15)), "o": c, "h": c, "l": c, "c": c, "v": vol})
        d -= datetime.timedelta(days=1)
    return list(reversed(out))


class Scanner(unittest.TestCase):
    def test_breakout_and_oversold(self):
        tags, _ = scan.find_setups([100.0] * 29 + [105.0])
        self.assertIn("breakout_20d", tags)
        tags, n = scan.find_setups([200 - 3 * i for i in range(30)])
        self.assertIn("oversold", tags)
        self.assertLess(n["rsi"], 30)

    def test_turnover_filter_in_crore_and_ban_flag(self):
        series = {"ABC": daily([500.0] * 29 + [530.0], vol=1_000_000),     # ₹53 cr
                  "TINY": daily([500.0] * 29 + [530.0], vol=10_000)}       # ₹0.53 cr
        hits, counts = scan.scan_daily(series, NOW, 100, 25, banned={"ABC"})
        self.assertEqual([h["symbol"] for h in hits], ["NSE:ABC"])
        self.assertTrue(hits[0]["fo_ban"])
        self.assertEqual(counts["illiquid"], 1)

    def test_today_bar_is_dropped_until_close(self):
        bars = daily([100.0] * 30, end=datetime.date(2026, 12, 28))
        self.assertEqual(len(scan.complete_daily(bars, NOW)), 29)
        self.assertEqual(len(scan.complete_daily(bars, datetime.datetime(2026, 12, 28, 15, 31))), 30)

    def test_orb_hit(self):
        d = datetime.date(2026, 12, 28)
        t0 = datetime.datetime.combine(d, datetime.time(9, 15))
        closes = [100, 101, 100.5, 101.2, 102.5]
        bars = [{"t": t0 + datetime.timedelta(minutes=5 * i), "o": c, "h": c + 0.5, "l": c - 0.5, "c": c, "v": 1}
                for i, c in enumerate(closes)]
        h = scan.orb_hit(bars, d, datetime.datetime.combine(d, datetime.time(9, 45)))
        self.assertEqual((h["at"], h["or_high"]), ("09:40", 101.5))
        self.assertIsNone(scan.orb_hit(bars, d, datetime.datetime.combine(d, datetime.time(9, 39))))


if __name__ == "__main__":
    unittest.main()
