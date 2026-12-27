import datetime
import io
import unittest
from contextlib import redirect_stdout

from _load import load

alerts = load("trader-alerts", "alerts")
india = load("common", "india")

PLAN = {"instrument": "OPT", "index": "NIFTY", "expiry": "2026-12-29", "side": "CE", "strike": 26000,
        "trigger": {"spot_above": 26020}, "entry_limit": 102.5, "stop_premium": 71.75,
        "t1_premium": 151.7, "t2_premium": 182.45, "exit_by": "2026-12-28T15:15:00"}
C = "NIFTY 2026-12-29 26000 CE"


def at(hhmm, day="2026-12-28"):
    return datetime.datetime.fromisoformat("%s %s" % (day, hhmm))


class Alerts(unittest.TestCase):
    def test_rules_from_option_plan(self):
        ids = [r["id"] for r in alerts.rules_from_plan(PLAN)]
        self.assertEqual(ids, ["NIFTY-trigger", C + "-stop", C + "-t1", C + "-t2", "flat-by"])

    def test_each_rule_rings_once(self):
        rules = alerts.rules_from_plan(PLAN)
        rung = alerts.evaluate(rules, {"NIFTY": 26025, C: 110}, at("10:00"))
        self.assertEqual([r["id"] for r in rung], ["NIFTY-trigger"])
        self.assertEqual(alerts.evaluate(rules, {"NIFTY": 26030, C: 110}, at("10:05")), [])
        rung = alerts.evaluate(rules, {C: 70}, at("10:10"))
        self.assertEqual([r["id"] for r in rung], [C + "-stop"])
        rung = alerts.evaluate(rules, {}, at("15:15"))
        self.assertEqual([r["id"] for r in rung], ["flat-by"])

    def test_clock(self):
        def clock(now):
            buf = io.StringIO()
            with redirect_stdout(buf):
                alerts.main(["clock", "--now", now, "--config", "none.json"])
            return buf.getvalue()
        self.assertIn("OPEN", clock("2026-12-28 10:00"))
        self.assertIn("PRE-OPEN", clock("2026-12-28 09:05"))
        out = clock("2026-12-24 16:00")
        self.assertIn("CLOSED", out)
        self.assertIn("Mon 2026-12-28", out)     # 25th is Christmas, then the weekend
        self.assertIn("weekend", clock("2026-12-27 11:00"))


if __name__ == "__main__":
    unittest.main()
