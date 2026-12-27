import unittest

from _load import load

ins = load("trader-insider", "insider")

PIT = [
    {"symbol": "ABC", "acqName": "A Promoter", "personCategory": "Promoter Group", "secType": "Equity Shares",
     "secAcq": "100000", "secVal": "25000000", "tdpTransactionType": "Buy", "acqMode": "Market Purchase",
     "acqfromDt": "20-Dec-2026", "date": "22-Dec-2026 18:00", "befAcqSharesPer": "1.0", "afterAcqSharesPer": "1.1"},
    {"symbol": "ABC", "acqName": "A Relative", "personCategory": "Immediate relative", "secType": "Equity Shares",
     "secAcq": "500", "secVal": "125000", "tdpTransactionType": "Buy", "acqMode": "Gift",
     "acqfromDt": "01-Dec-2026", "date": "03-Dec-2026 18:00"},
    {"symbol": "ABC", "acqName": "Staff", "personCategory": "Employees/Designated Employees", "secAcq": "10",
     "secVal": "2500", "tdpTransactionType": "Sell", "acqMode": "Market Sale", "date": "23-Dec-2026 10:00"},
    {"symbol": "ABC", "acqName": "B Director", "personCategory": "Director", "secAcq": "1000", "secVal": "250000",
     "tdpTransactionType": "Pledge", "acqMode": "Pledge Creation", "date": "10-Nov-2026 10:00"},
]


class Insider(unittest.TestCase):
    def test_pit_marks_market_trades_by_key_people(self):
        items = ins.parse_pit(PIT)
        self.assertEqual([i["person"] for i in items], ["Staff", "A Promoter", "A Relative", "B Director"])
        by = {i["person"]: i for i in items}
        self.assertTrue(by["A Promoter"]["matters"])
        self.assertEqual(by["A Promoter"]["price"], 250.0)
        self.assertFalse(by["A Relative"]["matters"])
        self.assertFalse(by["Staff"]["matters"])
        self.assertTrue(by["B Director"]["pledge"])

    def test_deals(self):
        rows = [{"Date": "24-DEC-2026", "Symbol": "WESTLIFE", "Security Name": "Westlife", "Client Name": "SBI MF",
                 "Buy/Sell": "BUY", "Quantity Traded": "6875261", "Trade Price / Wght. Avg. Price": "572.60"}]
        d = ins.parse_deals(rows, "bulk")[0]
        self.assertEqual((d["symbol"], d["side"]), ("NSE:WESTLIFE", "Buy"))
        self.assertAlmostEqual(d["value"] / 1e7, 393.68, places=2)


if __name__ == "__main__":
    unittest.main()
