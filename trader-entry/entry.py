#!/usr/bin/env python3
"""Entry timing for trader-entry, India edition. Standard library only.

Watches the underlying bar by bar and says when a setup triggers. It never
places an order; the signal goes to trader-exit.

  orb    opening range = the first 15 minutes (09:15, 09:20, 09:25 five-minute
         bars). Long trigger: the first COMPLETED bar that closes above the
         range high. Short trigger (indices only, for a PE): the first
         completed bar that closes below the range low. A wick does not count.
  level  the first completed bar that closes above --level (or below, with
         --short).

  waiting    no trigger yet (with the distance to it)
  triggered  with the bar's close time (IST) and close
  expired    past no_entries_after (14:45; 14:00 on the index's expiry day)

    python3 entry.py check NIFTY                     # both directions for an index
    python3 entry.py check NSE:RELIANCE              # long only for a stock
    python3 entry.py check NIFTY --setup level --level 26050
    python3 entry.py check BANKNIFTY --source dhan   # live bars (DHAN_* env vars)
    python3 entry.py watch NIFTY --every 60          # poll until triggered or expired
    python3 entry.py check NIFTY --file bars.json --now "2026-12-28 10:20"

Writes trader/entry.json (unless --no-write).
"""

import argparse
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

DEFAULTS = {"no_entries_before": "09:30", "no_entries_after": "14:45", "expiry_day_no_entries_after": "14:00",
            "or_minutes": 15, "data_provider": "yahoo"}


class EntryError(Exception):
    pass


def session_bars(bars, day):
    o, c = india.session_bounds(day)
    return [b for b in bars if o <= b["t"] < c]


def completed(bars, now_ist, minutes):
    """Bars whose close time (start + minutes) is at or before now."""
    return [b for b in bars if b["t"] + datetime.timedelta(minutes=minutes) <= now_ist]


def evaluate(bars, now_ist, setup="orb", level=None, short=None, interval=5, or_minutes=15, cutoff=None, is_index=True):
    """Pure rule. bars: today's session bars (IST). Returns a dict with status."""
    done = completed(bars, now_ist, interval)
    out = {"setup": setup, "bars_seen": len(done)}
    rng = None
    start = india.session_bounds(now_ist.date())[0]
    if setup == "orb":
        or_end = start + datetime.timedelta(minutes=or_minutes)
        in_or = [b for b in done if b["t"] < or_end]
        if len(in_or) < or_minutes // interval:
            out.update(status="waiting", why="opening range %s-%s not complete yet"
                       % (start.strftime("%H:%M"), or_end.strftime("%H:%M")))
            return out
        hi, lo = max(b["h"] for b in in_or), min(b["l"] for b in in_or)
        rng = {"high": hi, "low": lo, "mid": round((hi + lo) / 2, 2), "minutes": or_minutes}
        out["opening_range"] = rng
        after = [b for b in done if b["t"] >= or_end]
        ups, downs = hi, (lo if is_index else None)       # stocks are long only
    else:
        if level is None:
            raise EntryError("--level is required for the level setup")
        if short and not is_index:
            raise EntryError("stocks are long only: --short is for an index (to buy a PE)")
        after, ups, downs = done, (None if short else level), (level if short else None)
    for b in after:
        close_t = b["t"] + datetime.timedelta(minutes=interval)
        if cutoff and close_t.time() > cutoff:
            break
        for direction, lvl, hit in (("long", ups, ups is not None and b["c"] > (ups or 0)),
                                    ("short", downs, downs is not None and b["c"] < (downs or 0))):
            if hit:
                out.update(status="triggered", direction=direction, trigger_level=lvl, price=b["c"], spot=b["c"],
                           bar_close=close_t.strftime("%H:%M"))
                return out
    if cutoff and now_ist.time() > cutoff:
        out.update(status="expired", why="no trigger before %s IST" % cutoff.strftime("%H:%M"))
        return out
    last = done[-1]["c"] if done else None
    out.update(status="waiting", last=last)
    if last is not None:
        if ups is not None:
            out["to_long"] = round(ups - last, 2)
        if downs is not None and is_index:
            out["to_short"] = round(last - downs, 2)
    return out


def get_bars(symbol, source, interval, file=None, cfg=None):
    if file:
        doc = data.load_offline(file)
        if isinstance(doc, dict) and "chart" in doc:
            return data.parse_yahoo_bars(doc), {"source": "file", "delayed": True}
        bars = doc.get("bars", doc) if isinstance(doc, dict) else doc
        return [dict(b, t=datetime.datetime.fromisoformat(b["t"])) for b in bars], {"source": "file", "delayed": True}
    if source == "dhan":
        exch, sym, is_index = india.parse_symbol(symbol)
        if not is_index:
            raise EntryError("dhan bars for stocks need a security id; use --source yahoo or --file")
        today = india.to_ist(india.now_utc()).date()
        r = data.dhan_intraday(data.dhan_index_id(sym, cfg), "IDX_I", "INDEX", interval, today,
                               today + datetime.timedelta(days=1))
        return r["bars"], r
    r = data.yahoo_bars(symbol, "5d", "%dm" % interval)
    return r["bars"], r


def run_check(a, cfg):
    c = dict(DEFAULTS)
    c.update(cfg)
    now_ist = india.to_ist(india.parse_now(a.now))
    exch, sym, is_index = india.parse_symbol(a.symbol)
    status, why = india.market_status(now_ist)
    bars, meta = get_bars(a.symbol, a.source or c["data_provider"], a.interval, a.file, c)
    bars = session_bars(bars, now_ist.date())
    cutoff = india.parse_hhmm(c["no_entries_after"])
    if a.expiry_today:
        cutoff = min(cutoff, india.parse_hhmm(c["expiry_day_no_entries_after"]))
    res = evaluate(bars, now_ist, a.setup, a.level, a.short, a.interval, int(c["or_minutes"]), cutoff, is_index)
    res.update(symbol=india.display(a.symbol), date=now_ist.date().isoformat(), now=now_ist.strftime("%H:%M"),
               market=status, source=meta.get("source"), delayed=bool(meta.get("delayed")))
    if meta.get("delayed"):
        res["note"] = "delayed bars (%s): fine for a dry run, not for a live entry" % meta.get("source")
    return res


def describe(r):
    head = "%s %s at %s IST (%s%s):" % (r["symbol"], r["setup"].upper(), r["now"], r["source"],
                                        ", delayed" if r.get("delayed") else "")
    if r.get("opening_range"):
        o = r["opening_range"]
        head += " range %.2f-%.2f" % (o["low"], o["high"])
    if r["status"] == "triggered":
        body = "TRIGGERED %s: the %s bar closed %.2f, %s %.2f" % (
            r["direction"].upper(), r["bar_close"], r["price"], "above" if r["direction"] == "long" else "below",
            r["trigger_level"])
    elif r["status"] == "expired":
        body = "EXPIRED: " + r["why"]
    else:
        body = "WAITING" + (": " + r["why"] if r.get("why") else "")
        if r.get("to_long") is not None:
            body += "; %.2f to the long trigger" % r["to_long"]
        if r.get("to_short") is not None:
            body += "; %.2f to the short trigger" % r["to_short"]
    lines = [head, body]
    if r.get("note"):
        lines.append("note: " + r["note"])
    lines.append("Not financial advice.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="When does the setup trigger? (trader-entry, India)")
    ap.add_argument("cmd", choices=["check", "watch"])
    ap.add_argument("symbol")
    ap.add_argument("--setup", choices=["orb", "level"], default="orb")
    ap.add_argument("--level", type=float)
    ap.add_argument("--short", action="store_true", help="level setup: trigger on a close below the level")
    ap.add_argument("--interval", type=int, choices=[1, 5], default=5)
    ap.add_argument("--source", choices=["yahoo", "dhan"])
    ap.add_argument("--file", help="saved bars (Yahoo chart JSON or {bars: [...]})")
    ap.add_argument("--expiry-today", action="store_true", help="the index expires today: 14:00 cutoff")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--out", default="trader/entry.json")
    ap.add_argument("--now")
    ap.add_argument("--every", type=int, default=60)
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as fh:
            cfg = json.load(fh)
    try:
        while True:
            r = run_check(a, cfg)
            if not a.no_write:
                os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
                with open(a.out, "w", encoding="utf-8") as fh:
                    json.dump(r, fh, indent=2)
                    fh.write("\n")
            print(json.dumps(r, indent=2) if a.json else describe(r))
            if a.cmd == "check" or r["status"] != "waiting" or a.file or a.now:
                break
            sys.stdout.flush()
            time.sleep(max(a.every, 15))
    except (EntryError, india.IndiaError, data.DataError) as e:
        print("entry.py: %s" % e, file=sys.stderr)
        return 1
    return 0 if r["status"] == "triggered" else 2


if __name__ == "__main__":
    sys.exit(main())
