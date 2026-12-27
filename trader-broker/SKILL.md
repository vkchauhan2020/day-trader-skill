---
name: trader-broker
description: >-
  Manual order ticket for NSE/BSE. Turns an order that passed trader-risk into
  a plain ticket the user types into their own broker app (Kotak Neo, Dhan,
  Zerodha or any other): exchange, contract, BUY or SELL, lots and quantity,
  LIMIT price, product, the stop and targets to set after the fill, and the
  max loss in rupees. It never sends an order and never talks to a broker:
  there is no order API or connector in this pack. Records the user's
  explicit yes for one ticket at a time (refuses "ok", "sure", "yes to all"
  and a yes with a different number), then the placement, the fills and the
  realised P&L that feeds the day stop and profit lock. Builds an exit ticket
  to be flat by 15:15 IST. Use when the user says "give me the ticket", "order
  ticket", "kaise place karun", "I placed it", "filled at", "exit ticket",
  "flatten", or after /trader-risk passes.
argument-hint: "[show | approve | placed | fill | flatten | log]"
---

# trader-broker (India): manual tickets only

This skill prints tickets. The user places every order by hand in their own
broker app, as a LIMIT order. Nothing in this pack can place, modify or cancel
an order: no broker connector, no order API, no stored credentials.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py" show                                   # every ticket, READY or not
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --index 1 --reply "yes"        # the user's words, verbatim
python3 "${CLAUDE_SKILL_DIR}/ticket.py" decline --index 1
python3 "${CLAUDE_SKILL_DIR}/ticket.py" placed --index 1 --order-id 2412280001234
python3 "${CLAUDE_SKILL_DIR}/ticket.py" fill --index 1 --qty 65 --price 100.50
python3 "${CLAUDE_SKILL_DIR}/ticket.py" flatten --contract "NIFTY 2026-12-29 26000 CE" --price 128.40
python3 "${CLAUDE_SKILL_DIR}/ticket.py" fill --contract "NIFTY 2026-12-29 26000 CE" --side SELL --qty 65 --price 128.40
python3 "${CLAUDE_SKILL_DIR}/ticket.py" log
```

## When a ticket is READY

All of these, today (IST):

1. trader-risk PASSed this exact order (matched by fingerprint in
   `trader/state/risk.json`). Any edit means a new check.
2. Nobody has said yes or no to it yet.

## Steps

1. Run `ticket.py show` and show the user the ticket exactly as printed.
2. Ask for a yes for that one ticket. Record the reply word for word with
   `approve`. Only a reply that starts with "yes" (or "haan") counts. A batch
   yes, a question, a condition, or a number that does not match the ticket
   is refused: show the ticket and ask again.
3. The user places the LIMIT order in their app. When they say so, record it
   with `placed`. If it is not filled by the plan's `valid_until`, they cancel
   it in the app.
4. When it fills, record the fill price with `fill`. Then remind the user to
   set the stop (and targets) in the app if their broker supports it, or to
   watch the alert from trader-alerts.
5. To exit, build the SELL ticket with `flatten`, run trader-risk (an exit is
   never blocked by a day limit), show it, get a yes, and record the sell
   fill. The realised P&L after estimated costs goes into the day limits.

## Example

```
TICKET 1 of 1, PAPER (do not place, or place in a paper account)
  Exchange    NFO
  Contract    NIFTY 29-Dec-2026 26000 CE
  Side        BUY
  Quantity    1 lots x 65 = 65
  Order type  LIMIT 100.00, MIS, DAY
  After fill  stop 70.00, T1 150.00, T2 180.00
  Max loss    ₹1,950 at the stop
  READY: trader-risk PASS, waiting for your yes
  Reply "yes" for this one ticket, or "no" to skip it.
  Nothing is sent by Claude: you enter it in your broker app yourself.
```

## What it never does

It never sends an order, never asks for or stores a broker login, password,
TOTP or token, never treats silence or "ok" as a yes, and never approves more
than one ticket per yes.

## Safety

- Education and tooling, not financial advice. A ticket is a record of a rules-checked plan, not a recommendation.
- Paper mode by default (`"paper": true`); only the user switches it.
- Every ticket needs a trader-risk PASS for that exact order today and the user's explicit yes in the chat.
- Market orders are not offered for entries: LIMIT only.
