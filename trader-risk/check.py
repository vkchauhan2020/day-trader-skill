#!/usr/bin/env python3
"""Pre-trade risk check for trader-risk, India edition. Standard library only, no network.

Reads the proposed orders (trader/orders.json) and checks every one against
your rules (trader/config.json), your account (trader/portfolio.json), the
day's status from the morning brief (trader/state/day.json) and what was
placed today (trader/state/broker.json). Each order gets PASS or BLOCK with
the reasons. Orders are checked in file order as if each PASS had filled.

    python3 check.py                                 # the trader/ files, writes trader/state/risk.json
    python3 check.py --now "2026-12-28 10:15"        # pin the clock (IST)
    python3 check.py --orders trader/orders.json --json
    python3 check.py --no-write                      # check without recording the verdicts

ENTRY opens a position (a BUY of an option or stock). EXIT only closes what
you hold. Getting out is never blocked by a day limit: for an exit every rule
except format turns into a warning.

What blocks an order (every order):
  format     missing exchange/symbol/side, qty not a whole number of lots,
             a price off the 0.05 tick, a non-LIMIT entry while "limit_only"
  asset      options while "allow_options" is false; futures unless
             "allow_futures"; selling an option to open while
             "long_options_only"; an underlying not in "underlyings"
  short      selling more than you hold, unless "allow_short"

What blocks an entry (on top):
  ban        a stock in the NSE F&O ban list (trader/state/fo_ban.json or "ban_list")
  day        the brief says BLOCKED, or GAP RULE without a confirmed gap check
  liquidity  spread/mid over max_spread_pct, premium outside min/max_premium,
             bid or ask quantity under one lot (when the order carries a quote)
  freshness  "require_live_quote": the quote is not live or older than fresh_seconds
  strike     not ATM or one strike either side (needs the plan's spot)
  stop       no stop; a stop not 25-35% below the premium (option stop band)
  targets    T1 under min_t1_r x R or T2 under min_t2_r x R
  loss       lots x lot size x (entry - stop) over max_loss_per_trade_inr
  expiry     on the underlying's expiry day: more than half the lots, or after
             expiry_day_no_entries_after
  daily loss realised loss today at max_daily_loss_inr, or the open risk of
             today's entries plus this one over it
  profit lock realised profit today at day_profit_lock_inr
  trades     max_trades_per_day entries already today
  positions  max_open_positions already open
  window     before no_entries_before / after no_entries_after, or the market is closed
  size/cash  under min_order_inr, over max_order_inr, over the cash buffer
  duplicate  the same contract and side twice, or already placed today

Exit code 0 when every order passes, 1 when any is blocked.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import india  # noqa: E402

DEFAULTS = {
    "capital_inr": 500000, "cash_buffer_pct": 0, "max_order_inr": None, "min_order_inr": 0,
    "max_loss_per_trade_inr": 2500, "max_daily_loss_inr": 5000, "day_profit_lock_inr": 9500,
    "max_trades_per_day": 3, "max_orders_per_day": 10, "max_open_positions": 1,
    "require_stop": True, "limit_only": True,
    "no_entries_before": "09:30", "no_entries_after": "14:45",
    "expiry_day_no_entries_after": "14:00", "expiry_day_half_size": True,
    "flat_by": "15:15", "paper": True, "blocked": [], "ban_list": [],
    "allow_options": True, "allow_futures": False, "allow_short": False, "long_options_only": True,
    "underlyings": ["NIFTY", "BANKNIFTY", "SENSEX"],
    "max_spread_pct": 3.0, "min_premium": 40, "max_premium": 400,
    "stop_pct_min": 25, "stop_pct_max": 35, "min_t1_r": 1.5, "min_t2_r": 2.5,
    "strike_band": 1, "require_live_quote": False, "fresh_seconds": 15,
    "require_day_ok": True, "gap_limit_pct": 0.58,
}
ORDER_FIELDS = ("exchange", "segment", "instrument", "symbol", "underlying", "expiry", "strike",
                "option_type", "side", "product", "order_type", "qty", "lots", "lot_size",
                "price", "trigger_price", "stop", "target", "t2", "validity")
EXCHANGES = {"NSE", "BSE", "NFO", "BFO"}
ORDER_TYPES = {"LIMIT", "MARKET", "SL", "SL-M"}
PRODUCTS = {"MIS", "NRML", "CNC"}
EPS = 0.001


class RiskError(Exception):
    pass


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _p(x):
    return "%.2f" % float(x)


def read_json(path, what, required=True):
    if not path or not os.path.exists(path):
        if required:
            raise RiskError("no %s at %s" % (what, path))
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as e:
        raise RiskError("%s is not valid JSON: %s" % (path, e))


def fingerprint(order):
    """Same function in trader-broker/ticket.py: the exact order that was checked."""
    core = {k: order[k] for k in ORDER_FIELDS if k in order and order[k] is not None}
    blob = json.dumps(core, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def contract(o):
    """A stable name for duplicates and holdings."""
    if str(o.get("instrument", "")).upper() == "OPT":
        return "%s %s %s %s" % (str(o.get("underlying", "")).upper(), o.get("expiry"),
                                _num(o.get("strike")), str(o.get("option_type", "")).upper())
    return "%s:%s" % (str(o.get("exchange", "NSE")).upper(), str(o.get("symbol", "")).upper())


def _num(x):
    v = _f(x)
    if v is None:
        return str(x)
    return str(int(v)) if v == int(v) else ("%.2f" % v)


def on_tick(x, tick=india.TICK):
    return abs(round(float(x) / tick) * tick - float(x)) < 1e-6


# ---------------------------------------------------------------- day state

def rec_day(rec):
    return str(rec.get("date") or str(rec.get("at", ""))[:10])


def today_records(state, today):
    return [r for r in (state or {}).get("orders", []) if rec_day(r) == today]


def realised_today(state, today):
    return round(sum(_f(r.get("realised_pnl")) or 0.0 for r in today_records(state, today)), 2)


def open_positions(portfolio):
    return [p for p in (portfolio or {}).get("positions", []) if (_f(p.get("qty")) or 0) != 0]


def window_check(now_ist, c, expiry_today):
    """Reasons an entry cannot be placed now. Empty when allowed."""
    status, why = india.market_status(now_ist)
    st = india.stamp(now_ist)
    if status != "open":
        return ["window: the market is %s (%s, %s)" % (status, why, st)]
    t = now_ist.time().replace(second=0, microsecond=0)
    before = india.parse_hhmm(c.get("no_entries_before"), "no_entries_before")
    after = india.parse_hhmm(c.get("no_entries_after"), "no_entries_after")
    if expiry_today:
        cut = india.parse_hhmm(c.get("expiry_day_no_entries_after"), "expiry_day_no_entries_after")
        if cut and (after is None or cut < after):
            after = cut
    if before and t < before:
        return ["window: no new entries before %s IST (it is %s)" % (before.strftime("%H:%M"), t.strftime("%H:%M"))]
    if after and t > after:
        return ["window: no new entries after %s IST%s (it is %s)"
                % (after.strftime("%H:%M"), " on expiry day" if expiry_today else "", t.strftime("%H:%M"))]
    return []


def day_check(day, today, underlying, c):
    """The morning brief's verdict for today, from trader/state/day.json:
    {"date": "YYYY-MM-DD", "status": "OK" | "GAP RULE" | "BLOCKED",
     "gap_checked": {"NIFTY": {"ok": true, "open": ..., "prev_close": ...}}}"""
    if not c.get("require_day_ok"):
        return [], []
    if not day or str(day.get("date")) != today:
        return ["day: no brief for %s in trader/state/day.json (the Market Analyst writes it)" % today], []
    status = str(day.get("status", "")).upper()
    if status.startswith("OK"):
        return [], []
    if status.startswith("BLOCKED"):
        return ["day: today's brief says BLOCKED (%s)" % (day.get("reason") or "event day")], []
    if status.startswith("GAP RULE"):
        g = (day.get("gap_checked") or {}).get(underlying or "")
        if not g:
            return ["day: GAP RULE day and the open gap for %s is not confirmed yet (check it with live "
                    "data after 09:15 and record it in day.json gap_checked)" % (underlying or "this index")], []
        if not g.get("ok"):
            return ["day: GAP RULE day and %s opened outside %s%% of its previous close"
                    % (underlying, c.get("gap_limit_pct"))], []
        return [], ["GAP RULE day: %s gap confirmed within %s%% (open %s, previous close %s)"
                    % (underlying, c.get("gap_limit_pct"), g.get("open"), g.get("prev_close"))]
    return ["day: unknown status %r in day.json" % day.get("status")], []


# ---------------------------------------------------------------- the check

def check(orders, cfg, portfolio=None, state=None, day=None, ban=None, today=None, now=None):
    """Pure function. Returns {"results": [...], "pass": n, "block": n, "warnings": [...]}.
    now: naive UTC (default: the real clock); its IST date is "today"."""
    c = dict(DEFAULTS)
    c.update(cfg or {})
    now_utc = now or india.now_utc()
    now_ist = india.to_ist(now_utc)
    today = today or now_ist.date().isoformat()
    top_warn = []
    if not c.get("paper", True):
        top_warn.append("LIVE mode (\"paper\": false): you place these orders by hand with real money")

    blocked = {str(b).upper() for b in c.get("blocked") or []}
    banned = {str(b).upper() for b in (c.get("ban_list") or [])} | {str(b).upper() for b in (ban or [])}
    allowed_u = {str(u).upper() for u in c.get("underlyings") or []}
    recs = today_records(state, today)
    placed = [r for r in recs if r.get("status") in ("placed", "filled")]
    entries_today, _seen_c = [], set()
    for r in placed:                      # a placed and a filled record of one trade count once
        if r.get("kind", "entry") == "entry" and r.get("contract") not in _seen_c:
            _seen_c.add(r.get("contract"))
            entries_today.append(r)
    realised = realised_today(state, today)
    risk_open = 0.0                       # max loss of today's entries that are not closed yet
    for cn in _seen_c:
        recs_c = [x for x in placed if x.get("contract") == cn]
        if not any(x.get("closed") for x in recs_c):
            risk_open += next((_f(x["max_loss"]) for x in recs_c if _f(x.get("max_loss")) is not None), 0.0)
    placed_keys = {(r.get("contract"), str(r.get("side", "")).upper()) for r in placed}
    holdings = {}
    for p in (portfolio or {}).get("positions", []):
        holdings[p.get("contract") or contract(p)] = holdings.get(p.get("contract") or contract(p), 0) + (_f(p.get("qty")) or 0)
    n_open = len(open_positions(portfolio))
    cash = _f((portfolio or {}).get("cash"))
    if cash is None:
        cash = float(c.get("capital_inr") or 0)

    seen, results = set(), []
    batch_entries, batch_risk = 0, 0.0

    for i, o in enumerate(orders, 1):
        reasons, warns, info, later = [], [], [], []
        exch = str(o.get("exchange", "")).upper()
        inst = str(o.get("instrument", "EQ")).upper()
        side = str(o.get("side", "")).upper()
        otype = str(o.get("order_type", "LIMIT")).upper()
        prod = str(o.get("product", "MIS")).upper()
        und = str(o.get("underlying", "")).upper()
        sym = str(o.get("symbol", "")).upper()
        plan = o.get("plan") if isinstance(o.get("plan"), dict) else {}
        quote = plan.get("quote") if isinstance(plan.get("quote"), dict) else {}
        key = contract(o)
        lot = int(_f(o.get("lot_size")) or 1)
        qty = _f(o.get("qty"))
        price = _f(o.get("price"))
        is_opt = inst == "OPT"

        # format
        if exch not in EXCHANGES:
            reasons.append("format: exchange must be one of %s, got %r" % (", ".join(sorted(EXCHANGES)), o.get("exchange")))
        if inst not in ("EQ", "OPT", "FUT"):
            reasons.append("format: instrument must be EQ, OPT or FUT, got %r" % o.get("instrument"))
        if is_opt:
            if not und or not o.get("expiry") or _f(o.get("strike")) is None or \
                    str(o.get("option_type", "")).upper() not in ("CE", "PE"):
                reasons.append("format: an option needs underlying, expiry, strike and option_type CE/PE")
        elif not sym:
            reasons.append("format: no symbol")
        if side not in ("BUY", "SELL"):
            reasons.append("format: side must be BUY or SELL, got %r" % o.get("side"))
        if otype not in ORDER_TYPES:
            reasons.append("format: unknown order_type %r" % o.get("order_type"))
        if prod not in PRODUCTS:
            reasons.append("format: unknown product %r (MIS, NRML or CNC)" % o.get("product"))
        if qty is None or qty <= 0 or qty != int(qty):
            reasons.append("format: qty must be a positive whole number, got %r" % o.get("qty"))
        elif inst in ("OPT", "FUT") and int(qty) % lot:
            reasons.append("format: qty %d is not a whole number of lots (lot size %d)" % (qty, lot))
        if otype in ("LIMIT", "SL") and (price is None or price <= 0):
            reasons.append("format: a %s order needs a price" % otype)
        for k in ("price", "trigger_price", "stop", "target", "t2"):
            v = _f(o.get(k))
            if v is not None and not on_tick(v):
                reasons.append("format: %s %s is not on the %.2f tick" % (k, o.get(k), india.TICK))

        # asset
        if is_opt and not c.get("allow_options"):
            reasons.append("asset: options are off (\"allow_options\": false)")
        if inst == "FUT" and not c.get("allow_futures"):
            reasons.append("asset: futures are off (\"allow_futures\": false)")
        if is_opt and und in india.INDICES and allowed_u and und not in allowed_u:
            reasons.append("asset: %s is not in your underlyings (%s)" % (und, ", ".join(sorted(allowed_u))))

        held = holdings.get(key, 0)
        exiting = side == "SELL" and held > 0 and qty is not None and qty <= held + EPS
        kind = "exit" if exiting else "entry"
        if side == "SELL" and kind == "entry":
            if is_opt and c.get("long_options_only"):
                reasons.append("asset: selling an option to open; long options only (\"long_options_only\": true)")
            elif not c.get("allow_short") and not is_opt:
                reasons.append("short: selling %s you do not hold; short selling is off" % key)

        if kind == "entry" and c.get("limit_only") and otype != "LIMIT":
            later.append("format: entries are LIMIT orders only (\"limit_only\": true), got %s" % otype)

        # lists
        name = und if is_opt else sym
        if name in blocked or key.upper() in blocked:
            later.append("blocked: %s is on your blocked list" % name)
        if name in banned and name not in india.INDICES:
            later.append("ban: %s is in the NSE F&O ban period today: no new positions" % name)

        # day status
        if kind == "entry":
            r_day, w_day = day_check(day, today, und if is_opt else None, c)
            later.extend(r_day)
            warns.extend(w_day)

        # price, value
        entry = price if price else _f(plan.get("entry"))
        value = qty * entry if (qty and entry) else None
        if kind == "entry" and value is not None:
            if c.get("max_order_inr") and value > float(c["max_order_inr"]) + EPS:
                later.append("size: %s is over your %s max order" % (india.inr(value), india.inr(c["max_order_inr"])))
            if value < float(c.get("min_order_inr") or 0) - EPS:
                later.append("size: %s is under your %s minimum" % (india.inr(value), india.inr(c["min_order_inr"])))
            buffer_inr = float(c.get("capital_inr") or cash) * float(c.get("cash_buffer_pct") or 0) / 100
            if side == "BUY" and cash - value < buffer_inr - EPS:
                later.append("cash: needs %s, leaves %s, under your %s buffer"
                             % (india.inr(value), india.inr(max(cash - value, 0)), india.inr(buffer_inr)))

        # liquidity and freshness (options, when a quote is attached)
        if kind == "entry" and is_opt:
            bid, ask = _f(quote.get("bid")), _f(quote.get("ask"))
            if bid and ask and ask >= bid:
                mid = (bid + ask) / 2
                spread = 100 * (ask - bid) / mid if mid else 999
                if spread > float(c["max_spread_pct"]) + 1e-9:
                    later.append("liquidity: spread %.2f%% of mid (bid %s, ask %s) is over %s%%"
                                 % (spread, _p(bid), _p(ask), _num(c["max_spread_pct"])))
                info.append("quote bid %s / ask %s, spread %.2f%%" % (_p(bid), _p(ask), spread))
                for qk in ("bid_qty", "ask_qty"):
                    qv = _f(quote.get(qk))
                    if qv is not None and qv < lot:
                        later.append("liquidity: %s %d is under one lot (%d)" % (qk, qv, lot))
            elif c.get("require_live_quote"):
                later.append("liquidity: no bid/ask in the plan's quote")
            if entry is not None:
                if entry < float(c["min_premium"]) - EPS or entry > float(c["max_premium"]) + EPS:
                    later.append("liquidity: premium %s is outside %s to %s"
                                 % (_p(entry), _num(c["min_premium"]), _num(c["max_premium"])))
            if c.get("require_live_quote"):
                if not quote.get("live"):
                    later.append("freshness: NO PLAN: no live data (quote not live)")
                else:
                    age = _f(quote.get("age_s"))
                    if age is None or age > float(c["fresh_seconds"]):
                        later.append("freshness: NO PLAN: no live data (quote %ss old, limit %ss)"
                                     % (_num(age) if age is not None else "?", _num(c["fresh_seconds"])))
            spot = _f(plan.get("spot"))
            strike = _f(o.get("strike"))
            if spot and strike is not None and und:
                try:
                    step = india.strike_step(und, c)
                    atm = india.atm_strike(spot, step)
                    off = (strike - atm) / step
                    band = int(c.get("strike_band", 1))
                    if abs(off) > band + 1e-9:
                        later.append("strike: %s is %d strikes from ATM %s (spot %s); allowed %d"
                                     % (_num(strike), abs(round(off)), _num(atm), _p(spot), band))
                except india.IndiaError as e:
                    warns.append(str(e))
            elif und:
                warns.append("strike: no spot in the plan, ATM band not checked")

        # stop, targets, loss
        max_loss = rr1 = rr2 = None
        stop, t1, t2 = _f(o.get("stop")) or _f(plan.get("stop")), _f(o.get("target")) or _f(plan.get("t1")), \
            _f(o.get("t2")) or _f(plan.get("t2"))
        expiry_today = is_opt and str(o.get("expiry")) == today
        if kind == "entry" and side == "BUY":
            if not stop:
                if c.get("require_stop", True):
                    later.append("stop: no stop. Every entry needs one (\"require_stop\": true)")
            elif entry:
                if stop >= entry - EPS:
                    later.append("stop: the stop %s must be below the entry %s" % (_p(stop), _p(entry)))
                else:
                    r_unit = entry - stop
                    pct = 100 * r_unit / entry
                    if is_opt and (pct < float(c["stop_pct_min"]) - 0.01 or pct > float(c["stop_pct_max"]) + 0.01):
                        later.append("stop: %s is %.1f%% below the premium %s; the band is %s%% to %s%%"
                                     % (_p(stop), pct, _p(entry), _num(c["stop_pct_min"]), _num(c["stop_pct_max"])))
                    units = qty or 0
                    max_loss = round(units * r_unit, 2)
                    cap = _f(c.get("max_loss_per_trade_inr"))
                    if cap and max_loss > cap + EPS:
                        later.append("loss: %d x %s risk a unit = %s at the stop, over your %s per trade"
                                     % (units, _p(r_unit), india.inr(max_loss), india.inr(cap)))
                    if expiry_today and c.get("expiry_day_half_size") and cap:
                        full = india.lots_for_risk(cap, lot, entry, stop)
                        half = full // 2
                        lots = int(units // lot) if lot else 0
                        if lots > half:
                            later.append("expiry: %s expires today, half size: at most %d lots (full size %d), got %d"
                                         % (und, half, full, lots))
                    if t1:
                        rr1 = round((t1 - entry) / r_unit, 2)
                        if rr1 < float(c["min_t1_r"]) - 1e-9:
                            later.append("targets: T1 %s is %.2fR, under %sR" % (_p(t1), rr1, _num(c["min_t1_r"])))
                    else:
                        later.append("targets: no T1")
                    if is_opt:
                        if t2:
                            rr2 = round((t2 - entry) / r_unit, 2)
                            if rr2 < float(c["min_t2_r"]) - 1e-9:
                                later.append("targets: T2 %s is %.2fR, under %sR" % (_p(t2), rr2, _num(c["min_t2_r"])))
                        else:
                            later.append("targets: no T2")
                    info.append("entry %s, stop %s (%.1f%%), T1 %s, T2 %s: risk %s a unit"
                                % (_p(entry), _p(stop), pct, _p(t1) if t1 else "-", _p(t2) if t2 else "-", _p(r_unit)))
                    info.append("max loss %s (limit %s), T1 %sR, T2 %sR"
                                % (india.inr(max_loss), india.inr(cap) if cap else "none",
                                   rr1 if rr1 is not None else "-", rr2 if rr2 is not None else "-"))

        # day limits
        if kind == "entry":
            daily = _f(c.get("max_daily_loss_inr"))
            lock = _f(c.get("day_profit_lock_inr"))
            if daily and realised <= -daily + EPS:
                later.append("daily loss: realised %s today reached the %s day stop" % (india.inr(realised), india.inr(daily)))
            elif daily and max_loss is not None and (-min(realised, 0) + risk_open + batch_risk + max_loss) > daily + EPS:
                later.append("daily loss: realised %s, open risk %s plus %s for this one is over the %s day stop"
                             % (india.inr(realised), india.inr(risk_open + batch_risk), india.inr(max_loss), india.inr(daily)))
            if lock and realised >= lock - EPS:
                later.append("profit lock: realised %s today reached the %s lock" % (india.inr(realised), india.inr(lock)))
            cap_t = int(c.get("max_trades_per_day") or 0)
            if cap_t and len(entries_today) + batch_entries >= cap_t:
                later.append("trades: %d entries today plus %d earlier in this batch; your limit is %d"
                             % (len(entries_today), batch_entries, cap_t))
            cap_p = int(c.get("max_open_positions") or 0)
            if cap_p and n_open + batch_entries >= cap_p:
                later.append("positions: %d open plus %d earlier in this batch; your limit is %d"
                             % (n_open, batch_entries, cap_p))
            later.extend(window_check(now_ist, c, expiry_today))
            info.append("today before this: %d of %s trades, realised %s, open risk %s"
                        % (len(entries_today) + batch_entries, cap_t or "unlimited", india.inr(realised),
                           india.inr(risk_open + batch_risk)))

        # duplicates and order count
        dkey = (key, side)
        if dkey in seen:
            later.append("duplicate: a second %s %s in this batch" % (side, key))
        if dkey in placed_keys:
            later.append("duplicate: a %s %s was already placed today" % (side, key))
        passed = sum(1 for r in results if r["verdict"] == "PASS")
        cap_n = int(c.get("max_orders_per_day") or 0)
        if cap_n and len(placed) + passed >= cap_n:
            later.append("daily limit: %d orders today plus %d passed in this batch; your limit is %d"
                         % (len(placed), passed, cap_n))
        seen.add(dkey)

        if kind == "entry":
            reasons.extend(later)
        else:
            warns.extend("exit, not blocked: " + x for x in later)
        verdict = "BLOCK" if reasons else "PASS"
        if verdict == "PASS" and kind == "entry":
            batch_entries += 1
            batch_risk += max_loss or 0.0
            if value:
                cash -= value
        results.append({
            "index": i, "contract": key, "side": side, "kind": kind, "qty": qty,
            "lots": int(qty // lot) if qty and lot else None, "lot_size": lot,
            "entry": entry, "stop": stop, "t1": t1, "t2": t2, "max_loss": max_loss,
            "t1_r": rr1, "t2_r": rr2, "value_inr": round(value, 2) if value else None,
            "fingerprint": fingerprint(o), "verdict": verdict,
            "reasons": reasons, "warnings": warns, "info": info,
        })

    return {
        "date": today, "now_ist": now_ist.strftime("%Y-%m-%d %H:%M"), "paper": bool(c.get("paper", True)),
        "results": results, "pass": sum(1 for r in results if r["verdict"] == "PASS"),
        "block": sum(1 for r in results if r["verdict"] == "BLOCK"), "warnings": top_warn,
        "today": {"orders": len(placed), "entries": len(entries_today), "realised_inr": realised,
                  "open_risk_inr": round(risk_open, 2), "open_positions": n_open},
    }


def report(res):
    lines = ["WARNING: " + w for w in res["warnings"]]
    if lines:
        lines.append("")
    for r in res["results"]:
        lines.append("%-5s #%d %s %s, %s lots x %s, %s" % (r["verdict"], r["index"], r["side"], r["contract"],
                                                         r["lots"], r["lot_size"], r["kind"]))
        lines += ["          " + x for x in r["info"]]
        lines += ["        - " + x for x in r["reasons"]]
        lines += ["        ~ " + x for x in r["warnings"]]
    lines.append("")
    lines.append("%d passed, %d blocked at %s IST (%s)." % (res["pass"], res["block"], res["now_ist"],
                                                           "paper" if res["paper"] else "LIVE"))
    if res["block"]:
        lines.append("Blocked orders are not shown as tickets. Fix the plan or skip the trade.")
    else:
        lines.append("Every order passed. trader-broker still asks you yes or no for each ticket.")
    lines.append("Education and tooling, not financial advice.")
    return "\n".join(lines)


def load_ban(path):
    doc = read_json(path, "F&O ban list", required=False)
    if isinstance(doc, dict):
        return doc.get("symbols") or []
    return doc or []


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check proposed orders against your limits (trader-risk, India).")
    ap.add_argument("--orders", default="trader/orders.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--state", default="trader/state/broker.json")
    ap.add_argument("--day", default="trader/state/day.json", help="today's brief status")
    ap.add_argument("--ban", default="trader/state/fo_ban.json", help="NSE F&O ban list")
    ap.add_argument("--now", help="pretend it is this IST time, e.g. \"2026-12-28 10:15\"")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today in IST)")
    ap.add_argument("--out", default="trader/state/risk.json")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        now = india.parse_now(a.now)
        if a.today and not re.match(r"^\d{4}-\d{2}-\d{2}$", a.today):
            raise RiskError("--today wants a date like 2026-12-28")
        doc = read_json(a.orders, "orders file (run trader-budget first)")
        orders = doc.get("orders", doc) if isinstance(doc, dict) else doc
        if not isinstance(orders, list) or not orders:
            raise RiskError("no orders in %s" % a.orders)
        res = check(orders, read_json(a.config, "config", required=False) or {},
                    read_json(a.portfolio, "portfolio", required=False),
                    read_json(a.state, "broker state", required=False),
                    read_json(a.day, "day status", required=False), load_ban(a.ban), a.today, now)
        if not a.no_write:
            d = os.path.dirname(a.out)
            if d:
                os.makedirs(d, exist_ok=True)
            rec = dict(res, checked_at=india.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"), orders_file=a.orders)
            with open(a.out + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(rec, fh, indent=2)
                fh.write("\n")
            os.replace(a.out + ".tmp", a.out)
    except (RiskError, india.IndiaError) as e:
        print("check.py: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2) if a.json else report(res))
    return 1 if res["block"] else 0


if __name__ == "__main__":
    sys.exit(main())
