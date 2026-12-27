import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from _load import ROOT, load

ticket = load("trader-broker", "ticket")
check = load("trader-risk", "check")
size = load("trader-budget", "size")

PLAN = {"instrument": "OPT", "index": "NIFTY", "expiry": "2026-12-29", "side": "CE", "strike": 26000,
        "entry_limit": 100.0, "stop_premium": 70.0, "t1_premium": 150.0, "t2_premium": 180.0,
        "lot_size": 75, "spot": 26010,
        "quote": {"bid": 99.5, "ask": 100.5, "bid_qty": 300, "ask_qty": 300, "live": True, "age_s": 2}}
NOW = "2026-12-28 10:15"


def jload(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class Yes(unittest.TestCase):
    def setUp(self):
        self.o = size.size_option(PLAN, {}, "2026-12-28")["order"]

    def test_plain_yes(self):
        self.assertTrue(ticket.parse_yes("yes", self.o)[0])
        self.assertTrue(ticket.parse_yes("haan", self.o)[0])
        self.assertTrue(ticket.parse_yes("yes 1 lot at 100", self.o)[0])

    def test_refusals(self):
        for r in ("ok", "sure", "kar do", "yes?", "yes to all", "yes but wait", "yes sab", ""):
            self.assertFalse(ticket.parse_yes(r, self.o)[0], r)
        self.assertFalse(ticket.parse_yes("yes 2 lots", self.o)[0])
        self.assertFalse(ticket.parse_yes("yes banknifty", self.o, {"NIFTY", "BANKNIFTY"})[0])


class Flow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = lambda *x: os.path.join(self.d, *x)
        os.makedirs(self.p("state"))
        with open(self.p("plan.json"), "w") as fh:
            json.dump(PLAN, fh)
        with open(self.p("day.json"), "w") as fh:
            json.dump({"date": "2026-12-28", "status": "OK"}, fh)

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_cli(self, mod, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = mod.main(args)
        return code, buf.getvalue()

    def common(self):
        return ["--now", NOW, "--config", self.p("none.json"), "--state", self.p("state", "broker.json"),
                "--portfolio", self.p("portfolio.json")]

    def tk(self, cmd, *extra):
        return self.run_cli(ticket, [cmd] + self.common() + ["--orders", self.p("orders.json"),
                                                            "--risk", self.p("state", "risk.json")] + list(extra))

    def risk(self):
        return self.run_cli(check, ["--orders", self.p("orders.json"), "--config", self.p("none.json"),
                                    "--portfolio", self.p("portfolio.json"), "--state", self.p("state", "broker.json"),
                                    "--day", self.p("day.json"), "--ban", self.p("ban.json"), "--now", NOW,
                                    "--out", self.p("state", "risk.json")])

    def test_budget_risk_ticket_fill_exit(self):
        self.assertEqual(self.run_cli(size, ["--plan", self.p("plan.json"), "--config", self.p("none.json"),
                                             "--out", self.p("orders.json"), "--write", "--now", NOW])[0], 0)
        code, out = self.tk("show")
        self.assertEqual(code, 1)
        self.assertIn("NOT READY", out)
        self.assertEqual(self.risk()[0], 0)
        code, out = self.tk("show")
        self.assertEqual(code, 0, out)
        self.assertIn("LIMIT 100.00", out)
        self.assertIn("₹2,250", out)
        self.assertEqual(self.tk("approve", "--index", "1", "--reply", "ok")[0], 1)
        self.assertEqual(self.tk("approve", "--index", "1", "--reply", "yes")[0], 0)
        self.assertEqual(self.tk("placed", "--index", "1", "--order-id", "X1")[0], 0)
        self.assertEqual(self.tk("fill", "--index", "1", "--qty", "75", "--price", "100")[0], 0)
        # a second entry is blocked: one open position, and the trade counts once
        self.assertEqual(self.risk()[0], 1)
        res = jload(self.p("state", "risk.json"))
        reasons = " ".join(res["results"][0]["reasons"])
        self.assertIn("positions:", reasons)
        self.assertEqual(res["today"]["entries"], 1)
        # exit at 128.40: +28.40 x 75 = 2130 minus 120 costs
        c = "NIFTY 2026-12-29 26000 CE"
        self.assertEqual(self.tk("flatten", "--contract", c, "--price", "128.40")[0], 0)
        self.assertEqual(self.risk()[0], 0)
        self.assertEqual(self.tk("fill", "--contract", c, "--side", "SELL", "--qty", "75", "--price", "128.40")[0], 0)
        st = jload(self.p("state", "broker.json"))
        self.assertEqual(st["orders"][-1]["realised_pnl"], 2010.0)
        self.assertEqual(jload(self.p("portfolio.json"))["positions"], [])

    def test_no_network_or_order_api_in_ticket(self):
        src = read(os.path.join(ROOT, "trader-broker", "ticket.py"))
        for bad in ("urllib", "http.client", "requests", "socket", "place_order", "place_stock_order"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
