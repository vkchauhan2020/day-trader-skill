---
name: trader-insider
description: >-
  Insider and big-money tracker for NSE stocks. Reads the SEBI PIT
  (Prohibition of Insider Trading) disclosures filed with NSE for your names:
  who traded (promoter, promoter group, director, KMP, relative), buy or sell,
  how (market, off market, gift, pledge creation or release), shares, value
  in rupee crore, holding before and after, trade date and filing date. Marks
  market buys and sells by promoters, directors and KMP, and pledges. Also
  lists the last trading day's NSE bulk and block deals for your names or the
  biggest overall (mutual funds, FPIs, promoters). Use when the user says
  "promoter buying", "insider trading disclosures", "kisne shares kharide",
  "bulk deals", "block deal", "pledge", or when a stock moves on no news.
argument-hint: "[pit SYM... | deals [--all] | new]"
---

# trader-insider (India)

Replaces the original pack's US Congress tracker with India's own public
records of who is buying and selling: SEBI PIT disclosures and NSE bulk and
block deals.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/insider.py" pit RELIANCE INFY
python3 "${CLAUDE_SKILL_DIR}/insider.py" new                 # unseen PIT items for the watchlist
python3 "${CLAUDE_SKILL_DIR}/insider.py" deals               # bulk/block deals in your names
python3 "${CLAUDE_SKILL_DIR}/insider.py" deals --all --top 10
```

Sources: `https://www.nseindia.com/api/corporates-pit?index=equities&symbol=...`
and `https://nsearchives.nseindia.com/content/equities/bulk.csv` / `block.csv`.

## How to read it

| mark | meaning |
| --- | --- |
| `**` | a market purchase or sale by a promoter, promoter group member, director or KMP: the trades that carry information |
| `PL` | a pledge created or released: a promoter pledging more shares is a risk flag |
| (none) | gifts, off-market transfers, relatives, ESOPs: usually housekeeping |

A bulk deal is 0.5% or more of the company's shares in one day by one
client; a block deal goes through the separate block window. A buy and a
sell of the same size by the same client the same day is usually a
transfer, not a view.

## Steps

1. Run `pit` for the name, lead with any `**` or `PL` rows: who, which way,
   how much in crore, the holding change, and when it was filed.
2. Run `deals` and say who the big buyers and sellers were.
3. Say the timing plainly: PIT filings arrive up to 2 trading days after the
   trade; a deal list is yesterday's.

## Safety

- Education and tooling, not financial advice. Copying insiders is not a strategy: they sell for many reasons.
- Nothing here places an order.
