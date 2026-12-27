---
name: trader-budget
description: >-
  Position sizer for NSE/BSE index options and stocks. Turns the plan from
  trader-exit into one LIMIT order sized to your rupee risk cap: for an
  option, lots = floor(max loss per trade / (lot size x (entry premium - stop
  premium))), halved on the contract's expiry day, and 0 lots means no trade;
  for a stock, whole shares bound by max loss, position cap, max order and
  cash. Shows the max loss at the stop and estimated round-trip costs
  (brokerage, STT, exchange, SEBI, stamp, GST, or a flat rupee rate per
  lot). Writes trader/orders.json for trader-risk and, for the Options Desk,
  a plan file with paper_sim.py keys. Ships the India config.example.json.
  Use when the user says "how many lots", "size this trade", "position size",
  "kitne lot", "max loss kitna", or after /trader-exit.
argument-hint: "[--write] [--opt-plan path]"
---

# trader-budget (India)

Sizes one trade so the loss at the stop fits the rupee cap. It never places
anything: trader-risk checks the order and trader-broker prints a ticket the
user places by hand.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
cp "${CLAUDE_SKILL_DIR}/config.example.json" trader/config.json   # once, then edit
python3 "${CLAUDE_SKILL_DIR}/size.py"                             # show the size
python3 "${CLAUDE_SKILL_DIR}/size.py" --write                     # write trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --write --opt-plan /paperclip/options-desk/plans/2026-12-28_1015_1.json
```

## The plan it reads (trader/plan.json)

Options use the Options Desk plan keys, so the same file replays in
`paper_sim.py`:

```json
{"instrument": "OPT", "index": "NIFTY", "expiry": "2026-12-29", "side": "CE", "strike": 26000,
 "trigger": {"spot_above": 26020}, "valid_from": "2026-12-28T09:30:00", "valid_until": "2026-12-28T11:00:00",
 "entry_limit": 100.0, "stop_premium": 70.0, "t1_premium": 150.0, "t2_premium": 180.0,
 "lot_size": 65, "exit_by": "2026-12-28T15:15:00", "spot": 26010, "quote": {"bid": 99.5, "ask": 100.5}}
```

Stocks: `{"instrument": "EQ", "symbol": "NSE:RELIANCE", "entry": 1250, "stop": 1240, "target": 1270}`.

`lot_size` must come from the exchange contract file or the live feed for
that expiry. NSE revises lot sizes; never type one from memory.

## How the size is worked out

| | rule |
| --- | --- |
| option lots | floor(`max_loss_per_trade_inr` / (`lot_size` x (entry - stop))) |
| expiry day | lots // 2 with `expiry_day_half_size` (0 means no trade) |
| targets | T1 at least `min_t1_r` R and T2 at least `min_t2_r` R, else no trade |
| stock qty | smallest of max loss / risk, `capital_inr` x `max_position_pct`, `max_order_inr`, cash after buffer |
| costs | `costs.model` `flat_per_lot` (₹120 a lot round trip, the Desk's paper rule) or `itemised` (brokerage, STT, exchange, SEBI, stamp, GST from `costs`) |

## Steps

1. Read the plan and say the size in plain words: lots, units, the max loss
   at the stop in rupees, and the estimated costs.
2. If it refuses (0 lots, targets under the R minimum), say why and stop:
   "no trade" is a valid answer.
3. Write the order with `--write`, then run trader-risk.

## Example

NIFTY 29-Dec-2026 26000 CE, entry 100, stop 70, lot 65, cap ₹2,500:

```
NIFTY 29-Dec-2026 26000 CE: BUY 65 units (1 lots x 65) at LIMIT 100.00
stop 70.00, risk 30.00 a unit: max loss ₹1,950 at the stop, est. costs ₹120
Next: trader-risk checks it. Education and tooling, not financial advice.
```

On 29 Dec (its expiry day) the same plan is 1 // 2 = 0 lots: no trade.

## Safety

- Education and tooling, not financial advice. A size is arithmetic, not a recommendation.
- Paper mode by default. Every order still needs a trader-risk PASS and the user's explicit yes
  before they place it by hand.
- No selling options, no futures, no margin unless the user's own config allows it.
