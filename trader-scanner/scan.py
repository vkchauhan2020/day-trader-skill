#!/usr/bin/env python3
"""Chart scanner for trader-scanner, India edition. Standard library only.

  universe [fo|nifty500]  the list to scan, from NSE's own files:
                          fo        F&O stocks (content/fo/fo_mktlots.csv), indices left out
                          nifty500  content/indices/ind_nifty500list.csv
                          writes trader/universe.txt
  daily                   before 09:15: setups on complete daily closes (Yahoo .NS, delayed)
                          breakout_20d, bull_flag, reclaim_ma20, oversold, oversold_bounce
                          writes trader/watchlist.json
  orb                     after 09:35: stocks whose 5-minute bar CLOSED above the
                          09:15-09:30 range high (long only for stocks)
  levels                  NIFTY, BANKNIFTY, SENSEX and India VIX: previous close, high, low

    python3 scan.py universe fo
    python3 scan.py daily --min-price 100 --min-turnover-cr 25
    python3 scan.py orb --now "2026-12-28 10:00"
    python3 scan.py levels

F&O stocks in today's NSE ban list are marked (no new F&O positions).
Delayed data: a scan is a shortlist to look at, never an entry.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

MIN_DAILY_BARS = 30


class ScanError(Exception):
    pass


def rsi(closes, n=14):
    """Wilder's RSI on closes."""
    if len(closes) < n + 1:
        return None
    g = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    lo = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    ag, al = sum(g[:n]) / n, sum(lo[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + lo[i]) / n
    return 100 - 100 / (1 + ag / al) if al else 100.0


def find_setups(c):
    """closes (oldest first, >= 30) -> (setup keys, numbers)."""
    last = c[-1]
    hi20 = max(c[-21:-1])
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-21:-1]) / 20.0
    run = c[-6] / c[-16] - 1
    rng5 = (max(c[-5:]) - min(c[-5:])) / last
    r, r_prev = rsi(c), rsi(c[:-1])
    tags = []
    if last > hi20:
        tags.append("breakout_20d")
    if run > 0.10 and rng5 < 0.05:
        tags.append("bull_flag")
    if c[-2] < ma20_prev and last > ma20:
        tags.append("reclaim_ma20")
    if r is not None and r < 30:
        tags.append("oversold")
    if r_prev is not None and r_prev < 30 and last > c[-2]:
        tags.append("oversold_bounce")
    return tags, {"rsi": r, "high20": hi20, "ma20": ma20, "run_pct": run * 100, "range5_pct": rng5 * 100}


def complete_daily(bars, now_ist):
    """Daily bars dated before today, or today's once the session closed."""
    today = now_ist.date()
    done = now_ist.time() >= india.CLOSE
    return [b for b in bars if b["t"].date() < today or (b["t"].date() == today and done)]


def scan_daily(series, now_ist, min_price, min_turnover_cr, banned=()):
    """Pure. series = {SYM: daily bars}. Returns (hits, counts)."""
    hits = []
    counts = {"requested": len(series), "illiquid": 0, "short": 0, "scanned": 0}
    for sym, bars in series.items():
        bars = complete_daily(bars, now_ist)
        if len(bars) < MIN_DAILY_BARS:
            counts["short"] += 1
            continue
        last = bars[-1]
        turnover_cr = last["c"] * last["v"] / 1e7
        if last["c"] < min_price or turnover_cr < min_turnover_cr:
            counts["illiquid"] += 1
            continue
        counts["scanned"] += 1
        tags, nums = find_setups([b["c"] for b in bars])
        if tags:
            hits.append({"symbol": "NSE:" + sym, "setups": tags, "close": round(last["c"], 2),
                         "close_date": last["t"].date().isoformat(), "rsi": round(nums["rsi"], 1),
                         "turnover_cr": round(turnover_cr, 1), "fo_ban": sym in banned})
    hits.sort(key=lambda h: (-h["turnover_cr"], h["symbol"]))
    counts["hits"] = len(hits)
    return hits, counts


def orb_hit(bars, day, now_ist, minutes=15):
    """First completed 5-minute bar after the range that closes above the range high."""
    o = datetime.datetime.combine(day, india.OPEN)
    end = o + datetime.timedelta(minutes=minutes)
    sess = [b for b in bars if o <= b["t"] and b["t"] + datetime.timedelta(minutes=5) <= now_ist
            and b["t"].date() == day]
    rng = [b for b in sess if b["t"] < end]
    if len(rng) < minutes // 5:
        return None
    hi, lo = max(b["h"] for b in rng), min(b["l"] for b in rng)
    for b in sess:
        if b["t"] >= end and b["c"] > hi:
            t = b["t"] + datetime.timedelta(minutes=5)
            return {"price": round(b["c"], 2), "at": t.strftime("%H:%M"), "or_high": round(hi, 2),
                    "or_low": round(lo, 2), "pct_over": round((b["c"] / hi - 1) * 100, 2)}
    return None


def read_universe(path):
    if not os.path.exists(path):
        raise ScanError("no %s: run scan.py universe fo" % path)
    with open(path, encoding="utf-8") as fh:
        return [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]


def cmd_universe(a):
    if a.which == "nifty500":
        syms = [r["Symbol"] for r in data.nse_csv("content/indices/ind_nifty500list.csv") if r.get("Symbol")]
        src = "NSE ind_nifty500list.csv"
    else:
        syms = [s for s in data.fo_lot_sizes() if s not in india.INDICES and s not in ("NIFTYNXT50", "MIDCPNIFTY")]
        src = "NSE fo_mktlots.csv"
    os.makedirs(os.path.dirname(a.universe) or ".", exist_ok=True)
    with open(a.universe, "w", encoding="utf-8") as fh:
        fh.write("# %s, %s\n" % (src, india.to_ist(india.now_utc()).date()))
        fh.write("\n".join(sorted(syms)) + "\n")
    print("%d symbols from %s -> %s" % (len(syms), src, a.universe))
    return 0


def cmd_daily(a):
    now_ist = india.to_ist(india.parse_now(a.now))
    syms = a.symbols or read_universe(a.universe)
    try:
        ban_date, banned = data.fo_ban_list()
    except data.DataError:
        ban_date, banned = None, []
    series, failed = {}, []
    for s in syms[:a.limit] if a.limit else syms:
        try:
            series[s] = data.parse_yahoo_bars(data.yahoo_chart("NSE:" + s, "3mo", "1d"))
        except data.DataError:
            failed.append(s)
        data.polite_sleep(0.25)
    hits, counts = scan_daily(series, now_ist, a.min_price, a.min_turnover_cr, set(banned))
    counts["failed"] = len(failed)
    doc = {"created_by": "trader-scanner", "date": now_ist.date().isoformat(), "source": "yahoo (delayed)",
           "fo_ban_date": ban_date, "counts": counts, "hits": hits}
    os.makedirs(os.path.dirname(a.watchlist) or ".", exist_ok=True)
    with open(a.watchlist, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    if a.json:
        print(json.dumps(doc, indent=2))
        return 0
    print("%d setups in %d scanned (%d illiquid, %d short history, %d failed):"
          % (counts["hits"], counts["scanned"], counts["illiquid"], counts["short"], counts["failed"]))
    for h in hits[:a.top]:
        print("  %-16s %-34s close %9.2f  RSI %5.1f  ₹%.0f cr%s" % (h["symbol"], ",".join(h["setups"]), h["close"],
              h["rsi"], h["turnover_cr"], "  F&O BAN" if h["fo_ban"] else ""))
    print("A shortlist from delayed daily data, not a buy list. Not financial advice.")
    return 0


def cmd_orb(a):
    now_ist = india.to_ist(india.parse_now(a.now))
    syms = a.symbols
    if not syms:
        if os.path.exists(a.watchlist):
            with open(a.watchlist, encoding="utf-8") as fh:
                syms = [h["symbol"].split(":")[-1] for h in json.load(fh).get("hits", [])]
        else:
            syms = read_universe(a.universe)
    out = []
    for s in syms[:a.limit] if a.limit else syms:
        try:
            bars = data.parse_yahoo_bars(data.yahoo_chart("NSE:" + s, "5d", "5m"))
        except data.DataError:
            continue
        h = orb_hit(bars, now_ist.date(), now_ist)
        if h:
            out.append(dict(h, symbol="NSE:" + s))
        data.polite_sleep(0.25)
    out.sort(key=lambda h: h["at"])
    for h in out:
        print("  %-16s closed %.2f at %s, %.2f%% over the range high %.2f" % (
            h["symbol"], h["price"], h["at"], h["pct_over"], h["or_high"]))
    print("%d opening-range breakouts at %s IST (delayed data). Next: trader-entry on one name."
          % (len(out), now_ist.strftime("%H:%M")))
    return 0


def cmd_levels(a):
    now_ist = india.to_ist(india.parse_now(a.now))
    rows = []
    for name in ("NIFTY", "BANKNIFTY", "SENSEX", "INDIAVIX"):
        try:
            bars = data.parse_yahoo_bars(data.yahoo_chart(name, "5d", "1d"))
        except data.DataError as e:
            rows.append({"name": name, "error": str(e)})
            continue
        bars = complete_daily(bars, now_ist)
        b = bars[-1]
        rows.append({"name": name, "date": b["t"].date().isoformat(), "close": round(b["c"], 2),
                     "high": round(b["h"], 2), "low": round(b["l"], 2),
                     "change_pct": round((b["c"] / bars[-2]["c"] - 1) * 100, 2) if len(bars) > 1 else None})
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    for r in rows:
        if r.get("error"):
            print("  %-10s n/a (%s)" % (r["name"], r["error"]))
        else:
            print("  %-10s %s close %10.2f  high %10.2f  low %10.2f  %+.2f%%" % (
                r["name"], r["date"], r["close"], r["high"], r["low"], r["change_pct"] or 0))
    print("Previous complete session from Yahoo (delayed). Gap limit 0.58%% of the close: %s"
          % ", ".join("%s %.0f pts" % (r["name"], r["close"] * 0.0058) for r in rows
                      if not r.get("error") and r["name"] != "INDIAVIX"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE chart scanner (trader-scanner, India).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("universe")
    p.add_argument("which", nargs="?", choices=["fo", "nifty500"], default="fo")
    for name in ("daily", "orb", "levels"):
        q = sub.add_parser(name)
        q.add_argument("symbols", nargs="*")
        q.add_argument("--now")
        q.add_argument("--json", action="store_true")
        q.add_argument("--limit", type=int)
        q.add_argument("--top", type=int, default=25)
        q.add_argument("--min-price", type=float, default=100.0)
        q.add_argument("--min-turnover-cr", type=float, default=25.0, help="last day's turnover, ₹ crore")
    for q in sub.choices.values():
        q.add_argument("--universe", default="trader/universe.txt")
        q.add_argument("--watchlist", default="trader/watchlist.json")
    a = ap.parse_args(argv)
    cmds = {"universe": cmd_universe, "daily": cmd_daily, "orb": cmd_orb, "levels": cmd_levels}
    if a.cmd not in cmds:
        ap.print_help()
        return 2
    try:
        return cmds[a.cmd](a)
    except (ScanError, data.DataError, india.IndiaError) as e:
        print("scan.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
