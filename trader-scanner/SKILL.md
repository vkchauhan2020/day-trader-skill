---
name: trader-scanner
description: >-
  Chart scanner for NSE. Builds the list to scan from NSE's own files (the
  F&O stock list or the Nifty 500), scans complete daily closes before 09:15
  IST for a 20-day breakout, bull flag, MA20 reclaim, oversold and oversold
  bounce with price and rupee-turnover filters, marks stocks in today's NSE
  F&O ban list, and after 09:35 finds stocks whose 5-minute bar closed above
  the 09:15-09:30 opening range. Also prints the previous session's close,
  high and low for NIFTY, BANKNIFTY, SENSEX and India VIX with the 0.58% gap
  limits for the morning brief. Uses delayed Yahoo data: a shortlist, never
  an entry. Use when the user says "scan the market", "aaj kya chal raha hai",
  "breakout stocks", "F&O scanner", "previous close levels", "VIX kitna hai",
  or before /trader-entry.
argument-hint: "[universe fo|nifty500 | daily | orb | levels]"
---

# trader-scanner (India)

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe fo            # weekly: F&O stocks from NSE fo_mktlots.csv
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily                  # before 09:15: setups on daily closes
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily RELIANCE HDFCBANK --min-turnover-cr 50
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb                    # after 09:35: ORB on the watchlist
python3 "${CLAUDE_SKILL_DIR}/scan.py" levels                 # NIFTY, BANKNIFTY, SENSEX, India VIX
```

## Setups (daily)

| setup | rule on complete daily closes |
| --- | --- |
| breakout_20d | last close above the highest close of the 20 sessions before it |
| bull_flag | up more than 10% in the 10 sessions before the last 5, then a 5-day range under 5% |
| reclaim_ma20 | yesterday below its 20-day average, today above |
| oversold | RSI(14) under 30 |
| oversold_bounce | RSI under 30 yesterday and a higher close today |

Filters: `--min-price` (₹100) and `--min-turnover-cr`, last day's close x
volume in ₹ crore (25). Stocks in the NSE F&O ban period are marked `F&O BAN`:
no new F&O positions in them today.

## Sources

| data | from |
| --- | --- |
| F&O list, lot sizes | `nsearchives.nseindia.com/content/fo/fo_mktlots.csv` |
| Nifty 500 | `nsearchives.nseindia.com/content/indices/ind_nifty500list.csv` |
| F&O ban list | `nsearchives.nseindia.com/content/fo/fo_secban.csv` |
| prices | Yahoo `.NS` and `^NSEI`, `^NSEBANK`, `^BSESN`, `^INDIAVIX`, about 15 minutes late |

## Steps

1. Morning (before 09:15): `levels` for the brief, then `daily`. Say the top
   names with their setups in one line each, and any ban-list names.
2. After 09:35: `orb` on the watchlist. One name at a time goes to trader-entry.
3. Say plainly that the data is delayed and a setup is not a reason to trade.

## Safety

- Education and tooling, not financial advice. A scan is a list to look at, not a buy list.
- Nothing here places an order.
