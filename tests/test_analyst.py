import datetime
import unittest

from _load import load

facts = load("trader-analyst", "facts")

XML = """<xbrli:xbrl>
<in-capmkt:DateOfStartOfReportingPeriod contextRef="OneD">2026-07-01</in-capmkt:DateOfStartOfReportingPeriod>
<in-capmkt:DateOfEndOfReportingPeriod contextRef="OneD">2026-09-30</in-capmkt:DateOfEndOfReportingPeriod>
<in-capmkt:DateOfStartOfReportingPeriod contextRef="FourD">2026-04-01</in-capmkt:DateOfStartOfReportingPeriod>
<in-capmkt:DateOfEndOfReportingPeriod contextRef="FourD">2026-09-30</in-capmkt:DateOfEndOfReportingPeriod>
<in-capmkt:RevenueFromOperations contextRef="FourD" unitRef="INR" decimals="-5">6447110000000</in-capmkt:RevenueFromOperations>
<in-capmkt:RevenueFromOperations contextRef="OneD" unitRef="INR" decimals="-5">3328610000000</in-capmkt:RevenueFromOperations>
<in-capmkt:OtherIncome contextRef="OneD" unitRef="INR">57930000000</in-capmkt:OtherIncome>
<in-capmkt:FinanceCosts contextRef="OneD" unitRef="INR">84810000000</in-capmkt:FinanceCosts>
<in-capmkt:DepreciationDepletionAndAmortisationExpense contextRef="OneD" unitRef="INR">153150000000</in-capmkt:DepreciationDepletionAndAmortisationExpense>
<in-capmkt:ProfitBeforeTax contextRef="OneD" unitRef="INR">386130000000</in-capmkt:ProfitBeforeTax>
<in-capmkt:ProfitLossForPeriod contextRef="OneD" unitRef="INR">295500000000</in-capmkt:ProfitLossForPeriod>
<in-capmkt:BasicEarningsLossPerShareFromContinuingOperations contextRef="OneD" unitRef="INRPerShare">18.88</in-capmkt:BasicEarningsLossPerShareFromContinuingOperations>
</xbrli:xbrl>"""


class Analyst(unittest.TestCase):
    def test_quarter_row_uses_the_quarter_context(self):
        r = facts.quarter_row(XML, datetime.date(2026, 7, 1), datetime.date(2026, 9, 30))
        self.assertEqual(r["revenue"], 3328610000000)
        self.assertEqual(round(r["ebitda"] / facts.CRORE), 56616)     # PBT + fin + D&A - other income
        self.assertEqual(r["eps"], 18.88)

    def test_pick_merges_old_and_new_and_skips_governance(self):
        old = [{"consolidated": "Consolidated", "fromDate": "01-Oct-2024", "toDate": "31-Dec-2024",
                "filingDate": "16-Jan-2025 20:15", "xbrl": "old-q3"},
               {"consolidated": "Consolidated", "fromDate": "01-Apr-2024", "toDate": "31-Dec-2024",
                "filingDate": "16-Jan-2025 20:15", "xbrl": "old-9m"},
               {"consolidated": "Non-Consolidated", "fromDate": "01-Oct-2024", "toDate": "31-Dec-2024",
                "filingDate": "16-Jan-2025 20:20", "xbrl": "old-sa"}]
        new = [{"consolidated": "Consolidated", "qe_Date": "30-SEP-2026", "broadcast_Date": "30-Oct-2026 21:32:55",
                "xbrl": "x/INTEGRATED_FILING_INDAS_1.xml"},
               {"consolidated": None, "qe_Date": "30-SEP-2026", "broadcast_Date": "30-Oct-2026 19:59:07",
                "xbrl": "x/INTEGRATED_FILING_GOVERNANCE_2.xml"},
               {"consolidated": "Standalone", "qe_Date": "30-SEP-2026", "broadcast_Date": "30-Oct-2026 21:32:05",
                "xbrl": "x/INTEGRATED_FILING_INDAS_3.xml"}]
        picks = facts.pick_filings(old, new, 5, True)
        self.assertEqual([p[2] for p in picks], ["x/INTEGRATED_FILING_INDAS_1.xml", "old-q3"])
        self.assertEqual(picks[0][0], datetime.date(2026, 7, 1))
        sa = facts.pick_filings(old, new, 5, False)
        self.assertEqual([p[2] for p in sa], ["x/INTEGRATED_FILING_INDAS_3.xml", "old-sa"])

    def test_yoy_and_qoq(self):
        rows = [{"end": "2026-09-30", "revenue": 110.0, "pat": 11.0, "ebitda": 20.0},
                {"end": "2026-06-30", "revenue": 100.0, "pat": 10.0, "ebitda": 18.0},
                {"end": "2025-09-30", "revenue": 88.0, "pat": 8.0, "ebitda": 15.0}]
        rows = facts.analyse(rows)
        self.assertEqual((rows[0]["revenue_qoq"], rows[0]["revenue_yoy"]), (10.0, 25.0))
        self.assertEqual(rows[0]["ebitda_margin"], 18.2)


if __name__ == "__main__":
    unittest.main()
