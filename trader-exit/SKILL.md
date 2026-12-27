---
name: trader-exit
description: >-
  Exit planner for NSE/BSE index options and stocks: fixes the stop and the
  targets BEFORE the entry. From a trader-entry signal on NIFTY, BANKNIFTY or
  SENSEX it picks the option to buy (long signal: CE, short signal: PE, ATM or
  one strike either side), sets the stop on the premium (default 30% below,
  inside the 25-35% band), T1 and T2 as R multiples rounded up on the 0.05
  tick, the spot trigger, how long the plan stays valid and the 15:15 IST
  exit. The plan uses the Options Desk paper_sim.py keys so it replays as is.
  For stocks (long only) the stop is the opening-range mid or low, a price or
  a percent, and the target an R multiple. Can take the live premium from
  the Desk's options feed. Use when the user says "set my stop", "SL kahan
  lagaun", "target kya ho", "exit plan", "plan banao", or after /trader-entry
  triggers.
argument-hint: "[--premium X --expiry YYYY-MM-DD --lot-size N] [--offset 1] [--stock]"
---

# trader-exit (India)

Decide where you are wrong and where you take profit before you get in. The
plan goes to trader-budget for the size and trader-risk for the checks. It
never places an order.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
# from trader/entry.json, premium = the option's current ask; the lot size for the
# expiry's month is read from NSE's fo_mktlots.csv (NIFTY is 65 in Dec-2026)
python3 "${CLAUDE_SKILL_DIR}/exit.py" --premium 102.5 --expiry 2026-12-29
# live ask from the Options Desk feed (inside the Desk container)
python3 "${CLAUDE_SKILL_DIR}/exit.py" --premium-from optfeed --expiry 2026-12-29
# by hand; SENSEX (BSE) always needs --lot-size from the feed
python3 "${CLAUDE_SKILL_DIR}/exit.py" --index NIFTY --side PE --spot 25950 --level 25940 \
    --premium 96 --expiry 2026-12-29 --offset 1
# a stock
python3 "${CLAUDE_SKILL_DIR}/exit.py" --stock --stop or-low --target 2R
```

## How the plan is built (options)

| field | rule |
| --- | --- |
| side | long signal: CE; short signal: PE. Never sell an option |
| strike | ATM of the spot (`strike_steps`: NIFTY 50, BANKNIFTY 100, SENSEX 100), `--offset 1` one OTM, `-1` one ITM |
| entry_limit | the premium you pass (use the current ask), on the 0.05 tick |
| stop_premium | entry x (1 - `stop_pct`%), default 30% |
| t1 / t2 | entry + `t1_r` R and entry + `t2_r` R (default 1.6R / 2.6R, so the 1.5R / 2.5R minimums survive rounding) |
| trigger | `spot_above` the signal level (CE) or `spot_below` (PE) |
| valid | now until now + `plan_valid_minutes` (90), never past `flat_by` |
| exit_by | today at `flat_by` (15:15 IST) |
| premium band | refused outside `min_premium`..`max_premium` (40..400) |

`--expiry` must be a real tracked expiry from the feed. The lot size comes
from NSE's `fo_mktlots.csv` for that month, or `--lot-size` from the feed.
NSE revises lot sizes: never type one from memory.

## Steps

1. Take the signal from trader-entry. If it is `waiting` or `expired`, there
   is no plan.
2. Get the option's live ask (Desk feed, or broker quote). With no live
   quote, say "NO PLAN: no live data" and stop.
3. Run `exit.py`, then say the plan in one breath: contract, trigger, entry,
   stop with its percent, T1 and T2 with their R, valid until, exit by, and
   what invalidates it.
4. Pass it to trader-budget.

## Example

```
NIFTY 29-Dec-2026 26000 CE, spot above 26020
entry LIMIT 102.50, stop 71.75 (30.0%), T1 151.70 (1.60R), T2 182.45 (2.60R)
valid 10:15 to 11:45, exit by 15:15
invalid if spot back below 25990
```

## Safety

- Education and tooling, not financial advice. A plan is a set of levels, not a prediction.
- Long options only: buying a CE or a PE can lose the whole premium.
- A stop on the premium can fill worse than its price in a fast market or a thin strike.
