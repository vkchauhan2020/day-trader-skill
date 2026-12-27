import datetime
import unittest

from _load import load

entry = load("trader-entry", "entry")
D = datetime.date(2026, 12, 28)


def bars(closes, start="09:15", highs=None, lows=None):
    t = datetime.datetime.combine(D, datetime.time(*map(int, start.split(":"))))
    out = []
    for i, c in enumerate(closes):
        h = highs[i] if highs else c + 5
        l = lows[i] if lows else c - 5
        out.append({"t": t + datetime.timedelta(minutes=5 * i), "o": c, "h": h, "l": l, "c": c, "v": 0})
    return out


def at(hhmm):
    return datetime.datetime.combine(D, datetime.time(*map(int, hhmm.split(":"))))


class Entry(unittest.TestCase):
    OR = [26000, 26010, 25995]          # range 25990..26015

    def test_waits_for_the_opening_range(self):
        r = entry.evaluate(bars(self.OR[:2]), at("09:26"))
        self.assertEqual(r["status"], "waiting")
        self.assertIn("09:15-09:30", r["why"])

    def test_long_trigger_on_a_close_not_a_wick(self):
        b = bars(self.OR + [26012, 26014, 26030], highs=[26005, 26015, 26000, 26040, 26020, 26035])
        r = entry.evaluate(b, at("09:50"))
        self.assertEqual(r["status"], "triggered")
        self.assertEqual((r["direction"], r["bar_close"], r["trigger_level"]), ("long", "09:45", 26015))

    def test_index_short_trigger(self):
        r = entry.evaluate(bars(self.OR + [25980]), at("09:40"))
        self.assertEqual((r["status"], r["direction"]), ("triggered", "short"))

    def test_stock_is_long_only(self):
        r = entry.evaluate(bars([1250, 1252, 1248, 1230]), at("09:40"), is_index=False)
        self.assertEqual(r["status"], "waiting")
        with self.assertRaises(entry.EntryError):
            entry.evaluate(bars([1250]), at("09:40"), setup="level", level=1240, short=True, is_index=False)

    def test_incomplete_bar_does_not_count(self):
        r = entry.evaluate(bars(self.OR + [26050]), at("09:33"))
        self.assertEqual(r["status"], "waiting")

    def test_expires_after_cutoff(self):
        b = bars(self.OR + [26000] * 70)
        r = entry.evaluate(b, at("14:50"), cutoff=datetime.time(14, 45))
        self.assertEqual(r["status"], "expired")
        r = entry.evaluate(b, at("14:05"), cutoff=datetime.time(14, 0))
        self.assertEqual(r["status"], "expired")

    def test_level_setup(self):
        r = entry.evaluate(bars([26000, 26020, 26060]), at("09:35"), setup="level", level=26050)
        self.assertEqual((r["status"], r["trigger_level"]), ("triggered", 26050))


if __name__ == "__main__":
    unittest.main()
