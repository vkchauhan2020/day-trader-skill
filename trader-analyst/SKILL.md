---
name: trader-analyst
description: >-
  Quarterly results reader for NSE-listed companies. Pulls the company's own
  financial results as filed with NSE (the XBRL behind each filing, Ind-AS:
  both the older results filings and SEBI's integrated filings from 2025),
  and prints the last five quarters in rupee crore: revenue from operations,
  EBITDA (PBT + finance costs + D&A - other income), PAT, EPS, EBITDA and
  PAT margins, with YoY and QoQ changes and a few plain "what changed"
  lines. Consolidated by default, standalone on request. Use when the user
  says "RELIANCE ke results", "how did INFY do this quarter", "quarterly
  numbers", "revenue growth", "margins", "earnings", or before trading a
  stock around its results.
argument-hint: "[TICKER ...] [--standalone] [--quarters N]"
---

# trader-analyst (India)

The filing is the source: numbers come from the XBRL the company filed with
NSE, not from a news summary.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE
python3 "${CLAUDE_SKILL_DIR}/facts.py" INFY TCS --standalone
python3 "${CLAUDE_SKILL_DIR}/facts.py" HDFCBANK --quarters 8 --json
```

Sources: `https://www.nseindia.com/api/integrated-filing-results` (2025 on) and
`https://www.nseindia.com/api/corporates-financial-results` (earlier), each
linking an XBRL file on NSE's archive host.

## Steps

1. Run it. Read the table to the user in plain words: the latest quarter's
   revenue and PAT with YoY and QoQ, and the margin trend.
2. Say what the numbers do not show: one-offs (exceptional items are left
   in), guidance, the management call. Transcripts are not fetched; the user
   can paste one.
3. EPS is as filed; a bonus or split between quarters changes it.
4. Banks, NBFCs and insurers file different lines: where a tag is missing it
   says n/a rather than guessing.

## Example (live, as filed)

```
NSE:RELIANCE quarterly results (consolidated, ₹ crore)
quarter        revenue      EBITDA*          PAT      EPS  EBITDA%     PAT%
Sep-2026       332,861       56,616       29,550    18.88     17.0      8.9
Jun-2026       311,850       47,517       23,196    15.48     15.2      7.4
  Revenue Sep-2026 +28.6% YoY, +6.7% QoQ
```

## Safety

- Education and tooling, not financial advice. Results describe the past.
- Nothing here places an order.
