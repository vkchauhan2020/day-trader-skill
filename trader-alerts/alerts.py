#!/usr/bin/env python3
"""Price and time alerts plus the NSE clock for trader-alerts, India edition.
Standard library only. Never places an order.

  clock                    NSE open / pre-open / closed, in IST, with the reason
  quote SYM [SYM ...]      prices; --write saves trader/prices.json
  add --from-plan          rules from trader/plan.json:
                             options: spot trigger and invalidation on the index,
                                      premium stop, T1, T2 on the contract (Desk feed),
                                      and a time rule at exit_by
                             stocks:  stop, target, exit_by
  add SYM above|below X    one price rule;  add --at 15:15 --note "flat"  a time rule
  check                    evaluates every active rule once; each rule rings once.
                           --notify also sends rung alerts with the Desk's notify.py
  list | reset

    python3 alerts.py clock
    python3 alerts.py quote NIFTY BANKNIFTY NSE:RELIANCE --write
    python3 alerts.py add --from-plan
    python3 alerts.py check --notify

Price sources: index/stock prices from Yahoo (delayed) or Dhan (--source dhan,
read-only); option premiums only from the Desk feed (options_data.py quote).
Rules live in trader/alerts.json.
"""

import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

NOTIFY = os.environ.get("NOTIFY_SCRIPT", "/paperclip/tools/notify.py")


class AlertError(Exception):
    pass


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load(path):
    if not os.path.exists(path):
        return {"rules": []}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(path, doc):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")
    os.replace(path + ".tmp", path)


def is_contract(sym):
    return len(str(sym).split()) == 4


def rules_from_plan(plan):
    """Rules for one plan. Option rules on the premium name the contract."""
    rules = []
    if plan.get("instrument", "OPT") == "OPT":
        idx = plan["index"]
        c = "%s %s %s %s" % (idx, plan["expiry"], int(float(plan["strike"])) if float(plan["strike"]).is_integer()
                             else plan["strike"], plan["side"])
        trig = plan.get("trigger") or {}
        if "spot_above" in trig:
            rules.append({"id": "%s-trigger" % idx, "symbol": idx, "kind": "above", "price": trig["spot_above"],
                          "note": "entry trigger for %s" % c})
        if "spot_below" in trig:
            rules.append({"id": "%s-trigger" % idx, "symbol": idx, "kind": "below", "price": trig["spot_below"],
                          "note": "entry trigger for %s" % c})
        rules += [
            {"id": "%s-stop" % c, "symbol": c, "kind": "below", "price": plan["stop_premium"], "note": "STOP: exit"},
            {"id": "%s-t1" % c, "symbol": c, "kind": "above", "price": plan["t1_premium"], "note": "T1 reached"},
            {"id": "%s-t2" % c, "symbol": c, "kind": "above", "price": plan["t2_premium"], "note": "T2 reached"},
        ]
    else:
        s = plan["symbol"]
        rules += [{"id": "%s-stop" % s, "symbol": s, "kind": "below", "price": plan["stop"], "note": "STOP: exit"},
                  {"id": "%s-target" % s, "symbol": s, "kind": "above", "price": plan["target"], "note": "target"}]
    if plan.get("exit_by"):
        rules.append({"id": "flat-by", "symbol": None, "kind": "time", "at": str(plan["exit_by"])[11:16],
                      "note": "exit by now: flatten any open position"})
    for r in rules:
        r["fired"] = False
    return rules


def evaluate(rules, prices, now_ist):
    """Mark and return the rules that ring now. prices: {symbol: price}."""
    rung = []
    for r in rules:
        if r.get("fired"):
            continue
        hit = False
        if r["kind"] == "time":
            hit = now_ist.strftime("%H:%M") >= r["at"]
        else:
            p = _f(prices.get(r["symbol"]))
            if p is None:
                continue
            hit = p >= float(r["price"]) if r["kind"] == "above" else p <= float(r["price"])
            if hit:
                r["last"] = p
        if hit:
            r["fired"] = True
            r["fired_at"] = now_ist.isoformat(timespec="seconds")
            rung.append(r)
    return rung


def price_of(sym, source, cfg):
    if is_contract(sym):
        idx, exp, strike, side = sym.split()
        q = data.optfeed("quote", idx, exp, strike, side)
        j = q.get("json") or {}
        if q.get("no_live_data") or not q.get("ok"):
            raise AlertError("no live premium for %s from the Desk feed" % sym)
        return _f(j.get("ltp") or j.get("last") or j.get("bid")), "optfeed"
    if source == "dhan":
        exch, s, is_index = india.parse_symbol(sym)
        if not is_index:
            raise AlertError("dhan quotes for stocks need a security id; use yahoo for %s" % sym)
        r = data.dhan_ltp({"IDX_I": [data.dhan_index_id(s, cfg)]})
        return _f(list(r["prices"].values())[0]), "dhan"
    return _f(data.yahoo_quote(sym)["ltp"]), "yahoo (delayed)"


def notify(text):
    if not os.path.exists(NOTIFY):
        return False
    p = subprocess.run(["python3", NOTIFY, text], capture_output=True, text=True, timeout=30)
    return "sent" in (p.stdout or "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Alerts and the NSE clock (trader-alerts, India).")
    ap.add_argument("cmd", choices=["clock", "quote", "add", "check", "list", "reset"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--from-plan", action="store_true")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--at")
    ap.add_argument("--note", default="")
    ap.add_argument("--rules", default="trader/alerts.json")
    ap.add_argument("--prices", default="trader/prices.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--source", choices=["yahoo", "dhan"])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--now")
    a = ap.parse_args(argv)
    try:
        now_ist = india.to_ist(india.parse_now(a.now))
        cfg = load(a.config) if os.path.exists(a.config) else {}
        source = a.source or ("dhan" if cfg.get("data_provider") == "dhan" else "yahoo")
        if a.cmd == "clock":
            st, why = india.market_status(now_ist)
            print("NSE is %s at %s (%s)." % (st.upper(), india.stamp(now_ist), why))
            if st != "open":
                today_ok = india.trading_day(now_ist.date())[0]
                nxt = now_ist.date() if today_ok and now_ist.time() < india.OPEN \
                    else india.next_trading_day(now_ist.date())
                print("Next session: %s 09:15 IST." % nxt.strftime("%a %Y-%m-%d"))
            return 0
        if a.cmd == "quote":
            if not a.args:
                raise AlertError("quote which symbols? e.g. quote NIFTY NSE:RELIANCE")
            out, detail = {}, {}
            for s in a.args:
                p, src = price_of(s, source, cfg)
                out[s] = p
                detail[s] = {"source": src, "fetched": now_ist.isoformat(timespec="seconds")}
                print("%-28s %10s  %s" % (s, "%.2f" % p if p is not None else "n/a", src))
            if a.write:
                save(a.prices, {"as_of": now_ist.isoformat(timespec="seconds"), "prices": out, "detail": detail})
            return 0
        doc = load(a.rules)
        if a.cmd == "add":
            if a.from_plan:
                with open(a.plan, encoding="utf-8") as fh:
                    new = rules_from_plan(json.load(fh))
            elif a.at:
                new = [{"id": "time-%s" % a.at, "symbol": None, "kind": "time", "at": a.at, "note": a.note, "fired": False}]
            elif len(a.args) == 3 and a.args[1] in ("above", "below"):
                new = [{"id": "%s-%s-%s" % tuple(a.args), "symbol": a.args[0], "kind": a.args[1],
                        "price": float(a.args[2]), "note": a.note, "fired": False}]
            else:
                raise AlertError("add --from-plan | add SYM above|below PRICE | add --at HH:MM")
            ids = {r["id"] for r in new}
            doc["rules"] = [r for r in doc["rules"] if r["id"] not in ids] + new
            save(a.rules, doc)
            for r in new:
                print("added %s: %s" % (r["id"], r["note"]))
            return 0
        if a.cmd == "list":
            for r in doc["rules"]:
                print("%-36s %-6s %-10s %s%s" % (r["id"], r["kind"], r.get("price", r.get("at")),
                                                 r.get("note", ""), " (rung %s)" % r["fired_at"] if r.get("fired") else ""))
            return 0
        if a.cmd == "reset":
            save(a.rules, {"rules": []})
            print("cleared")
            return 0
        # check
        prices = {}
        for s in sorted({r["symbol"] for r in doc["rules"] if r.get("symbol") and not r.get("fired")}):
            try:
                prices[s] = price_of(s, source, cfg)[0]
            except (AlertError, data.DataError) as e:
                print("skip %s: %s" % (s, e))
            data.polite_sleep(0.3)
        rung = evaluate(doc["rules"], prices, now_ist)
        save(a.rules, doc)
        for r in rung:
            msg = "%s %s: %s%s" % (now_ist.strftime("%H:%M"), r.get("symbol") or "clock", r.get("note"),
                                   (" (%.2f)" % r["last"]) if r.get("last") is not None else "")
            print("RING " + msg)
            if a.notify:
                print("  telegram: %s" % ("sent" if notify(msg) else "not sent (no notify.py here)"))
        if not rung:
            print("nothing rang (%d active rules)" % sum(1 for r in doc["rules"] if not r.get("fired")))
        return 0
    except (AlertError, india.IndiaError, data.DataError, OSError, KeyError) as e:
        print("alerts.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
