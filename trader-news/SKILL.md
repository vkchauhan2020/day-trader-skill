---
name: trader-news
description: >-
  Corporate news tracker for NSE stocks. Pulls each watched company's own
  exchange announcements from NSE (results, board meetings, dividends and
  record dates, acquisitions, joint ventures and subsidiaries, order wins,
  pledges, SEBI and court matters, management changes, credit ratings, fund
  raising, insider/SAST filings), tags and de-duplicates them, shows only
  what you have not seen, newest first in IST, with the filing link, and
  flags names moving 3% or more against yesterday's close. Reads the names
  from the scanner's watchlist, the plan and open positions, or --tickers.
  Use when the user says "any news on RELIANCE", "koi announcement", "results
  kab hai", "what's new on my watchlist", "why is this stock moving", or
  before /trader-entry on a stock.
argument-hint: "[--tickers RELIANCE,INFY] [--days 2] [--all]"
---

# trader-news (India)

The exchange filing is the source. A headline elsewhere is a lead; the
company's own NSE announcement is what it actually said.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py"                               # watchlist + plan + positions
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers RELIANCE,INFY --days 5
python3 "${CLAUDE_SKILL_DIR}/news.py" --all --json
```

Source: `https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=...`
(NSE's public site; attachment links point at NSE's archive host
`nsearchives.nseindia.in`). Moves: Yahoo, delayed. For index-level news
(RBI, Budget, US CPI, FOMC, FII flows) use web search with dated sources.

## Steps

1. Run it. Lead with any `MOVE` line, then the new announcements by name:
   time, tags, subject, one line of the text, the link.
2. For results, deals, SEBI matters or pledges on a name you plan to trade,
   open the filing and say what it says before anything else.
3. On a results day for an index heavyweight, tell the Market Analyst: it can
   change the day's classification.

## Example (live, 22-24 Dec 2026)

```
2026-12-24 20:59  NSE:INFY         [deal] General Updates
      Infosys Limited has informed the Exchange about stepdown majority owned subsidiary ...
2026-12-22 21:35  NSE:RELIANCE     [rating] Credit Rating
```

## Safety

- Education and tooling, not financial advice. News is a lead, not a signal.
- Nothing here places an order.
