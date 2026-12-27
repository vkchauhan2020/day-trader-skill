---
name: trader-timemachine
description: >-
  Time Machine for NSE intraday plans: replays the trade on the underlying
  (NIFTY, BANKNIFTY, SENSEX or an NSE stock) 10,000 times from your entry to
  the 15:15 IST exit, using the last 60 days of 5-minute bars (75 bars a
  session, 09:15-15:30), and re-runs the same levels on every past session.
  Reports how often the target or the stop came first, the exit-price range
  and a plain verdict against the break-even share for the plan's R. For an
  option plan it uses spot levels (trigger, invalidation, R target); the
  option's own fills are replayed with the Desk's paper_sim.py. Same plan,
  same data, same seed, same numbers. Use when the user says "backtest this",
  "replay this trade", "what are the odds", "kitni baar target hit hua", or
  after /trader-exit and before /trader-budget.
argument-hint: "run [--symbol X --entry E --stop S --target T --entry-time HH:MM --date YYYY-MM-DD]"
---

# trader-timemachine (India)

A look at how the last 60 days would have treated these levels. Not a
forecast: results days, RBI policy, budget day and global shocks can do what
the last 60 days never did.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run                       # trader/plan.json + trader/entry.json
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol NIFTY --entry 25414.25 \
    --stop 25457.25 --target 25328.25 --entry-time 09:50 --date 2026-12-24
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --seed 7 --replays 20000 --json
```

On the Options Desk, the premium side of the same plan:
`python3 /paperclip/tools/paper_sim.py <plan file>` (never your own arithmetic).

## Steps

1. Run it on the plan. Say the three shares (target, stop, neither), the
   history counts and the verdict line in plain words.
2. Say what it is not: a replay of recent sessions of the underlying, not the
   option's premium (theta, IV and spreads change that), and not a prediction.
3. A plan that leans toward the stop is a reason to skip, not to widen the stop.

## Example (real data, NIFTY short idea on 24 Dec 2026)

```
NIFTY SHORT from 25414.25 at 09:50 IST, stop 25457.25, target 25328.25 (2.0R), until 15:15
10000 replays from 58 past sessions (seed 19): target 35.2%, stop 64.5%, neither 0.3%
history (same distances, same entry time, 58 sessions): target 27, stop 31, neither 0
Close to break-even: target first in 35% of decided replays (break-even at 2R is 33%).
```

## Safety

- Education and tooling, not financial advice. A replay is not a recommendation.
- Data: Yahoo 5-minute bars, unofficial and about 15 minutes late; fine for history, never for entries.
