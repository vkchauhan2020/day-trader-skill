#!/usr/bin/env python3
"""Insider and big-money tracker for trader-insider, India edition. Standard library only.

  pit [SYM ...]     SEBI PIT (Prohibition of Insider Trading) disclosures filed
                    with NSE for each name: who (promoter, promoter group,
                    director, KMP, relative), buy or sell, how (market, off
                    market, gift, pledge), shares, value, holding before and
                    after, trade and filing dates. Market buys and sells by
                    promoters, directors and KMP are marked as the ones that matter.
  deals [SYM ...]   today's NSE bulk and block deals (archive CSVs), filtered to
                    your names, or the biggest by value with --all.
  new               only PIT items not seen before (state in trader/state/insider.json)

    python3 insider.py pit RELIANCE INFY
    python3 insider.py deals --all
    python3 insider.py new                      # names from the watchlist, plan and positions

Disclosures are filed within 2 trading days of the trade (SEBI PIT Reg. 7);
the filing date is when the market could know. Not a signal on its own.
"""

import argparse
import datetime
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

KEY_PEOPLE = ("promoter", "director", "key managerial", "kmp")
MARKET = ("market purchase", "market sale")


def _f(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_pit(rows):
    out = []
    for r in rows or []:
        cat = str(r.get("personCategory") or "")
        mode = str(r.get("acqMode") or "")
        side = str(r.get("tdpTransactionType") or "").title()
        qty, val = _f(r.get("secAcq")), _f(r.get("secVal"))
        key = any(k in cat.lower() for k in KEY_PEOPLE)
        out.append({
            "symbol": "NSE:" + str(r.get("symbol")), "person": r.get("acqName"), "category": cat,
            "side": side, "mode": mode, "security": r.get("secType"), "qty": qty, "value": val,
            "price": round(val / qty, 2) if qty and val else None,
            "before_pct": _f(r.get("befAcqSharesPer")), "after_pct": _f(r.get("afterAcqSharesPer")),
            "traded": r.get("acqfromDt"), "traded_to": r.get("acqtoDt"), "filed": r.get("date") or r.get("intimDt"),
            "matters": key and mode.lower() in MARKET,
            "pledge": "pledge" in mode.lower(),
            "id": hashlib.sha1(("%s|%s|%s|%s|%s" % (r.get("symbol"), r.get("acqName"), r.get("acqfromDt"),
                                                    r.get("secAcq"), mode)).encode("utf-8")).hexdigest()[:16]})
    out.sort(key=lambda x: _filed_key(x["filed"]), reverse=True)
    return out


def _filed_key(text):
    for fmt in ("%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.datetime.strptime(str(text).strip().title(), fmt)
        except ValueError:
            pass
    return datetime.datetime.min


def parse_deals(rows, kind):
    out = []
    for r in rows:
        qty = _f(r.get("Quantity Traded"))
        px = _f(r.get("Trade Price / Wght. Avg. Price"))
        out.append({"kind": kind, "date": r.get("Date"), "symbol": "NSE:" + str(r.get("Symbol", "")).strip(),
                    "name": r.get("Security Name"), "client": r.get("Client Name"),
                    "side": str(r.get("Buy/Sell", "")).title(), "qty": qty, "price": px,
                    "value": qty * px if qty and px else None})
    return out


def watch_names():
    names = []
    for p in ("trader/watchlist.json", "trader/plan.json", "trader/portfolio.json"):
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
            names += [h["symbol"] for h in doc.get("hits", [])]
            if doc.get("symbol"):
                names.append(doc["symbol"])
            names += [x["contract"] for x in doc.get("positions", []) if ":" in str(x.get("contract", ""))]
    out = []
    for n in names:
        exch, sym, is_index = india.parse_symbol(n)
        if not is_index and sym not in out:
            out.append(sym)
    return out


def cr(v):
    return "n/a" if v is None else ("₹%.2f cr" % (v / 1e7) if v >= 1e6 else india.inr(v, 0))


def show_pit(items):
    for i in items:
        flag = "**" if i["matters"] else ("PL" if i["pledge"] else "  ")
        print("%s %-14s %-11s %-4s %-18s %s %s, %s (%s); traded %s, filed %s; holding %s%% -> %s%%" % (
            flag, i["symbol"], (i["category"] or "")[:11], i["side"][:4], (i["mode"] or "")[:18],
            "{:,.0f}".format(i["qty"] or 0), (i["security"] or "")[:6], cr(i["value"]), i["person"],
            i["traded"], i["filed"], i["before_pct"], i["after_pct"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Insider (SEBI PIT) disclosures and bulk/block deals (trader-insider).")
    ap.add_argument("cmd", choices=["pit", "deals", "new"])
    ap.add_argument("symbols", nargs="*")
    ap.add_argument("--all", action="store_true", help="deals: every deal, biggest first")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--state", default="trader/state/insider.json")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    syms = [s.upper().split(":")[-1] for s in a.symbols] or watch_names()
    try:
        if a.cmd == "deals":
            deals = parse_deals(data.nse_csv("content/equities/bulk.csv"), "bulk") + \
                parse_deals(data.nse_csv("content/equities/block.csv"), "block")
            if not a.all:
                deals = [d for d in deals if d["symbol"].split(":")[1] in syms]
            deals.sort(key=lambda d: -(d["value"] or 0))
            if a.json:
                print(json.dumps(deals[:a.top], indent=2))
                return 0
            for d in deals[:a.top]:
                print("%-5s %s %-14s %-4s %12s @ %9.2f = %-12s %s" % (d["kind"], d["date"], d["symbol"], d["side"],
                      "{:,.0f}".format(d["qty"] or 0), d["price"] or 0, cr(d["value"]), d["client"]))
            print("%d deal%s shown (NSE bulk.csv / block.csv, last trading day)." % (
                min(len(deals), a.top), "" if len(deals) == 1 else "s"))
            return 0
        if not syms:
            print("insider.py: which names? pass symbols or run trader-scanner first", file=sys.stderr)
            return 1
        items = []
        for s in syms:
            try:
                doc = data.nse_json("corporates-pit", index="equities", symbol=s)
                items += parse_pit((doc or {}).get("data"))
            except data.DataError as e:
                print("skip %s: %s" % (s, e))
            data.polite_sleep(0.4)
        if a.cmd == "new":
            seen = {}
            if os.path.exists(a.state):
                with open(a.state, encoding="utf-8") as fh:
                    seen = json.load(fh).get("seen", {})
            items = [i for i in items if i["id"] not in seen]
            seen.update({i["id"]: i["filed"] for i in items})
            os.makedirs(os.path.dirname(a.state) or ".", exist_ok=True)
            with open(a.state, "w", encoding="utf-8") as fh:
                json.dump({"seen": seen}, fh, indent=1)
        if a.json:
            print(json.dumps(items, indent=2))
            return 0
        show_pit(items[:a.top] if a.cmd == "pit" else items)
        n = sum(1 for i in items if i["matters"])
        print("%d disclosure%s, %d market trade%s by promoters/directors/KMP (**), PL = pledge. "
              "Filed after the trade; not a signal on its own. Not financial advice."
              % (len(items), "" if len(items) == 1 else "s", n, "" if n == 1 else "s"))
        return 0
    except (data.DataError, india.IndiaError) as e:
        print("insider.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
