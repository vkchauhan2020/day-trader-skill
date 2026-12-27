#!/usr/bin/env python3
"""Corporate news for trader-news, India edition. Standard library only.

For each watched NSE stock: the company's own exchange announcements (NSE
corporate-announcements API: results, board meetings, dividends, orders,
pledges, SEBI matters, management changes ...), tagged and de-duplicated,
plus the move against yesterday's close (Yahoo, delayed). Shows only items
you have not seen yet, newest first, in IST.

    python3 news.py                          # trader/watchlist.json + trader/plan.json + portfolio
    python3 news.py --tickers RELIANCE,INFY --days 3
    python3 news.py --all                    # also items already seen
    python3 news.py --json

State (what you have seen) is kept 30 days in trader/state/news.json.
An announcement is the company's own filing; read the attachment before acting.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

TAGS = [
    ("results", r"financial result|quarterly result|outcome of board meeting.*result|un-?audited|audited"),
    ("board meeting", r"board meeting|intimation of board"),
    ("dividend", r"dividend|record date"),
    ("deal", r"acquisition|acquire|merger|amalgamation|demerger|scheme of arrangement|stake|"
             r"joint venture|subsidiary|inter-se transfer"),
    ("order", r"order win|bagged|letter of award|contract award|receipt of order|award of"),
    ("pledge", r"pledge|encumbrance"),
    ("sebi / legal", r"\bsebi\b|penalty|show cause|litigation|tribunal|nclt|court"),
    ("management", r"resignation|appointment|cessation|managing director|\bceo\b|\bcfo\b"),
    ("rating", r"credit rating|\bcrisil\b|\bicra\b|\bcare ratings\b"),
    ("fund raise", r"\bqip\b|preferential|rights issue|ncd|debenture|fund raising"),
    ("insider", r"insider trading|regulation 7|sast|substantial acquisition"),
]
MOVE_PCT = 3.0
KEEP_DAYS = 30


def tag(text):
    low = (text or "").lower()
    return [name for name, pat in TAGS if re.search(pat, low)] or ["other"]


def fingerprint(item):
    key = str(item.get("seq_id") or "") + "|" + str(item.get("an_dt") or "") + "|" + str(item.get("desc") or "")
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def parse_announcements(rows, symbol):
    out = []
    for r in rows or []:
        try:
            when = datetime.datetime.strptime(str(r.get("an_dt") or r.get("sort_date")).title(), "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
        text = "%s. %s" % (r.get("desc") or "", r.get("attchmntText") or "")
        out.append({"symbol": "NSE:" + symbol, "time": when.isoformat(), "subject": r.get("desc") or "",
                    "text": (r.get("attchmntText") or "").strip()[:400], "tags": tag(text),
                    "link": r.get("attchmntFile"), "id": fingerprint(r), "source": "NSE announcement"})
    return out


def fetch(symbol, days, now_ist):
    frm = (now_ist - datetime.timedelta(days=days)).strftime("%d-%m-%Y")
    to = now_ist.strftime("%d-%m-%Y")
    rows = data.nse_json("corporate-announcements", index="equities", symbol=symbol, from_date=frm, to_date=to)
    return parse_announcements(rows, symbol)


def move(symbol):
    q = data.yahoo_quote("NSE:" + symbol)
    if not q.get("ltp") or not q.get("prev_close"):
        return None
    return round((float(q["ltp"]) / float(q["prev_close"]) - 1) * 100, 2), q["ltp"]


def watch_from_files(paths):
    syms = []
    for p in paths:
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        for h in doc.get("hits", []):
            syms.append(h["symbol"])
        if doc.get("symbol"):
            syms.append(doc["symbol"])
        for pos in doc.get("positions", []):
            if ":" in str(pos.get("contract", "")):
                syms.append(pos["contract"])
    out = []
    for s in syms:
        exch, sym, is_index = india.parse_symbol(s)
        if not is_index and sym not in out:
            out.append(sym)
    return out


def select(items, seen, show_all):
    fresh = [i for i in items if show_all or i["id"] not in seen]
    return sorted(fresh, key=lambda i: i["time"], reverse=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE corporate announcements for your names (trader-news, India).")
    ap.add_argument("--tickers")
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--state", default="trader/state/news.json")
    ap.add_argument("--now")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    now_ist = india.to_ist(india.parse_now(a.now))
    syms = [s.strip().upper().split(":")[-1] for s in a.tickers.split(",")] if a.tickers else \
        watch_from_files(["trader/watchlist.json", "trader/plan.json", "trader/portfolio.json"])
    if not syms:
        print("news.py: no names: pass --tickers RELIANCE,INFY or run trader-scanner first", file=sys.stderr)
        return 1
    state = {"seen": {}}
    if os.path.exists(a.state):
        with open(a.state, encoding="utf-8") as fh:
            state = json.load(fh)
    items, moves, errors = [], {}, []
    for s in syms:
        try:
            items += fetch(s, a.days, now_ist)
        except data.DataError as e:
            errors.append("%s: %s" % (s, e))
        try:
            m = move(s)
            if m:
                moves[s] = m
        except (data.DataError, KeyError, IndexError):
            pass
        data.polite_sleep(0.4)
    shown = select(items, state.get("seen", {}), a.all)
    cutoff = (now_ist - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    seen = {k: v for k, v in state.get("seen", {}).items() if v >= cutoff}
    for i in shown:
        seen[i["id"]] = now_ist.isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(a.state) or ".", exist_ok=True)
    with open(a.state, "w", encoding="utf-8") as fh:
        json.dump({"seen": seen}, fh, indent=1)
    if a.json:
        print(json.dumps({"items": shown, "moves": moves, "errors": errors}, indent=2))
        return 0
    for s, (pct, ltp) in sorted(moves.items(), key=lambda x: -abs(x[1][0])):
        if abs(pct) >= MOVE_PCT:
            print("MOVE  NSE:%-14s %+.2f%% (last %.2f, delayed)" % (s, pct, ltp))
    for i in shown:
        print("%s  %-16s [%s] %s" % (i["time"][:16].replace("T", " "), i["symbol"], ", ".join(i["tags"]), i["subject"]))
        if i["text"]:
            print("      %s" % i["text"][:200])
        if i["link"]:
            print("      %s" % i["link"])
    for e in errors:
        print("skip " + e)
    print("%d new announcement%s for %d names. Leads, not signals: read the filing. Not financial advice."
          % (len(shown), "" if len(shown) == 1 else "s", len(syms)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
