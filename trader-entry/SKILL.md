---
name: trader-entry
description: >-
  Entry timer for NSE/BSE. Watches NIFTY, BANKNIFTY, SENSEX or an NSE stock
  bar by bar and says exactly when a setup triggers: the opening-range
  breakout on the 09:15-09:30 IST range (a completed 5-minute bar closing
  above the range high is a long signal for a CE; for an index, closing below
  the low is a short signal for a PE; stocks are long only), or a close
  through a level you name. Reports waiting (with the distance), triggered
  (bar time and close) or expired (after 14:45, or 14:00 on the index's
  expiry day). Live bars from Dhan (read-only) or delayed Yahoo bars for dry
  runs. Never places an order. Use when the user says "has NIFTY broken out",
  "ORB trigger hua kya", "tell me when to enter", "watch BANKNIFTY", "entry
  signal", or before /trader-exit.
argument-hint: "[check | watch] SYMBOL [--setup orb|level] [--level X] [--short]"
---

# trader-entry (India)

Tells you when, not whether. A trigger is a rule firing on a completed bar,
not a reason to trade: the day must still be OK in the brief, and the plan
still has to pass trader-risk.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NIFTY                        # ORB, both directions
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NSE:RELIANCE                 # ORB, long only
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NIFTY --setup level --level 25500
python3 "${CLAUDE_SKILL_DIR}/entry.py" check BANKNIFTY --setup level --level 57000 --short
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NIFTY --source dhan          # live bars, DHAN_* env vars
python3 "${CLAUDE_SKILL_DIR}/entry.py" watch NIFTY --every 60             # poll until triggered/expired
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NIFTY --expiry-today         # 14:00 cutoff
```

Exit code 0 triggered, 2 waiting or expired, 1 error. Writes `trader/entry.json`.

## The rules

| | |
| --- | --- |
| session | 09:15-15:30 IST, NSE holidays closed |
| opening range | the 09:15, 09:20, 09:25 five-minute bars (`or_minutes` 15) |
| long | first completed bar after the range that CLOSES above the range high |
| short (index only) | first completed bar that CLOSES below the range low: a PE plan |
| cutoff | no trigger counts after `no_entries_after` (14:45), or 14:00 with `--expiry-today` |
| data | `--source dhan` live (read-only API, env vars `DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN`); `yahoo` is about 15 minutes late |

On the Options Desk, use the Desk feed's `history spot INDEX` for live index
bars and this tool with `--file` for the rule, or `--source dhan` if the user
has set a Dhan data token outside the Desk.

## Steps

1. Run `check` (or `watch`). Say the status in one line with the range.
2. If triggered, hand the signal to trader-exit. If the bars are delayed,
   say so: a delayed trigger is a dry run, not an entry.
3. If waiting, say the distance to each trigger. If expired, there is no
   trade today on this setup.

## Example (real data, NIFTY, Thursday 24 Dec 2026)

```
NIFTY ORB at 10:30 IST (yahoo, delayed): range 25418.40-25496.10
TRIGGERED SHORT: the 09:45 bar closed 25414.25, below 25418.40
note: delayed bars (yahoo): fine for a dry run, not for a live entry
```

## Safety

- Education and tooling, not financial advice. A trigger is a rule, not a forecast.
- It never places an order. Entries go through trader-exit, trader-budget, trader-risk and the
  user's explicit yes on a trader-broker ticket.
