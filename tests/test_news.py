import unittest

from _load import load

news = load("trader-news", "news")

ROWS = [
    {"an_dt": "23-Dec-2026 20:40:47", "seq_id": "1", "desc": "General Updates",
     "attchmntText": "Network18 Media & Investments Limited has become a direct subsidiary of the Company.",
     "attchmntFile": "https://nsearchives.nseindia.in/corporate/x.pdf"},
    {"an_dt": "22-Dec-2026 21:35:01", "seq_id": "2", "desc": "Credit Rating", "attchmntText": "", "attchmntFile": None},
    {"an_dt": "20-Dec-2026 18:00:00", "seq_id": "3", "desc": "Outcome of Board Meeting",
     "attchmntText": "Un-audited financial results for the quarter and dividend record date", "attchmntFile": None},
    {"an_dt": "bad date", "seq_id": "4", "desc": "x"},
]


class News(unittest.TestCase):
    def test_parse_and_tags(self):
        items = news.parse_announcements(ROWS, "RELIANCE")
        self.assertEqual(len(items), 3)
        self.assertIn("deal", items[0]["tags"])
        self.assertEqual(items[1]["tags"], ["rating"])
        self.assertTrue({"results", "board meeting", "dividend"} <= set(items[2]["tags"]))
        self.assertEqual(items[0]["time"], "2026-12-23T20:40:47")

    def test_seen_items_are_hidden(self):
        items = news.parse_announcements(ROWS, "RELIANCE")
        seen = {items[0]["id"]: "2026-12-24T09:00:00"}
        self.assertEqual(len(news.select(items, seen, False)), 2)
        self.assertEqual(len(news.select(items, seen, True)), 3)
        self.assertEqual(news.select(items, {}, False)[0]["subject"], "General Updates")


if __name__ == "__main__":
    unittest.main()
