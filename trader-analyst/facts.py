#!/usr/bin/env python3
"""Quarterly results for trader-analyst, India edition. Standard library only.

Reads a company's quarterly financial results as filed with NSE (the XBRL
attached to each filing, Ind-AS taxonomy) and prints the last quarters:
revenue from operations, EBITDA (approx.), PAT, EPS, margins, QoQ and YoY.

    python3 facts.py RELIANCE                  # consolidated, last 5 quarters
    python3 facts.py INFY TCS --standalone
    python3 facts.py HDFCBANK --quarters 8 --json

Source: https://www.nseindia.com/api/corporates-financial-results (the filing
list) and the XBRL file each filing links. Values are rupees in the filing;
shown here in ₹ crore.

EBITDA here = profit before tax + finance costs + depreciation and
amortisation - other income (exceptional items left in). Banks and insurers
file a different format; their revenue lines differ and are shown as filed
where the tag exists, else "n/a". Q4 filings report the quarter (Jan-Mar) as
filed, not derived.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402
import india  # noqa: E402

TAGS = {
    "revenue": ("RevenueFromOperations", "InterestEarned", "Income"),
    "other_income": ("OtherIncome",),
    "finance": ("FinanceCosts", "InterestExpended"),
    "dep": ("DepreciationDepletionAndAmortisationExpense",),
    "pbt": ("ProfitBeforeTax", "ProfitLossBeforeTax"),
    "pat": ("ProfitLossForPeriod", "ProfitLossForThePeriod"),
    "eps": ("BasicEarningsLossPerShareFromContinuingOperations",
            "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations", "BasicEarningsPerShare"),
}
CRORE = 1e7


class AnalystError(Exception):
    pass


def facts_in(xml):
    """{tag: {context: value}} for numeric and date facts in an NSE results XBRL."""
    out = {}
    for tag, ctx, val in re.findall(r"<[\w\-]+:(\w+)\b[^>]*?contextRef=\"([^\"]+)\"[^>]*>([^<]*)</", xml):
        out.setdefault(tag, {}).setdefault(ctx, val.strip())
    return out


def quarter_context(facts, start, end):
    """The context whose reporting period is exactly this quarter (OneD by convention)."""
    starts = facts.get("DateOfStartOfReportingPeriod", {})
    ends = facts.get("DateOfEndOfReportingPeriod", {})
    for ctx, s in starts.items():
        if s == start.isoformat() and ends.get(ctx) == end.isoformat():
            return ctx
    if "OneD" in starts:
        return "OneD"
    raise AnalystError("no context for the quarter %s..%s in the XBRL" % (start, end))


def num(facts, keys, ctx):
    for k in keys:
        v = facts.get(k, {}).get(ctx)
        if v not in (None, ""):
            try:
                return float(v)
            except ValueError:
                pass
    return None


def quarter_row(xml, start, end):
    f = facts_in(xml)
    ctx = quarter_context(f, start, end)
    row = {k: num(f, keys, ctx) for k, keys in TAGS.items()}
    row["start"], row["end"] = start.isoformat(), end.isoformat()
    if None not in (row["pbt"], row["finance"], row["dep"]):
        row["ebitda"] = row["pbt"] + row["finance"] + row["dep"] - (row["other_income"] or 0)
    else:
        row["ebitda"] = None
    return row


def _filed(text):
    try:
        return datetime.datetime.strptime(str(text).strip().title(), "%d-%b-%Y %H:%M:%S")
    except ValueError:
        try:
            return datetime.datetime.strptime(str(text).strip().title(), "%d-%b-%Y %H:%M")
        except ValueError:
            return datetime.datetime.min


def quarter_start(end):
    m = end.month - 2
    y = end.year
    if m <= 0:
        m, y = m + 12, y - 1
    return datetime.date(y, m, 1)


def pick_filings(old_rows, new_rows, quarters, consolidated=True):
    """Latest filing per quarter end, consolidated (or standalone), newest first.
    old_rows: corporates-financial-results (to early 2025); new_rows:
    integrated-filing-results (SEBI integrated filing, 2025 on). Same XBRL taxonomy."""
    best = {}

    def keep(start, end, url, filed):
        if end not in best or filed > best[end][2]:
            best[end] = (start, url, filed)

    want_old = "Consolidated" if consolidated else "Non-Consolidated"
    for r in old_rows or []:
        if r.get("consolidated") != want_old or not r.get("xbrl"):
            continue
        try:
            end, start = data.nse_date(r["toDate"]), data.nse_date(r["fromDate"])
        except (ValueError, KeyError):
            continue
        if (end - start).days <= 100:          # skip cumulative / annual lines
            keep(start, end, r["xbrl"], _filed(r.get("filingDate")))
    want_new = "Consolidated" if consolidated else "Standalone"
    for r in new_rows or []:
        url = r.get("xbrl") or ""
        if r.get("consolidated") != want_new or "INDAS" not in url:
            continue                            # governance filings carry no numbers
        try:
            end = data.nse_date(r["qe_Date"])
        except (ValueError, KeyError):
            continue
        keep(quarter_start(end), end, url, _filed(r.get("revised_Date") or r.get("broadcast_Date")))
    ends = sorted(best, reverse=True)[:quarters]
    return [(best[e][0], e, best[e][1]) for e in ends]


def analyse(rows):
    """Add margins and QoQ / YoY changes (rows newest first)."""
    by_end = {r["end"]: r for r in rows}
    for i, r in enumerate(rows):
        rev = r.get("revenue")
        r["ebitda_margin"] = round(100 * r["ebitda"] / rev, 1) if rev and r.get("ebitda") is not None else None
        r["pat_margin"] = round(100 * r["pat"] / rev, 1) if rev and r.get("pat") is not None else None
        prev = rows[i + 1] if i + 1 < len(rows) else None
        end = datetime.date.fromisoformat(r["end"])
        ya = by_end.get(end.replace(year=end.year - 1).isoformat())
        for k in ("revenue", "pat"):
            for label, other in (("qoq", prev), ("yoy", ya)):
                a, b = r.get(k), (other or {}).get(k)
                r["%s_%s" % (k, label)] = round(100 * (a / b - 1), 1) if a is not None and b else None
    return rows


def changes(rows):
    if not rows:
        return []
    r, out = rows[0], []
    q = datetime.date.fromisoformat(r["end"]).strftime("%b-%Y")
    for k, name in (("revenue", "Revenue"), ("pat", "PAT")):
        if r.get(k + "_yoy") is not None:
            out.append("%s %s %+.1f%% YoY%s" % (name, q, r[k + "_yoy"],
                       (", %+.1f%% QoQ" % r[k + "_qoq"]) if r.get(k + "_qoq") is not None else ""))
    if len(rows) > 1 and rows[0].get("ebitda_margin") is not None and rows[1].get("ebitda_margin") is not None:
        out.append("EBITDA margin %.1f%% vs %.1f%% last quarter" % (rows[0]["ebitda_margin"], rows[1]["ebitda_margin"]))
    return out


def cr(x):
    return "n/a" if x is None else "{:,.0f}".format(x / CRORE)


def render(sym, basis, rows):
    lines = ["NSE:%s quarterly results (%s, ₹ crore)" % (sym, basis),
             "%-9s %12s %12s %12s %8s %8s %8s" % ("quarter", "revenue", "EBITDA*", "PAT", "EPS", "EBITDA%", "PAT%")]
    for r in rows:
        q = datetime.date.fromisoformat(r["end"]).strftime("%b-%Y")
        lines.append("%-9s %12s %12s %12s %8s %8s %8s" % (
            q, cr(r["revenue"]), cr(r["ebitda"]), cr(r["pat"]), "n/a" if r["eps"] is None else "%.2f" % r["eps"],
            "n/a" if r["ebitda_margin"] is None else "%.1f" % r["ebitda_margin"],
            "n/a" if r["pat_margin"] is None else "%.1f" % r["pat_margin"]))
    lines += ["  " + c for c in changes(rows)]
    lines.append("*EBITDA = PBT + finance costs + D&A - other income, from the filed XBRL. Not financial advice.")
    return "\n".join(lines)


def run(sym, quarters, consolidated):
    old = data.nse_json("corporates-financial-results", index="equities", symbol=sym, period="Quarterly")
    new = data.nse_json("integrated-filing-results", index="equities", symbol=sym)
    old = old if isinstance(old, list) else []
    new = (new or {}).get("data") or [] if isinstance(new, dict) else []
    if not old and not new:
        raise AnalystError("NSE has no quarterly results for %s" % sym)
    picks = pick_filings(old, new, quarters, consolidated)
    basis = "consolidated" if consolidated else "standalone"
    if not picks and consolidated:
        picks, basis = pick_filings(old, new, quarters, False), "standalone (no consolidated filings)"
    out = []
    for start, end, url in picks:
        xml = data.nse_get(url).decode("utf-8", "replace")
        out.append(quarter_row(xml, start, end))
        data.polite_sleep(0.4)
    return basis, analyse(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Quarterly results from NSE XBRL filings (trader-analyst, India).")
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--quarters", type=int, default=5)
    ap.add_argument("--standalone", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    code = 0
    for t in a.tickers:
        sym = t.upper().split(":")[-1]
        try:
            basis, rows = run(sym, max(a.quarters, 5), not a.standalone)   # 5 so the YoY has its base
            rows = rows[:a.quarters]
            print(json.dumps({"symbol": sym, "basis": basis, "quarters": rows}, indent=2) if a.json
                  else render(sym, basis, rows))
        except (AnalystError, data.DataError) as e:
            print("facts.py: %s: %s" % (sym, e), file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
