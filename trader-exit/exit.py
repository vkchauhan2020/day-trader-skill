#!/usr/bin/env python3
"""Stop and targets for trader-exit, India edition. Standard library only.

Turns the signal from trader-entry (trader/entry.json) into a plan
(trader/plan.json) with the stop and targets fixed BEFORE the entry.

Index options (default for NIFTY / BANKNIFTY / SENSEX):
    long signal -> buy CE, short signal -> buy PE (long options only)
    strike      ATM of the spot, or --offset 1 (one strike OTM) / -1 (ITM)
    stop        entry premium x (1 - stop_pct/100), default 30%, on the 0.05 tick
    T1, T2      entry + t1_r x R and entry + t2_r x R (default 1.6R and 2.6R), rounded up
    trigger     {"spot_above": signal level} for CE, {"spot_below": ...} for PE
    valid       from now to now + plan_valid_minutes (default 90), exit by flat_by (15:15)

    python3 exit.py --premium 102.5 --expiry 2026-12-29 --lot-size 75
    python3 exit.py --index NIFTY --side CE --spot 26010 --level 26020 --premium 102.5 --expiry 2026-12-29 --lot-size 75
    python3 exit.py --premium-from optfeed --expiry 2026-12-29 --lot-size 75     # live quote from the Desk feed

Stocks (NSE:RELIANCE, long only):
    stop  or-mid | or-low | price:X | pct:X  (default or-mid of the opening range)
    target  R multiple, default 2R

    python3 exit.py --stock --stop or-low --target 2R

The plan's keys for options are the Options Desk paper_sim.py keys, so the
same file can be replayed there. It never places an order.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

DEFAULTS = {"stop_pct": 30, "t1_r": 1.6, "t2_r": 2.6, "plan_valid_minutes": 90, "flat_by": "15:15",
            "min_premium": 40, "max_premium": 400, "stock_target_r": 2.0}


class ExitError(Exception):
    pass


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def option_levels(entry, stop_pct, t1_r, t2_r):
    """(stop, t1, t2, R) on the 0.05 tick. The stop is rounded to the nearest
    tick, the targets UP, so they are never under their R multiple."""
    entry = india.tick_round(entry)
    stop = india.tick_round(entry * (1 - float(stop_pct) / 100))
    if stop <= 0 or stop >= entry:
        raise ExitError("stop %.2f is not below the entry %.2f" % (stop, entry))
    r = round(entry - stop, 2)
    return entry, stop, india.tick_ceil(entry + float(t1_r) * r), india.tick_ceil(entry + float(t2_r) * r), r


def build_option_plan(signal, premium, expiry, lot_size, cfg, now_ist, offset=0, quote=None):
    c = dict(DEFAULTS)
    c.update(cfg or {})
    index = str(signal.get("symbol") or signal.get("index") or "").upper()
    if index not in india.INDICES:
        raise ExitError("%r is not an index underlying (NIFTY, BANKNIFTY, FINNIFTY, SENSEX)" % index)
    direction = signal.get("direction", "long")
    side = signal.get("side") or ("CE" if direction == "long" else "PE")
    spot = _f(signal.get("spot") or signal.get("price"))
    level = _f(signal.get("trigger_level") or signal.get("level"))
    if spot is None:
        raise ExitError("no spot in the signal: pass --spot")
    step = india.strike_step(index, c)
    strike = _f(signal.get("strike")) or india.pick_strike(spot, step, side, offset)
    if not lot_size or int(lot_size) <= 0:
        raise ExitError("--lot-size is required: take it from the contract file or the feed for %s" % expiry)
    entry, stop, t1, t2, r = option_levels(premium, c["stop_pct"], c["t1_r"], c["t2_r"])
    if entry < float(c["min_premium"]) or entry > float(c["max_premium"]):
        raise ExitError("premium %.2f is outside %s..%s: pick another strike or no trade"
                        % (entry, c["min_premium"], c["max_premium"]))
    flat = india.parse_hhmm(c["flat_by"], "flat_by")
    until = now_ist + datetime.timedelta(minutes=int(c["plan_valid_minutes"]))
    exit_by = datetime.datetime.combine(now_ist.date(), flat)
    if until > exit_by:
        until = exit_by
    trig = {("spot_above" if side == "CE" else "spot_below"): level if level is not None else spot}
    return {
        "created_by": "trader-exit", "date": now_ist.date().isoformat(), "instrument": "OPT",
        "index": index, "expiry": str(expiry), "side": side, "strike": strike, "trigger": trig,
        "valid_from": now_ist.replace(second=0, microsecond=0).isoformat(),
        "valid_until": until.replace(second=0, microsecond=0).isoformat(),
        "entry_limit": entry, "stop_premium": stop, "t1_premium": t1, "t2_premium": t2,
        "lot_size": int(lot_size), "exit_by": exit_by.isoformat(),
        "spot": spot, "quote": quote or {}, "risk_per_unit": r,
        "stop_pct": round(100 * r / entry, 1), "t1_r": round((t1 - entry) / r, 2), "t2_r": round((t2 - entry) / r, 2),
        "setup": signal.get("setup"),
        "rationale": signal.get("rationale") or "%s %s signal at %s (%s)" % (
            index, direction, level if level is not None else spot, signal.get("setup") or "manual"),
        "invalidation": signal.get("invalidation") or "spot back %s %s" % (
            "below" if side == "CE" else "above", (signal.get("opening_range") or {}).get(
                "mid", level if level is not None else spot)),
    }


def build_stock_plan(signal, cfg, now_ist, stop_rule="or-mid", target="2R"):
    c = dict(DEFAULTS)
    c.update(cfg or {})
    if signal.get("direction", "long") != "long":
        raise ExitError("stocks are long only in this pack (intraday short selling is off)")
    entry = _f(signal.get("price"))
    orng = signal.get("opening_range") or {}
    if not entry:
        raise ExitError("no entry price in the signal")
    if stop_rule == "or-mid":
        stop = (_f(orng.get("high")) + _f(orng.get("low"))) / 2 if orng else None
    elif stop_rule == "or-low":
        stop = _f(orng.get("low"))
    elif stop_rule.startswith("price:"):
        stop = _f(stop_rule[6:])
    elif stop_rule.startswith("pct:"):
        stop = entry * (1 - _f(stop_rule[4:]) / 100)
    else:
        raise ExitError("--stop is or-mid, or-low, price:X or pct:X")
    if stop is None:
        raise ExitError("the stop rule %s needs the opening range in the signal" % stop_rule)
    stop = india.tick_floor(stop)
    if stop >= entry:
        raise ExitError("stop %.2f must be below entry %.2f" % (stop, entry))
    m = re.match(r"^(\d+(?:\.\d+)?)R$", str(target).upper())
    if m:
        tgt = india.tick_ceil(entry + float(m.group(1)) * (entry - stop))
    elif str(target).startswith("price:"):
        tgt = _f(str(target)[6:])
    else:
        raise ExitError("--target is like 2R or price:X")
    exit_by = datetime.datetime.combine(now_ist.date(), india.parse_hhmm(c["flat_by"], "flat_by"))
    return {"created_by": "trader-exit", "date": now_ist.date().isoformat(), "instrument": "EQ",
            "symbol": india.display(signal["symbol"]), "entry": entry, "stop": stop, "target": tgt,
            "risk_per_unit": round(entry - stop, 2), "stop_rule": stop_rule,
            "exit_by": exit_by.isoformat(), "setup": signal.get("setup"),
            "rationale": signal.get("rationale") or "%s breakout" % signal.get("symbol"),
            "invalidation": "back below %.2f" % stop}


def lot_size_for(symbol, expiry):
    """Lot size for the expiry's month from NSE's fo_mktlots.csv (e.g. NIFTY, "2026-12-29" -> DEC-26)."""
    d = datetime.date.fromisoformat(str(expiry))
    key = d.strftime("%b-%y").upper()
    lots = data.fo_lot_sizes().get(str(symbol).upper(), {})
    if key not in lots:
        raise ExitError("no NSE lot size for %s %s in fo_mktlots.csv: pass --lot-size" % (symbol, key))
    return lots[key]


def quote_from_optfeed(index, expiry, strike, side):
    r = data.optfeed("quote", index, expiry, int(strike), side)
    if r.get("no_live_data") or not r.get("ok"):
        raise ExitError("NO PLAN: no live data from the Desk feed (%s)" % (r.get("text") or r.get("stderr")))
    q = r.get("json") or {}
    if not q:
        raise ExitError("the Desk feed answered in text, not JSON; read it and pass --premium:\n%s" % r["text"])
    ask = _f(q.get("ask") or q.get("ask_price"))
    out = {"bid": _f(q.get("bid") or q.get("bid_price")), "ask": ask,
           "bid_qty": _f(q.get("bid_qty")), "ask_qty": _f(q.get("ask_qty")),
           "live": bool(q.get("live")), "age_s": _f(q.get("age_s") or q.get("quote_age_s")), "source": "optfeed"}
    if not ask:
        raise ExitError("no ask in the Desk feed quote")
    return ask, out


def describe(p):
    if p["instrument"] == "OPT":
        name = india.option_name(p["index"], p["expiry"], p["strike"], p["side"])
        return "\n".join([
            "%s, %s trigger %s" % (name, "spot above" if p["side"] == "CE" else "spot below", list(p["trigger"].values())[0]),
            "entry LIMIT %.2f, stop %.2f (%.1f%%), T1 %.2f (%.2fR), T2 %.2f (%.2fR)" % (
                p["entry_limit"], p["stop_premium"], p["stop_pct"], p["t1_premium"], p["t1_r"], p["t2_premium"], p["t2_r"]),
            "valid %s to %s, exit by %s" % (p["valid_from"][11:16], p["valid_until"][11:16], p["exit_by"][11:16]),
            "invalid if %s" % p["invalidation"],
            "Next: trader-timemachine (optional), trader-budget for lots. Not financial advice."])
    return "\n".join(["%s entry %.2f, stop %.2f, target %.2f, exit by %s" % (
        p["symbol"], p["entry"], p["stop"], p["target"], p["exit_by"][11:16]),
        "Next: trader-budget for the size. Not financial advice."])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Stop and targets before the entry (trader-exit, India).")
    ap.add_argument("--entry-file", default="trader/entry.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--out", default="trader/plan.json")
    ap.add_argument("--index")
    ap.add_argument("--side", choices=["CE", "PE"])
    ap.add_argument("--spot", type=float)
    ap.add_argument("--level", type=float, help="the spot level that triggers the entry")
    ap.add_argument("--strike", type=float)
    ap.add_argument("--offset", type=int, default=0, help="0 ATM, 1 one strike OTM, -1 one strike ITM")
    ap.add_argument("--expiry")
    ap.add_argument("--lot-size", type=int)
    ap.add_argument("--premium", type=float, help="the LIMIT entry premium (the current ask)")
    ap.add_argument("--premium-from", choices=["optfeed"])
    ap.add_argument("--stock", action="store_true")
    ap.add_argument("--stop", default="or-mid")
    ap.add_argument("--target", default="2R")
    ap.add_argument("--now", help="IST time")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        now_ist = india.to_ist(india.parse_now(a.now))
        cfg = {}
        if os.path.exists(a.config):
            with open(a.config, encoding="utf-8") as fh:
                cfg = json.load(fh)
        signal = {}
        if os.path.exists(a.entry_file):
            with open(a.entry_file, encoding="utf-8") as fh:
                signal = json.load(fh)
        for k, v in (("symbol", a.index), ("side", a.side), ("spot", a.spot), ("level", a.level), ("strike", a.strike)):
            if v is not None:
                signal[k] = v
        if a.side == "PE":
            signal["direction"] = "short"
        if not signal:
            raise ExitError("no signal: run trader-entry first, or pass --index/--spot/--level")
        if a.stock or (signal.get("symbol") and str(signal["symbol"]).upper() not in india.INDICES):
            plan = build_stock_plan(signal, cfg, now_ist, a.stop, a.target)
        else:
            if not a.expiry:
                raise ExitError("--expiry is required (the tracked expiry from the feed)")
            quote = None
            premium = a.premium
            if a.premium_from == "optfeed":
                c = dict(DEFAULTS, **cfg)
                idx = str(signal.get("symbol")).upper()
                side = signal.get("side") or ("CE" if signal.get("direction", "long") == "long" else "PE")
                strike = signal.get("strike") or india.pick_strike(_f(signal.get("spot") or signal.get("price")),
                                                                   india.strike_step(idx, c), side, a.offset)
                signal["strike"] = strike
                premium, quote = quote_from_optfeed(idx, a.expiry, strike, side)
            if premium is None:
                raise ExitError("--premium (the current ask) or --premium-from optfeed is required")
            lot = a.lot_size
            if not lot:
                idx = str(signal.get("symbol")).upper()
                if idx == "SENSEX":
                    raise ExitError("SENSEX is a BSE contract: pass --lot-size from the feed or BSE's contract file")
                lot = lot_size_for(idx, a.expiry)
                print("lot size %d for %s %s from NSE fo_mktlots.csv" % (lot, idx, a.expiry), file=sys.stderr)
            plan = build_option_plan(signal, premium, a.expiry, lot, cfg, now_ist, a.offset, quote)
        if not a.no_write:
            os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
            with open(a.out, "w", encoding="utf-8") as fh:
                json.dump(plan, fh, indent=2)
                fh.write("\n")
    except (ExitError, india.IndiaError, data.DataError) as e:
        print("exit.py: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(plan, indent=2) if a.json else describe(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
