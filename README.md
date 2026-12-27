# The Day Trader skill, India edition

11 Claude skills for intraday trading on NSE/BSE: NIFTY, BANKNIFTY and SENSEX
long options (buy CE / buy PE) and NSE stocks. India Standard Time, the NSE
holiday calendar, lots, the 0.05 tick, rupees with Indian digit grouping, the
NSE F&O ban list and SEBI disclosures.

This is a port of [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)
(MIT), rebuilt for the Indian market. The structure and the ideas (scan, time the
entry, fix the exit first, replay before you risk money, a hard risk gate and
your explicit yes) are the original's; the data, clock, rules and order model
are India's.

**Nothing in this pack can place an order.** There is no broker order API and
no broker connector. trader-broker prints a ticket; you type the LIMIT order
into your own broker app yourself. Paper mode is the default.

## The flow

```
scanner -> news / insider / analyst -> entry -> exit -> timemachine -> budget -> risk -> broker (ticket) -> alerts
```

| skill | what it does |
| --- | --- |
| trader-scanner | F&O stock list and Nifty 500 from NSE's own files; daily setups; 09:15-09:30 ORB; NIFTY/BANKNIFTY/SENSEX/India VIX levels and the 0.58% gap limits |
| trader-news | each company's NSE corporate announcements, tagged (results, deals, pledges, SEBI, rating ...), unseen only |
| trader-insider | SEBI PIT insider disclosures (promoter/director market trades, pledges) and NSE bulk/block deals |
| trader-analyst | quarterly results from the XBRL filed with NSE (2025+ integrated filings too): revenue, EBITDA, PAT, EPS, margins, YoY/QoQ |
| trader-entry | ORB or level trigger on completed 5-minute bars, IST; index long -> CE, index short -> PE; stocks long only |
| trader-exit | the option plan: ATM or one strike either side, stop 25-35% under the premium, T1/T2 as R multiples, trigger, validity, 15:15 exit; NSE lot size for the expiry month |
| trader-timemachine | 10,000 replays of the rest of the session on the underlying from the last 60 days (75 bars a session), plus history |
| trader-budget | lots = floor(rupee cap / (lot size x (entry - stop))), half on expiry day; costs flat per lot or itemised (STT, exchange, SEBI, stamp, GST) |
| trader-risk | the gate: brief OK / GAP RULE, liquidity and freshness, strike band, stop band, R targets, rupee caps, day stop, profit lock, trades/day, one open position, IST window, ban list, lots and tick |
| trader-broker | manual order ticket, your explicit yes (one ticket at a time), placed, fills, realised P&L after costs, exit ticket |
| trader-alerts | NSE clock (open, pre-open, closed + which holiday); trigger, stop, targets and exit-by alerts; Telegram via the Options Desk's notify.py |

## Data

| data | source | key |
| --- | --- | --- |
| delayed bars and quotes | Yahoo (`.NS`, `^NSEI`, `^NSEBANK`, `^BSESN`, `^INDIAVIX`), about 15 min late | none |
| live bars, quotes, option chain | DhanHQ v2, read-only paths only (`common/data.py` `DHAN_READ_ONLY`) | `DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN` env vars, set by you |
| live option quotes on the Options Desk | the desk's own `options_data.py` (`optfeed` provider) | none here |
| F&O list, lot sizes, ban list, Nifty 500, bulk/block deals | `nsearchives.nseindia.com` CSVs | none |
| announcements, PIT, results | `www.nseindia.com/api/...` (files on `nsearchives.nseindia.in`) | none |
| holidays | NSE F&O circulars NSE/FAOP/71777 (2026) and NSE/FAOP/78112 (2027), in `common/india.py` | - |

A date outside 2026-2027 is an error until the holiday list is updated from
the next NSE circular. The Dhan adapter refuses any path that is not on its
read-only list before it makes a network call, and a repo test fails if an
order endpoint appears anywhere in the code.

## Install

Copy the `trader-*` folders into your skills directory (each folder works on
its own: the shared `india.py` and `data.py` are copied into every folder), or
as a Claude Code plugin:

```
/plugin marketplace add vkchauhan2020/day-trader-skill
/plugin install india-day-trader-skill@india-day-trader-skill
```

Then `cp trader-budget/config.example.json trader/config.json` and edit it.
The example config carries the Options Desk caps: ₹2,500 per trade, ₹5,000
day stop, ₹9,500 profit lock, 3 trades a day, 1 open position, entries
09:30-14:45 (14:00 on expiry day), long options only, LIMIT only.

## Development

```
python3 common/sync.py                       # copy common/india.py and common/data.py into every skill
python3 -m unittest discover -s tests -v     # standard library only
```

## Fine print

Education and tooling, not financial advice. Most individual traders in
equity derivatives lose money (SEBI's own studies). Lot sizes, charges and
holidays change by circular: the code reads lot sizes and the ban list from
NSE and treats an unknown year as an error rather than guessing. Free data
can be late or wrong; a delayed price is never a live entry.

MIT License. Original work Copyright (c) Jake Schincariol; India port by
Vivek Kumar Chauhan. See LICENSE.
