#!/usr/bin/env python3
"""Position sizing for trader-budget, India edition. Standard library only, no network.

Sizes ONE trade from trader/plan.json (written by trader-exit) to your rupee
risk cap and writes one LIMIT order to trader/orders.json for trader-risk.
It never places anything.

    python3 size.py                                  # trader/plan.json + trader/config.json
    python3 size.py --write                          # write trader/orders.json
    python3 size.py --opt-plan /paperclip/options-desk/plans/2026-12-28_1015_1.json
                                                     # also write the Options Desk plan (paper_sim.py keys)
    python3 size.py --now "2026-12-28 10:15" --json  # pin the clock (IST)

Options (plan "instrument": "OPT"):
    lots = floor(max_loss_per_trade_inr / (lot_size x (entry_limit - stop_premium)))
    on the contract's expiry day, with expiry_day_half_size: lots // 2
    0 lots is a plain refusal: "no trade".

Stocks (plan "instrument": "EQ"), intraday MIS:
    qty = floor of the smallest of
      max loss   max_loss_per_trade_inr / (entry - stop)
      position   capital_inr x max_position_pct / entry
      max order  max_order_inr / entry
      cash       (cash - buffer) / entry

The estimated round-trip costs (config "costs") are shown next to the max loss.
"""

import argparse
import datetime
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import india  # noqa: E402

DEFAULTS = {"capital_inr": 500000, "max_loss_per_trade_inr": 2500, "max_position_pct": 100,
            "max_order_inr": None, "cash_buffer_pct": 0, "expiry_day_half_size": True,
            "min_t1_r": 1.5, "min_t2_r": 2.5, "product_options": "MIS", "product_equity": "MIS"}
OPT_PLAN_KEYS = ("index", "expiry", "side", "strike", "trigger", "valid_from", "valid_until",
                 "entry_limit", "stop_premium", "t1_premium", "t2_premium", "lots", "lot_size", "exit_by")


class SizeError(Exception):
    pass


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def read_json(path, what, required=True):
    if not path or not os.path.exists(path):
        if required:
            raise SizeError("no %s at %s" % (what, path))
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def size_option(plan, cfg, today):
    c = dict(DEFAULTS)
    c.update(cfg or {})
    entry, stop = _f(plan.get("entry_limit")), _f(plan.get("stop_premium"))
    lot = int(_f(plan.get("lot_size")) or 0)
    if not entry or not stop or lot <= 0:
        raise SizeError("the plan needs entry_limit, stop_premium and lot_size (from the contract file)")
    if stop >= entry:
        raise SizeError("stop_premium %.2f must be below entry_limit %.2f" % (stop, entry))
    cap = float(c["max_loss_per_trade_inr"])
    full = india.lots_for_risk(cap, lot, entry, stop)
    lots, notes = full, []
    if str(plan.get("expiry")) == today and c.get("expiry_day_half_size"):
        lots = full // 2
        notes.append("expiry day: half size, %d lots instead of %d" % (lots, full))
    r = entry - stop
    t1, t2 = _f(plan.get("t1_premium")), _f(plan.get("t2_premium"))
    if t1 and (t1 - entry) / r < float(c["min_t1_r"]) - 1e-9:
        raise SizeError("T1 %.2f is %.2fR, under %sR: no trade" % (t1, (t1 - entry) / r, c["min_t1_r"]))
    if t2 and (t2 - entry) / r < float(c["min_t2_r"]) - 1e-9:
        raise SizeError("T2 %.2f is %.2fR, under %sR: no trade" % (t2, (t2 - entry) / r, c["min_t2_r"]))
    if lots <= 0:
        raise SizeError("0 lots: one lot risks %s (%d x %.2f), over the %s cap: no trade"
                        % (india.inr(lot * r), lot, r, india.inr(cap)))
    qty = lots * lot
    max_loss = round(qty * r, 2)
    costs = india.round_trip_costs(qty * entry, qty * stop, lots, True, c)
    exch = "BFO" if str(plan.get("index", "")).upper() == "SENSEX" else "NFO"
    order = {"exchange": exch, "instrument": "OPT", "underlying": str(plan["index"]).upper(),
             "expiry": str(plan["expiry"]), "strike": plan["strike"], "option_type": str(plan["side"]).upper(),
             "side": "BUY", "product": c["product_options"], "order_type": "LIMIT", "validity": "DAY",
             "lot_size": lot, "qty": qty, "price": india.tick_round(entry),
             "stop": india.tick_round(stop), "target": india.tick_round(t1) if t1 else None,
             "t2": india.tick_round(t2) if t2 else None,
             "plan": {"spot": plan.get("spot"), "quote": plan.get("quote") or {}, "trigger": plan.get("trigger"),
                      "valid_from": plan.get("valid_from"), "valid_until": plan.get("valid_until"),
                      "exit_by": plan.get("exit_by"), "entry": entry, "stop": stop, "t1": t1, "t2": t2,
                      "rationale": plan.get("rationale"), "invalidation": plan.get("invalidation")}}
    return {"order": order, "lots": lots, "full_lots": full, "qty": qty, "max_loss": max_loss,
            "costs": costs, "risk_per_unit": round(r, 2), "notes": notes,
            "name": india.option_name(order["underlying"], order["expiry"], order["strike"], order["option_type"])}


def size_equity(plan, cfg, portfolio=None):
    c = dict(DEFAULTS)
    c.update(cfg or {})
    entry, stop = _f(plan.get("entry")), _f(plan.get("stop"))
    if not entry or not stop or stop >= entry:
        raise SizeError("the plan needs entry above stop (long only)")
    exch, sym, is_index = india.parse_symbol(plan.get("symbol"))
    if is_index:
        raise SizeError("%s is an index: trade it through options (instrument OPT)" % sym)
    r = entry - stop
    cash = _f((portfolio or {}).get("cash"))
    capital = float(c["capital_inr"])
    if cash is None:
        cash = capital
    buffer = capital * float(c["cash_buffer_pct"]) / 100
    caps = {"max loss": float(c["max_loss_per_trade_inr"]) / r,
            "position": capital * float(c["max_position_pct"]) / 100 / entry,
            "cash": max(cash - buffer, 0) / entry}
    if c.get("max_order_inr"):
        caps["max order"] = float(c["max_order_inr"]) / entry
    binding = min(caps, key=caps.get)
    qty = int(math.floor(caps[binding] + 1e-9))
    if qty <= 0:
        raise SizeError("0 shares (bound by %s): no trade" % binding)
    t1 = _f(plan.get("target"))
    if t1 and (t1 - entry) / r < float(c["min_t1_r"]) - 1e-9:
        raise SizeError("target %.2f is %.2fR, under %sR: no trade" % (t1, (t1 - entry) / r, c["min_t1_r"]))
    order = {"exchange": exch, "instrument": "EQ", "symbol": sym, "side": "BUY",
             "product": c["product_equity"], "order_type": "LIMIT", "validity": "DAY", "lot_size": 1,
             "qty": qty, "price": india.tick_round(entry), "stop": india.tick_round(stop),
             "target": india.tick_round(t1) if t1 else None,
             "plan": {"entry": entry, "stop": stop, "t1": t1, "rationale": plan.get("rationale"),
                      "invalidation": plan.get("invalidation"), "exit_by": plan.get("exit_by")}}
    return {"order": order, "qty": qty, "bound_by": binding, "max_loss": round(qty * r, 2),
            "costs": india.round_trip_costs(qty * entry, qty * stop, 1, False, c),
            "risk_per_unit": round(r, 2), "notes": [], "name": "%s:%s" % (exch, sym)}


def opt_plan(plan, res):
    """The Options Desk plan file: paper_sim.py keys only, lots filled in."""
    out = {k: plan.get(k) for k in OPT_PLAN_KEYS}
    out["lots"] = res["lots"]
    return out


def describe(res):
    lines = ["%s: BUY %s units%s at LIMIT %s" % (
        res["name"], res["qty"], (" (%d lots x %d)" % (res["lots"], res["order"]["lot_size"])) if "lots" in res else "",
        "%.2f" % res["order"]["price"])]
    lines.append("stop %.2f, risk %.2f a unit: max loss %s at the stop, est. costs %s"
                 % (res["order"]["stop"], res["risk_per_unit"], india.inr(res["max_loss"]), india.inr(res["costs"])))
    if res.get("bound_by"):
        lines.append("size bound by: %s" % res["bound_by"])
    lines += res["notes"]
    lines.append("Next: trader-risk checks it. Education and tooling, not financial advice.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Size one trade from the plan (trader-budget, India).")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--out", default="trader/orders.json")
    ap.add_argument("--write", action="store_true", help="write the order to --out")
    ap.add_argument("--opt-plan", help="also write the Options Desk plan JSON here")
    ap.add_argument("--now", help="IST time, e.g. \"2026-12-28 10:15\"")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        today = india.to_ist(india.parse_now(a.now)).date().isoformat()
        plan = read_json(a.plan, "plan (run trader-exit first)")
        cfg = read_json(a.config, "config", required=False) or {}
        if str(plan.get("instrument", "OPT")).upper() == "OPT":
            res = size_option(plan, cfg, today)
        else:
            res = size_equity(plan, cfg, read_json(a.portfolio, "portfolio", required=False))
        if a.write:
            os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
            with open(a.out, "w", encoding="utf-8") as fh:
                json.dump({"created_by": "trader-budget", "date": today, "orders": [res["order"]]}, fh, indent=2)
                fh.write("\n")
        if a.opt_plan:
            if "lots" not in res:
                raise SizeError("--opt-plan is for option plans only")
            os.makedirs(os.path.dirname(a.opt_plan) or ".", exist_ok=True)
            with open(a.opt_plan, "w", encoding="utf-8") as fh:
                json.dump(opt_plan(plan, res), fh, indent=2)
                fh.write("\n")
    except (SizeError, india.IndiaError) as e:
        print("size.py: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2, default=str) if a.json else describe(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
