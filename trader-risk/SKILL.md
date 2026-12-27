---
name: trader-risk
description: >-
  Risk Manager for NSE/BSE index options and stocks. Checks every proposed
  order against your limits and stops anything over them before a ticket is
  shown. For an option buy: today's brief must say OK (or a confirmed GAP RULE
  open), the stop must sit 25-35% below the premium, T1 at least 1.5R and T2
  at least 2.5R, the loss at the stop must fit your rupee cap per trade
  (half size on the index's expiry day), the strike must be ATM or one strike
  either side, the spread, premium range and quote freshness must pass, and
  the day stop, profit lock, trades per day, one open position and the IST
  entry window (09:30-14:45, 14:00 on expiry day) must all allow it. Also
  checks lots, the 0.05 tick, LIMIT-only entries, long-options-only, the NSE
  F&O ban list, blocked names and duplicates. Getting out is never blocked
  by a day limit. Use when the user says "check my order", "risk check", "can
  I take this trade", "does this break the caps", or before /trader-broker,
  always.
argument-hint: "[path to orders.json]"
---

# trader-risk (India)

The Risk Manager is the gate between a plan and a ticket. Every order written
by trader-budget passes through it. A BLOCK is final for that order: it is
not shown to the user as a ticket. Most people who trade index options lose
money (SEBI's own studies say so). These limits keep each loss and each day's
losses small. They do not make a trade win.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                           # trader/ files; writes trader/state/risk.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --json
python3 "${CLAUDE_SKILL_DIR}/check.py" --no-write                # look without recording
python3 "${CLAUDE_SKILL_DIR}/check.py" --now "2026-12-28 10:15"  # pin the clock (IST)
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (trader-budget) |
| `trader/config.json` | the limits (trader-budget ships `config.example.json`) |
| `trader/portfolio.json` | cash and open positions (`contract`, `qty`) |
| `trader/state/day.json` | today's brief: `{"date", "status": "OK" / "GAP RULE ..." / "BLOCKED", "gap_checked": {"NIFTY": {"ok", "open", "prev_close"}}}` |
| `trader/state/fo_ban.json` | today's NSE F&O ban list, `{"date", "symbols": [...]}` (stock options only) |
| `trader/state/broker.json` | tickets placed/filled today, with `realised_pnl` on closed trades |
| `trader/state/risk.json` | the verdicts it writes, with a fingerprint of each exact order |

## The order format

```json
{"exchange": "NFO", "instrument": "OPT", "underlying": "NIFTY", "expiry": "2026-12-29",
 "strike": 26000, "option_type": "CE", "side": "BUY", "product": "MIS", "order_type": "LIMIT",
 "lot_size": 65, "qty": 65, "price": 100.0, "stop": 70.0, "target": 150.0, "t2": 180.0,
 "plan": {"spot": 26010, "quote": {"bid": 99.5, "ask": 100.5, "bid_qty": 300, "ask_qty": 300,
                                   "live": true, "age_s": 3}}}
```

`qty` is in units (lots x lot size). Stocks use `"exchange": "NSE"`,
`"instrument": "EQ"`, `"symbol": "RELIANCE"`. Lot sizes come from the
exchange contract file or the broker feed, never from memory.

## The checks

| check | blocks an entry when |
| --- | --- |
| format | bad exchange/instrument/side/product, qty not whole lots, a price off the 0.05 tick, a non-LIMIT entry (`limit_only`) |
| asset | options off, futures off, selling an option to open (`long_options_only`), underlying not in `underlyings` |
| ban | a stock in the NSE F&O ban period |
| day | no brief for today, the brief says BLOCKED, or GAP RULE without a confirmed gap for that index (within `gap_limit_pct` of the previous close, from live data after 09:15) |
| liquidity | (spread / mid) over `max_spread_pct`, premium outside `min_premium`..`max_premium`, bid or ask quantity under one lot |
| freshness | with `require_live_quote`: quote not live, or older than `fresh_seconds` |
| strike | more than `strike_band` strikes from ATM (needs `plan.spot`) |
| stop | no stop; for an option, a stop outside `stop_pct_min`..`stop_pct_max` below the entry |
| targets | T1 under `min_t1_r` x R; for options T2 under `min_t2_r` x R |
| loss | qty x (entry - stop) over `max_loss_per_trade_inr` |
| expiry | on the contract's expiry day: more than half the lots the cap allows, or after `expiry_day_no_entries_after` |
| daily loss | realised loss today reached `max_daily_loss_inr`, or realised loss + open risk + this trade would pass it |
| profit lock | realised profit today reached `day_profit_lock_inr` |
| trades | `max_trades_per_day` entries already today |
| positions | `max_open_positions` already open |
| window | before `no_entries_before` / after `no_entries_after` (IST), weekend, NSE holiday, outside 09:15-15:30 |
| size / cash | under `min_order_inr`, over `max_order_inr`, or past the cash buffer |
| duplicate | the same contract and side twice, or already placed today |

The clock is India Standard Time, worked out in the tool (UTC+05:30), never
from the computer's zone. Holidays come from the NSE F&O circulars for 2026
and 2027; a date outside those years is an error until the list is updated.

## Steps

1. Make sure `trader/state/day.json` has today's brief (Market Analyst) and,
   on a GAP RULE day, the confirmed gap for the index.
2. Run `check.py`. Exit code 0 means every order passed, 1 means at least one
   was blocked.
3. Tell the user the result in plain words: max loss at the stop, T1/T2 in R,
   and how much of today's limits it uses. For a BLOCK, give the reason and
   the fix (fewer lots, another strike, wait for the window, or no trade).
   Never change a limit yourself.
4. If the order changes in any way, run the check again. trader-broker matches
   each ticket to its verdict by fingerprint.

## Example

NIFTY 29-Dec-2026 26000 CE at 100, stop 70 (30%), T1 150, T2 180, 1 lot of
65 at 10:15 IST on Monday 2026-12-28, brief OK:

```
PASS  #1 BUY NIFTY 2026-12-29 26000 CE, 1 lots x 65, entry
          quote bid 99.50 / ask 100.50, spread 1.00%
          entry 100.00, stop 70.00 (30.0%), T1 150.00, T2 180.00: risk 30.00 a unit
          max loss ₹1,950 (limit ₹2,500), T1 1.67R, T2 2.67R
          today before this: 0 of 3 trades, realised ₹0, open risk ₹0
```

The same plan at 140 with stop 100 is blocked: 65 x 40 = ₹2,600 at the stop.

## What it never does

It never places an order, never edits an order to make it pass, never
loosens a limit, never blocks an exit, and never treats a PASS as the user's
yes.

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation.
- Paper mode by default (`"paper": true`). Only the user changes it.
- Nothing in this pack sends an order to a broker. trader-broker prints a
  ticket; the user types an explicit yes and then places the LIMIT order by
  hand in their own broker app.
- Broker tokens, if used for data, live in environment variables, never in the chat.
