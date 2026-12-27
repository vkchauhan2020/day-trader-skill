---
name: trader-alerts
description: >-
  Alerts and the NSE clock in IST. Tells you if NSE is open, in pre-open
  (09:00-09:15) or closed (weekend or which NSE holiday) and when the next
  session starts. Turns a plan into alerts that ring once: the index trigger
  and invalidation on the spot, the option's stop, T1 and T2 on the premium
  (live from the Options Desk feed), and the 15:15 exit-by time; or a stock's
  stop and target. Fetches quotes for NIFTY, BANKNIFTY, SENSEX and NSE
  stocks (Yahoo delayed, or Dhan read-only) and saves them for trader-risk.
  Sends rung alerts to Telegram with the Desk's notify.py. Use when the user
  says "is the market open", "aaj market khula hai", "alert me at the stop",
  "price alert", "remind me to exit", "quote NIFTY", or after /trader-exit.
argument-hint: "[clock | quote SYM... | add --from-plan | check --notify | list | reset]"
---

# trader-alerts (India)

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote NIFTY BANKNIFTY NSE:RELIANCE --write
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add NIFTY below 25400 --note "range low"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --at 15:15 --note "flatten"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check --notify          # run every minute from a routine
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
```

## Where prices come from

| price | source |
| --- | --- |
| option premium (`NIFTY 2026-12-29 26000 CE`) | the Options Desk feed only (`options_data.py quote`), live |
| index / stock | `--source dhan` live (read-only API, `DHAN_*` env vars) or Yahoo, about 15 minutes late |

A delayed price must never decide an exit on its own: say it is delayed.

## Steps

1. `clock` first. On a closed day, say why (weekend, which holiday) and when
   the next session is.
2. After a plan, `add --from-plan`, then `list` to show the user the rules.
3. Run `check` on a schedule (a routine every minute while a position is
   open). Each rule rings once. A STOP or the exit-by time means: build the
   exit ticket (trader-broker `flatten`).
4. `--notify` sends what rang via `notify.py` and says whether it printed
   `sent`.

## Safety

- Education and tooling, not financial advice. An alert is a reminder, not an order.
- It never places or cancels anything; exits go through trader-risk and a trader-broker ticket.
- The stop at your broker (if you set one) is the one that fills; an alert can be late.
