#!/usr/bin/env python3
"""Manual order tickets and the decision log for trader-broker, India edition.
Standard library only. NO broker calls: this tool never sends an order anywhere.

You place every order yourself, by hand, in your broker's app (Kotak Neo,
Dhan, Zerodha, ...), as a LIMIT order. This tool does the work around that:

  show      renders each proposed order as a ticket you can copy into the app:
            exchange, contract, BUY/SELL, lots and quantity, LIMIT price, the
            stop and targets to set after the fill, and the max loss in rupees.
            A ticket is READY only if trader-risk passed THIS exact order today.
  approve   records your explicit yes for ONE ticket, word for word. Refuses
            "yes to all", "ok", "sure", a yes that names another contract or
            number, and any ticket that is not READY.
  decline   records a no.
  placed    records that you placed it in your app (optional order id).
  fill      records a fill in trader/portfolio.json; an exit fill also logs
            the realised P&L (net of estimated costs) for the day limits.
  flatten   builds an exit ticket (SELL LIMIT) for an open position by flat_by.
  log       prints today's decisions.

    python3 ticket.py show
    python3 ticket.py approve --index 1 --reply "yes"
    python3 ticket.py placed --index 1 --order-id 2412280001234
    python3 ticket.py fill --index 1 --qty 75 --price 100.50
    python3 ticket.py flatten --contract "NIFTY 2026-12-29 26000 CE" --price 128.40
    python3 ticket.py fill --contract "NIFTY 2026-12-29 26000 CE" --side SELL --qty 75 --price 128.40
    python3 ticket.py log

Everything is appended to trader/state/broker.json. Dates are IST dates.
"""

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import india  # noqa: E402

ORDER_FIELDS = ("exchange", "segment", "instrument", "symbol", "underlying", "expiry", "strike",
                "option_type", "side", "product", "order_type", "qty", "lots", "lot_size",
                "price", "trigger_price", "stop", "target", "t2", "validity")
YES_WORDS = ("yes", "y", "haan", "ha")
BATCH_WORDS = {"all", "every", "everything", "rest", "remaining", "them", "both", "batch", "each", "sab", "sabhi"}
DOUBT_WORDS = {"no", "not", "dont", "don't", "wait", "cancel", "stop", "but", "maybe", "later",
               "hold", "unless", "if", "nahi", "ruko", "agar", "shayad"}


class TicketError(Exception):
    pass


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _num(x):
    v = float(x)
    return str(int(v)) if v == int(v) else ("%.2f" % v)


def read_json(path, what, required=True):
    if not path or not os.path.exists(path):
        if required:
            raise TicketError("no %s at %s" % (what, path))
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(path + ".tmp", path)


def fingerprint(order):
    """Same function in trader-risk/check.py."""
    core = {k: order[k] for k in ORDER_FIELDS if k in order and order[k] is not None}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


def contract(o):
    if str(o.get("instrument", "")).upper() == "OPT":
        return "%s %s %s %s" % (str(o.get("underlying", "")).upper(), o.get("expiry"),
                                _num(o.get("strike")), str(o.get("option_type", "")).upper())
    return "%s:%s" % (str(o.get("exchange", "NSE")).upper(), str(o.get("symbol", "")).upper())


def human(o):
    if str(o.get("instrument", "")).upper() == "OPT":
        return india.option_name(str(o["underlying"]).upper(), o["expiry"], o["strike"], str(o["option_type"]).upper())
    return contract(o)


def lots_of(o):
    lot = int(_f(o.get("lot_size")) or 1)
    return int((_f(o.get("qty")) or 0) // lot), lot


def max_loss(o):
    price, stop, qty = _f(o.get("price")), _f(o.get("stop")), _f(o.get("qty"))
    if str(o.get("side", "")).upper() == "BUY" and price and stop and qty and stop < price:
        return round(qty * (price - stop), 2)
    return None


def plain(o):
    lots, lot = lots_of(o)
    size = ("%d lot%s (%d qty)" % (lots, "" if lots == 1 else "s", int(_f(o["qty"])))) if lot > 1 \
        else "%d shares" % int(_f(o["qty"]))
    return "%s %s %s LIMIT %s" % (str(o.get("side", "")).upper(), size, human(o), "%.2f" % float(o.get("price") or 0))


def numbers_in(o):
    out = []
    for k in ("qty", "price", "stop", "target", "t2", "strike"):
        if _f(o.get(k)) is not None:
            out.append(float(o[k]))
    lots, _ = lots_of(o)
    out.append(float(lots))
    ml = max_loss(o)
    if ml is not None:
        out.append(ml)
    return out


def parse_yes(reply, order, others=()):
    """Is this reply an explicit yes for THIS one ticket? Returns (ok, why)."""
    raw = (reply or "").strip()
    if not raw:
        return False, "the reply is empty"
    if "?" in raw:
        return False, "the reply is a question, not a yes"
    words = re.findall(r"[a-z']+", raw.lower())
    if not words or words[0] not in YES_WORDS:
        return False, "only a reply that starts with \"yes\" (or haan) counts, not ok, sure, go, kar do"
    if BATCH_WORDS & set(words):
        return False, "a yes covers one ticket at a time, not a batch"
    if DOUBT_WORDS & set(words[1:]):
        return False, "the reply has a condition or a doubt in it; ask again"
    me = {str(order.get(k, "")).upper() for k in ("underlying", "symbol", "option_type")} - {""}
    named = set(re.findall(r"[A-Z][A-Z&]{1,19}", raw.upper())) & ({str(x).upper() for x in others} - me)
    if named:
        return False, "the reply names %s, but this ticket is %s" % (", ".join(sorted(named)), human(order))
    nums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", raw)]
    if nums:
        want = numbers_in(order)
        if not any(abs(n - w) < 0.005 for n in nums for w in want):
            return False, "the reply says %s, but this ticket is %s" % (", ".join(_num(n) for n in nums), plain(order))
    return True, "explicit yes for %s" % plain(order)


# ---------------------------------------------------------------- state

def rec_day(rec):
    return str(rec.get("date") or str(rec.get("at", ""))[:10])


def load_state(path):
    return read_json(path, "broker state", required=False) or {"orders": []}


def latest(state, fp, today):
    found = None
    for rec in state.get("orders", []):
        if rec.get("fingerprint") == fp and rec_day(rec) == today:
            found = rec
    return found


def risk_verdict(risk, fp, today):
    if not risk:
        return None, "trader-risk has not checked these orders (run check.py)"
    if risk.get("date") != today:
        return None, "the risk check is from %s, not today; run check.py again" % risk.get("date")
    for r in risk.get("results", []):
        if r.get("fingerprint") == fp:
            return r, None
    return None, "this exact order was not in the last risk check; run check.py again"


def status_of(order, risk, state, today):
    fp = fingerprint(order)
    rv, why = risk_verdict(risk, fp, today)
    if rv is None:
        return False, "NOT READY: " + why, None
    if rv.get("verdict") != "PASS":
        return False, "BLOCKED by trader-risk: " + "; ".join(rv.get("reasons", [])), rv
    rec = latest(state, fp, today)
    if rec:
        if rec.get("status") == "approved":
            return False, "APPROVED by you at %s: place it in your app, then ticket.py placed" % rec.get("at"), rv
        return False, "DONE: %s at %s" % (rec.get("status"), rec.get("at")), rv
    return True, "READY: trader-risk PASS, waiting for your yes", rv


def render(order, idx, total, cfg, risk, state, today):
    ready, label, rv = status_of(order, risk, state, today)
    mode = "PAPER (do not place, or place in a paper account)" if cfg.get("paper", True) else "LIVE, REAL MONEY"
    lots, lot = lots_of(order)
    lines = ["TICKET %d of %d, %s" % (idx, total, mode),
             "  Exchange    %s" % order.get("exchange"),
             "  Contract    %s" % human(order),
             "  Side        %s" % str(order.get("side")).upper(),
             "  Quantity    %s" % (("%d lots x %d = %d" % (lots, lot, int(_f(order["qty"])))) if lot > 1
                                   else "%d shares" % int(_f(order["qty"]))),
             "  Order type  LIMIT %.2f, %s, %s" % (float(order.get("price") or 0), order.get("product", "MIS"),
                                                  order.get("validity", "DAY"))]
    if order.get("stop") is not None:
        lines.append("  After fill  stop %.2f%s%s" % (float(order["stop"]),
                     (", T1 %.2f" % float(order["target"])) if order.get("target") else "",
                     (", T2 %.2f" % float(order["t2"])) if order.get("t2") else ""))
    ml = max_loss(order)
    if ml is not None:
        lines.append("  Max loss    %s at the stop" % india.inr(ml))
    plan = order.get("plan") or {}
    if plan.get("valid_until"):
        lines.append("  Valid until %s (cancel if not filled)" % plan["valid_until"])
    if plan.get("rationale"):
        lines.append("  Why         %s" % plan["rationale"])
    if plan.get("invalidation"):
        lines.append("  Invalid if  %s" % plan["invalidation"])
    lines.append("  " + label)
    for w in (rv or {}).get("warnings", []):
        lines.append("  note: " + w)
    if ready:
        lines.append("  Reply \"yes\" for this one ticket, or \"no\" to skip it.")
        lines.append("  Nothing is sent by Claude: you enter it in your broker app yourself.")
    return "\n".join(lines), ready


# ---------------------------------------------------------------- fills

def apply_fill(portfolio_path, cfg, key, side, qty, price, lot_size, date):
    """Update trader/portfolio.json. Returns (portfolio, realised_pnl or None)."""
    pf = read_json(portfolio_path, "portfolio", required=False)
    if pf is None:
        pf = {"cash": float(cfg.get("capital_inr", 0) or 0), "positions": []}
    qty, price = float(qty), float(price)
    if qty <= 0 or price <= 0:
        raise TicketError("a fill needs a positive qty and price")
    pos = next((p for p in pf.setdefault("positions", []) if p.get("contract") == key), None)
    lots = max(int(qty // max(int(lot_size), 1)), 1)
    if side == "BUY":
        if pos is None:
            pos = {"contract": key, "qty": 0.0, "avg": 0.0, "lot_size": int(lot_size), "opened": date}
            pf["positions"].append(pos)
        total = float(pos["qty"]) + qty
        pos["avg"] = round((float(pos["qty"]) * float(pos["avg"]) + qty * price) / total, 4)
        pos["qty"] = total
        pf["cash"] = round(float(pf.get("cash", 0)) - qty * price, 2)
        realised = None
    else:
        if pos is None or float(pos["qty"]) + 1e-9 < qty:
            raise TicketError("cannot record selling %s %s: the portfolio holds %s"
                              % (_num(qty), key, _num(pos["qty"]) if pos else 0))
        option = " " in key
        costs = india.round_trip_costs(qty * float(pos["avg"]), qty * price, lots, option, cfg)
        realised = round(qty * (price - float(pos["avg"])) - costs, 2)
        pos["qty"] = float(pos["qty"]) - qty
        pf["cash"] = round(float(pf.get("cash", 0)) + qty * price, 2)
        if pos["qty"] <= 1e-9:
            pf["positions"].remove(pos)
    write_json(portfolio_path, pf)
    return pf, realised


def log(state_path, rec):
    state = load_state(state_path)
    state.setdefault("orders", []).append(rec)
    write_json(state_path, state)


# ---------------------------------------------------------------- commands

def _clock(a):
    now = india.parse_now(getattr(a, "now", None))
    today = getattr(a, "today", None) or india.to_ist(now).date().isoformat()
    return now, today, india.to_ist(now).isoformat(timespec="seconds")


def _load(a):
    doc = read_json(a.orders, "orders file (run trader-budget first)")
    orders = doc.get("orders", doc) if isinstance(doc, dict) else doc
    if not isinstance(orders, list) or not orders:
        raise TicketError("no orders in %s" % a.orders)
    return orders, read_json(a.config, "config", required=False) or {}, \
        read_json(a.risk, "risk check", required=False), load_state(a.state)


def _pick(orders, index):
    if index is None or not 1 <= index <= len(orders):
        raise TicketError("say which ticket: --index 1..%d" % len(orders))
    return orders[index - 1]


def _names(orders):
    out = set()
    for o in orders:
        for k in ("underlying", "symbol"):
            if o.get(k):
                out.add(str(o[k]).upper())
    return out


def cmd_show(a):
    orders, cfg, risk, state = _load(a)
    _, today, _ = _clock(a)
    picks = [(a.index, _pick(orders, a.index))] if a.index else list(enumerate(orders, 1))
    any_ready, blocks = False, []
    for i, o in picks:
        text, ready = render(o, i, len(orders), cfg, risk, state, today)
        blocks.append(text)
        any_ready = any_ready or ready
    print("\n\n".join(blocks))
    print("\nOne ticket at a time: a yes covers one ticket, never the batch. Education and tooling, "
          "not financial advice.")
    return 0 if any_ready else 1


def cmd_approve(a):
    orders, cfg, risk, state = _load(a)
    _, today, at = _clock(a)
    order = _pick(orders, a.index)
    ready, label, rv = status_of(order, risk, state, today)
    if not ready:
        raise TicketError("ticket %d is not ready: %s" % (a.index, label))
    ok, why = parse_yes(a.reply, order, _names(orders))
    if not ok:
        print("Not recorded: %s. Ask the user again with ticket %d." % (why, a.index))
        return 1
    log(a.state, {"at": at, "date": today, "index": a.index, "fingerprint": fingerprint(order),
                  "contract": contract(order), "side": str(order.get("side")).upper(), "qty": order.get("qty"),
                  "lot_size": order.get("lot_size"), "kind": (rv or {}).get("kind", "entry"),
                  "max_loss": max_loss(order), "plain": plain(order), "status": "approved", "reply": a.reply,
                  "paper": bool(cfg.get("paper", True))})
    print("Recorded your yes for ticket %d: %s." % (a.index, plain(order)))
    print("Place it yourself in your broker app as a LIMIT order, then: ticket.py placed --index %d" % a.index)
    return 0


def cmd_decline(a):
    orders, cfg, risk, state = _load(a)
    _, today, at = _clock(a)
    order = _pick(orders, a.index)
    log(a.state, {"at": at, "date": today, "index": a.index, "fingerprint": fingerprint(order),
                  "contract": contract(order), "side": str(order.get("side")).upper(), "plain": plain(order),
                  "status": "declined", "reply": a.reply or "no"})
    print("Recorded: no to ticket %d (%s). Nothing to place." % (a.index, plain(order)))
    return 0


def cmd_placed(a):
    orders, cfg, risk, state = _load(a)
    _, today, at = _clock(a)
    order = _pick(orders, a.index)
    fp = fingerprint(order)
    rec = latest(state, fp, today)
    if not rec or rec.get("status") != "approved":
        raise TicketError("ticket %d has no yes recorded today" % a.index)
    new = {k: rec[k] for k in ("index", "contract", "side", "qty", "lot_size", "kind", "max_loss", "plain") if k in rec}
    new.update({"at": at, "date": today, "fingerprint": fp, "status": "placed"})
    if a.order_id:
        new["broker_order_id"] = a.order_id
    log(a.state, new)
    print("Recorded ticket %d as placed. When it fills: ticket.py fill --index %d --qty Q --price P" % (a.index, a.index))
    return 0


def cmd_fill(a):
    cfg = read_json(a.config, "config", required=False) or {}
    _, today, at = _clock(a)
    if a.index:
        orders, _, _, _ = _load(a)
        o = _pick(orders, a.index)
        key, side, lot = contract(o), str(o.get("side")).upper(), int(_f(o.get("lot_size")) or 1)
    else:
        if not a.contract or not a.side:
            raise TicketError("give --index, or --contract and --side")
        key, side, lot = a.contract, a.side.upper(), int(a.lot_size or 1)
        if " " in key and not a.lot_size:
            pf = read_json(a.portfolio, "portfolio", required=False) or {}
            lot = next((int(p.get("lot_size", 1)) for p in pf.get("positions", []) if p.get("contract") == key), 1)
    pf, realised = apply_fill(a.portfolio, cfg, key, side, a.qty, a.price, lot, today)
    rec = {"at": at, "date": today, "status": "filled", "contract": key, "side": side, "qty": float(a.qty),
           "price": float(a.price), "kind": "entry" if side == "BUY" else "exit"}
    if realised is not None:
        rec["realised_pnl"] = realised
        st = load_state(a.state)
        for r in st.get("orders", []):
            if r.get("contract") == key and r.get("kind") == "entry" and rec_day(r) == today:
                r["closed"] = True
        write_json(a.state, st)
    log(a.state, rec)
    print("Recorded %s %s %s at %.2f. Cash %s.%s" % (side, _num(a.qty), key, float(a.price), india.inr(pf["cash"]),
          (" Realised %s after est. costs." % india.inr(realised)) if realised is not None else ""))
    return 0


def cmd_flatten(a):
    cfg = read_json(a.config, "config", required=False) or {}
    pf = read_json(a.portfolio, "portfolio", required=False) or {}
    pos = next((p for p in pf.get("positions", []) if p.get("contract") == a.contract), None)
    if not pos:
        raise TicketError("no open position %r in %s" % (a.contract, a.portfolio))
    if a.price is None:
        raise TicketError("--price: the LIMIT price to exit at (current bid or a tick under it)")
    parts = a.contract.split()
    if len(parts) == 4:
        und, exp, strike, side = parts
        order = {"exchange": "BFO" if und == "SENSEX" else "NFO", "instrument": "OPT", "underlying": und,
                 "expiry": exp, "strike": float(strike), "option_type": side, "lot_size": int(pos.get("lot_size", 1))}
    else:
        exch, sym = a.contract.split(":")
        order = {"exchange": exch, "instrument": "EQ", "symbol": sym, "lot_size": 1}
    order.update({"side": "SELL", "product": "MIS", "order_type": "LIMIT", "validity": "DAY",
                  "qty": int(pos["qty"]), "price": india.tick_floor(a.price),
                  "plan": {"rationale": "exit by %s IST (flat_by)" % cfg.get("flat_by", "15:15")}})
    write_json(a.orders, {"created_by": "trader-broker", "status": "proposed", "orders": [order]})
    print("Flatten ticket written to %s: %s." % (a.orders, plain(order)))
    print("Next: trader-risk check.py (an exit is never blocked by day limits), then ticket.py show and a yes.")
    return 0


def cmd_log(a):
    state = load_state(a.state)
    _, today, _ = _clock(a)
    rows = [r for r in state.get("orders", []) if a.all or rec_day(r) == today]
    if not rows:
        print("No decisions recorded%s." % ("" if a.all else " today"))
        return 1
    for r in rows:
        extra = (" pnl %s" % india.inr(r["realised_pnl"])) if r.get("realised_pnl") is not None else ""
        oid = (" id " + str(r["broker_order_id"])) if r.get("broker_order_id") else ""
        print("%s  %-9s %s%s%s" % (r.get("at"), r.get("status"), r.get("plain") or "%s %s %s @ %s" % (
            r.get("side"), _num(r.get("qty") or 0), r.get("contract"), r.get("price")), extra, oid))
    realised = sum(_f(r.get("realised_pnl")) or 0 for r in rows)
    print("Realised %s%s." % (india.inr(realised), "" if a.all else " today"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manual order tickets and your yes (trader-broker, India). "
                                             "Never sends orders.")
    sub = ap.add_subparsers(dest="cmd")

    def common(p, orders=True):
        p.add_argument("--now", help="IST time, e.g. \"2026-12-28 10:15\"")
        p.add_argument("--today", help="YYYY-MM-DD (default: today in IST)")
        p.add_argument("--config", default="trader/config.json")
        p.add_argument("--state", default="trader/state/broker.json")
        p.add_argument("--portfolio", default="trader/portfolio.json")
        if orders:
            p.add_argument("--orders", default="trader/orders.json")
            p.add_argument("--risk", default="trader/state/risk.json")

    p = sub.add_parser("show")
    common(p)
    p.add_argument("--index", type=int)
    p = sub.add_parser("approve")
    common(p)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--reply", required=True, help="the user's reply, word for word")
    p = sub.add_parser("decline")
    common(p)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--reply")
    p = sub.add_parser("placed")
    common(p)
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--order-id")
    p = sub.add_parser("fill")
    common(p)
    p.add_argument("--index", type=int)
    p.add_argument("--contract")
    p.add_argument("--side", choices=["BUY", "SELL", "buy", "sell"])
    p.add_argument("--lot-size", type=int)
    p.add_argument("--qty", type=float, required=True)
    p.add_argument("--price", type=float, required=True)
    p = sub.add_parser("flatten")
    common(p)
    p.add_argument("--contract", required=True, help="e.g. \"NIFTY 2026-12-29 26000 CE\" or NSE:RELIANCE")
    p.add_argument("--price", type=float)
    p = sub.add_parser("log")
    common(p, orders=False)
    p.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    cmds = {"show": cmd_show, "approve": cmd_approve, "decline": cmd_decline, "placed": cmd_placed,
            "fill": cmd_fill, "flatten": cmd_flatten, "log": cmd_log}
    if a.cmd not in cmds:
        ap.print_help()
        return 2
    try:
        return cmds[a.cmd](a)
    except (TicketError, india.IndiaError) as e:
        print("ticket.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
