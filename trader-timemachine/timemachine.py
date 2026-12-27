#!/usr/bin/env python3
"""Time Machine for trader-timemachine, India edition. Standard library only.

Replays a planned intraday trade on the UNDERLYING (NIFTY, BANKNIFTY, SENSEX
or an NSE stock) before you risk a rupee: 10,000 simulated runs of the rest
of the session from your entry, plus the plan's rule on every past session.

    python3 timemachine.py run                       # trader/plan.json (+ trader/entry.json), seed 19
    python3 timemachine.py run --symbol NIFTY --entry 25414 --stop 25457 --target 25328 \
        --entry-time 09:45 --date 2026-12-24        # a short (PE) idea: stop above, target below
    python3 timemachine.py run --offline bars.json.gz --json

Levels for an option plan are SPOT levels: entry = the trigger, stop = the
invalidation (the opening-range mid from trader/entry.json, or --stop), target
= entry +/- target_r x risk (default 2R). The option's own P&L is not
simulated here: on the Options Desk replay the plan file with paper_sim.py.

How it works (same algorithm as the original pack):
  1. 60 days of 5-minute bars (Yahoo, range=60d interval=5m). Keep FULL
     sessions before the plan's date: 75 bars, 09:15 to 15:30 IST.
  2. Pool: for each bar slot, each past session's bar as ratios to the
     previous close (open, high, low, close).
  3. A replay starts at the entry and walks the rest of the session; for bar
     i it draws slot j = i + randint(-2, 2) and one past bar from pool[j],
     scaled to the current price. The stop is checked before the target in
     every bar (a bar touching both counts as the stop).
  4. Outcome: target, stop, or neither by --until (default flat_by 15:15).
  5. History: the same levels as distances from the entry, applied on every
     past session from the same entry time.
Fewer than 20 full sessions or a missing entry bar is a plain refusal.
A simulation from the last 60 days is not a prediction.
"""

import argparse
import datetime
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

SESSION_BARS = 75
MIN_SESSIONS = 20
WINDOW = 2
COIN_FLIP, STRONG, MANY_NEITHER = 0.05, 0.15, 0.40


class TMError(Exception):
    pass


def full_sessions(bars, before):
    """{date: [75 bars]} for complete sessions strictly before `before`."""
    by = {}
    for b in bars:
        d = b["t"].date()
        if d >= before:
            continue
        o, c = india.session_bounds(d)
        if o <= b["t"] < c:
            by.setdefault(d, []).append(b)
    return {d: sorted(v, key=lambda x: x["t"]) for d, v in by.items() if len(v) == SESSION_BARS}


def build_pool(sessions):
    pool = [[] for _ in range(SESSION_BARS)]
    for bars in sessions.values():
        for i in range(1, SESSION_BARS):
            p = bars[i - 1]["c"]
            b = bars[i]
            pool[i].append((b["o"] / p, b["h"] / p, b["l"] / p, b["c"] / p))
    return pool


def slot_of(t):
    return int(((t.hour * 60 + t.minute) - (9 * 60 + 15)) // 5)


def simulate(pool, start_slot, end_slot, entry, stop, target, replays, seed):
    rng = random.Random(seed)
    long = target > entry
    out = {"target": 0, "stop": 0, "neither": 0}
    finals = []
    for _ in range(replays):
        price, res = entry, "neither"
        for i in range(start_slot + 1, end_slot + 1):
            j = min(max(i + rng.randint(-WINDOW, WINDOW), 1), SESSION_BARS - 1)
            o, h, l, c = rng.choice(pool[j])
            hi, lo = price * h, price * l
            if (long and lo <= stop) or (not long and hi >= stop):
                res, price = "stop", stop
                break
            if (long and hi >= target) or (not long and lo <= target):
                res, price = "target", target
                break
            price *= c
        out[res] += 1
        finals.append(price)
    finals.sort()
    out["final_p5"] = round(finals[int(0.05 * len(finals))], 2)
    out["final_median"] = round(statistics.median(finals), 2)
    out["final_p95"] = round(finals[int(0.95 * len(finals)) - 1], 2)
    return out


def history(sessions, start_slot, end_slot, entry, stop, target):
    """The same distances from each past session's close at the entry slot."""
    long = target > entry
    up, down = abs(target - entry) / entry, abs(entry - stop) / entry
    res = {"target": 0, "stop": 0, "neither": 0}
    for bars in sessions.values():
        e = bars[start_slot]["c"]
        tg, st = (e * (1 + up), e * (1 - down)) if long else (e * (1 - up), e * (1 + down))
        r = "neither"
        for b in bars[start_slot + 1:end_slot + 1]:
            if (long and b["l"] <= st) or (not long and b["h"] >= st):
                r = "stop"
                break
            if (long and b["h"] >= tg) or (not long and b["l"] <= tg):
                r = "target"
                break
        res[r] += 1
    return res


def verdict(sim, target_r):
    hit = sim["target"] + sim["stop"]
    n = hit + sim["neither"]
    if not hit:
        return "No replay reached either level by the exit time."
    share = sim["target"] / hit
    even = 1 / (1 + target_r)
    gap = share - even
    if abs(gap) < COIN_FLIP:
        v = "Close to break-even"
    elif abs(gap) < STRONG:
        v = "Leans toward the %s" % ("target" if gap > 0 else "stop")
    else:
        v = "Strongly toward the %s" % ("target" if gap > 0 else "stop")
    note = " %d%% of replays hit neither; the price at the exit decides those." % round(100 * sim["neither"] / n) \
        if sim["neither"] / n > MANY_NEITHER else ""
    return "%s: target first in %.0f%% of decided replays (break-even at %.0fR is %.0f%%).%s" % (
        v, 100 * share, target_r, 100 * even, note)


def levels_from_plan(plan, signal, target_r):
    if plan.get("instrument") == "EQ":
        return plan["symbol"], float(plan["entry"]), float(plan["stop"]), float(plan["target"])
    trig = plan.get("trigger") or {}
    entry = float(trig.get("spot_above", trig.get("spot_below", plan.get("spot"))))
    long = "spot_above" in trig
    orng = (signal or {}).get("opening_range") or {}
    stop = orng.get("mid")
    if stop is None:
        raise TMError("no spot stop: pass --stop (the invalidation level), or keep trader/entry.json")
    risk = abs(entry - float(stop))
    target = entry + target_r * risk if long else entry - target_r * risk
    return plan["index"], entry, float(stop), round(target, 2)


def run(a, cfg):
    signal = plan = None
    if os.path.exists(a.plan) and not a.symbol:
        with open(a.plan, encoding="utf-8") as fh:
            plan = json.load(fh)
        if os.path.exists(a.entry_file):
            with open(a.entry_file, encoding="utf-8") as fh:
                signal = json.load(fh)
    if a.symbol:
        sym, entry, stop, target = a.symbol, a.entry, a.stop, a.target
        if None in (entry, stop, target):
            raise TMError("--symbol needs --entry, --stop and --target (spot levels)")
        day = a.date or india.to_ist(india.now_utc()).date().isoformat()
        etime = a.entry_time
    else:
        if not plan:
            raise TMError("no trader/plan.json; run trader-exit or pass --symbol ...")
        sym, entry, stop, target = levels_from_plan(plan, signal, a.target_r)
        if a.stop is not None:
            stop = a.stop
            risk = abs(entry - stop)
            target = entry + a.target_r * risk if target > entry else entry - a.target_r * risk
        day = plan["date"]
        etime = a.entry_time or (plan.get("valid_from") or "")[11:16]
    if (target > entry) == (stop > entry):
        raise TMError("the stop and the target must be on opposite sides of the entry")
    d = datetime.date.fromisoformat(day)
    doc = data.load_offline(a.offline) if a.offline else data.yahoo_chart(sym, "60d", "5m")
    sessions = full_sessions(data.parse_yahoo_bars(doc), d)
    if len(sessions) < MIN_SESSIONS:
        raise TMError("only %d full sessions in the data (need %d)" % (len(sessions), MIN_SESSIONS))
    hh, mm = map(int, etime.split(":"))
    start = slot_of(datetime.time(hh, mm)) - 1          # the bar that closed at the entry time
    until = india.parse_hhmm(a.until or cfg.get("flat_by") or "15:15")
    end = slot_of(until) - 1
    if not 0 <= start < end < SESSION_BARS:
        raise TMError("entry time %s is outside the session or after the exit %s" % (etime, until.strftime("%H:%M")))
    pool = build_pool(sessions)
    sim = simulate(pool, start, end, entry, stop, target, a.replays, a.seed)
    hist = history(sessions, start, end, entry, stop, target)
    r = abs(target - entry) / abs(entry - stop)
    return {"symbol": sym, "date": day, "entry_time": etime, "until": until.strftime("%H:%M"),
            "side": "long" if target > entry else "short", "entry": entry, "stop": stop, "target": target,
            "target_r": round(r, 2), "sessions": len(sessions), "replays": a.replays, "seed": a.seed,
            "sim": sim, "history": hist, "verdict": verdict(sim, r)}


def describe(r):
    s, h, n = r["sim"], r["history"], r["replays"]
    hn = sum(h.values())
    return "\n".join([
        "%s %s from %.2f at %s IST, stop %.2f, target %.2f (%.1fR), until %s" % (
            r["symbol"], r["side"].upper(), r["entry"], r["entry_time"], r["stop"], r["target"], r["target_r"], r["until"]),
        "%d replays from %d past sessions (seed %d): target %.1f%%, stop %.1f%%, neither %.1f%%" % (
            n, r["sessions"], r["seed"], 100 * s["target"] / n, 100 * s["stop"] / n, 100 * s["neither"] / n),
        "exit price (stop, target, or the price at %s): median %.2f, 5-95%% %.2f to %.2f" % (
            r["until"], s["final_median"], s["final_p5"], s["final_p95"]),
        "history (same distances, same entry time, %d sessions): target %d, stop %d, neither %d" % (
            hn, h["target"], h["stop"], h["neither"]),
        r["verdict"],
        "A replay of the last 60 days, not a prediction. Not financial advice."])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Replay a plan on the underlying (trader-timemachine, India).")
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--entry-file", default="trader/entry.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--symbol")
    ap.add_argument("--entry", type=float)
    ap.add_argument("--stop", type=float, help="spot stop (invalidation level)")
    ap.add_argument("--target", type=float)
    ap.add_argument("--target-r", type=float, default=2.0)
    ap.add_argument("--entry-time", help="HH:MM IST, the close time of the entry bar")
    ap.add_argument("--date")
    ap.add_argument("--until", help="HH:MM IST (default flat_by 15:15)")
    ap.add_argument("--replays", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=19)
    ap.add_argument("--offline")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    cfg = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as fh:
            cfg = json.load(fh)
    try:
        r = run(a, cfg)
    except (TMError, india.IndiaError, data.DataError, ValueError, KeyError) as e:
        print("timemachine.py: %s" % e, file=sys.stderr)
        return 1
    if a.write:
        os.makedirs("trader", exist_ok=True)
        with open("trader/timemachine.json", "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=2)
    print(json.dumps(r, indent=2) if a.json else describe(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
