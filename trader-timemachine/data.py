"""Market data for the trader-* skills, India edition. Standard library only.

Source of truth is common/data.py; `python3 common/sync.py` copies it next to
each skill script.

Providers (config "data_provider", or --source):
  yahoo    delayed (~15 min) bars and quotes from Yahoo's chart endpoint.
           No key. History and scans only; never for live entries.
  dhan     DhanHQ v2 REST, READ-ONLY. Needs DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN
           in the environment (set them yourself; never paste them in chat).
           Only the paths in DHAN_READ_ONLY can be called; anything else raises.
  optfeed  the Options Desk container's /paperclip/tools/options_data.py
           (live Kotak feed already running there; no credential here).

Every result carries "source", "as_of" (IST, ISO) and "delayed".
Nothing in this module can place, modify or cancel an order.
"""

import datetime
import gzip
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

try:
    import india
except ImportError:  # running from common/ during development
    from . import india  # type: ignore

UA = "Mozilla/5.0 (trader-skill India; personal research)"
YAHOO_HOSTS = ("query2.finance.yahoo.com", "query1.finance.yahoo.com")
DHAN_BASE = "https://api.dhan.co"
# The only Dhan paths this code will ever call. All are data reads.
DHAN_READ_ONLY = frozenset({
    "/v2/marketfeed/ltp",
    "/v2/marketfeed/ohlc",
    "/v2/marketfeed/quote",
    "/v2/charts/intraday",
    "/v2/charts/historical",
    "/v2/optionchain",
    "/v2/optionchain/expirylist",
})
OPTFEED = os.environ.get("OPTFEED_SCRIPT", "/paperclip/tools/options_data.py")


class DataError(Exception):
    pass


def _ist_iso(utc=None):
    return india.to_ist(utc or india.now_utc()).isoformat(timespec="seconds")


# ---------------------------------------------------------------- http

def http_get(url, timeout=20, headers=None):
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA, "Accept": "*/*"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return raw
    except urllib.error.HTTPError as e:
        raise DataError("HTTP %d from %s" % (e.code, url.split("?")[0]))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise DataError("network error for %s: %s" % (url.split("?")[0], e))


# ---------------------------------------------------------------- yahoo (delayed)

def yahoo_chart(symbol, rng="5d", interval="5m"):
    """Raw Yahoo chart JSON for an NSE/BSE symbol or index name."""
    ysym = india.yahoo_symbol(symbol)
    path = "/v8/finance/chart/%s?range=%s&interval=%s" % (urllib.request.quote(ysym), rng, interval)
    last = None
    for host in YAHOO_HOSTS:
        try:
            return json.loads(http_get("https://" + host + path).decode("utf-8"))
        except (DataError, ValueError) as e:
            last = e
    raise DataError("Yahoo has no chart for %s (%s): %s" % (symbol, ysym, last))


def parse_yahoo_bars(doc):
    """Yahoo chart JSON -> list of bars {t (naive IST datetime), o, h, l, c, v}."""
    try:
        res = doc["chart"]["result"][0]
    except (KeyError, IndexError, TypeError):
        err = (doc or {}).get("chart", {}).get("error") if isinstance(doc, dict) else None
        raise DataError("no chart data%s" % (": %s" % err.get("description") if err else ""))
    ts = res.get("timestamp") or []
    q = (res.get("indicators", {}).get("quote") or [{}])[0]
    out = []
    for i, t in enumerate(ts):
        o, h, l, c = (q.get(k, [None] * len(ts))[i] for k in ("open", "high", "low", "close"))
        if None in (o, h, l, c):
            continue
        v = (q.get("volume") or [0] * len(ts))[i] or 0
        out.append({"t": india.to_ist(datetime.datetime.utcfromtimestamp(t)),
                    "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": int(v)})
    return out


def yahoo_bars(symbol, rng="5d", interval="5m"):
    return {"source": "yahoo", "delayed": True, "as_of": _ist_iso(),
            "symbol": india.display(symbol), "bars": parse_yahoo_bars(yahoo_chart(symbol, rng, interval))}


def yahoo_quote(symbol):
    doc = yahoo_chart(symbol, "5d", "1d")
    meta = doc["chart"]["result"][0].get("meta", {})
    t = meta.get("regularMarketTime")
    return {"source": "yahoo", "delayed": True, "symbol": india.display(symbol),
            "ltp": meta.get("regularMarketPrice"), "prev_close": meta.get("chartPreviousClose"),
            "as_of": india.to_ist(datetime.datetime.utcfromtimestamp(t)).isoformat() if t else _ist_iso()}


# ---------------------------------------------------------------- dhan (read-only)

def _dhan_creds():
    cid, tok = os.environ.get("DHAN_CLIENT_ID"), os.environ.get("DHAN_ACCESS_TOKEN")
    if not cid or not tok:
        raise DataError("dhan provider needs DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in the environment")
    return cid, tok


def dhan_post(path, body, timeout=20):
    """POST to a READ-ONLY Dhan data path. Any other path raises before any network call."""
    if path not in DHAN_READ_ONLY:
        raise DataError("refused: %s is not a read-only data path" % path)
    cid, tok = _dhan_creds()
    req = urllib.request.Request(DHAN_BASE + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "client-id": cid, "access-token": tok, "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8")[:200]
        except Exception:
            pass
        raise DataError("Dhan HTTP %d on %s %s" % (e.code, path, detail))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise DataError("Dhan error on %s: %s" % (path, e))


def dhan_index_id(index, cfg=None):
    ids = (cfg or {}).get("dhan_ids") or {}
    if index in ids:
        return int(ids[index])
    if index in india.INDICES:
        return int(india.INDICES[index]["dhan_id"])
    raise DataError("no Dhan security id for %s: set \"dhan_ids\" in the config" % index)


def dhan_expiries(index, cfg=None):
    doc = dhan_post("/v2/optionchain/expirylist",
                    {"UnderlyingScrip": dhan_index_id(index, cfg), "UnderlyingSeg": "IDX_I"})
    return {"source": "dhan", "delayed": False, "as_of": _ist_iso(), "index": index,
            "expiries": list(doc.get("data") or [])}


def parse_dhan_chain(doc):
    """Dhan option chain -> {spot, rows: [{strike, ce:{...}, pe:{...}}]} sorted by strike."""
    data = doc.get("data") or {}
    rows = []
    for k, legs in (data.get("oc") or {}).items():
        row = {"strike": float(k)}
        for side in ("ce", "pe"):
            leg = (legs or {}).get(side) or {}
            g = leg.get("greeks") or {}
            row[side] = {"ltp": leg.get("last_price"), "bid": leg.get("top_bid_price"),
                         "ask": leg.get("top_ask_price"), "oi": leg.get("oi"), "volume": leg.get("volume"),
                         "iv": leg.get("implied_volatility"), "delta": g.get("delta"),
                         "theta": g.get("theta"), "gamma": g.get("gamma"), "vega": g.get("vega"),
                         "security_id": leg.get("security_id")}
        rows.append(row)
    rows.sort(key=lambda r: r["strike"])
    return {"spot": data.get("last_price"), "rows": rows}


def dhan_chain(index, expiry, cfg=None):
    doc = dhan_post("/v2/optionchain", {"UnderlyingScrip": dhan_index_id(index, cfg),
                                        "UnderlyingSeg": "IDX_I", "Expiry": str(expiry)})
    out = parse_dhan_chain(doc)
    out.update({"source": "dhan", "delayed": False, "as_of": _ist_iso(), "index": index, "expiry": str(expiry)})
    return out


def parse_dhan_bars(doc):
    """Dhan charts response (parallel arrays, epoch seconds) -> bars in IST."""
    d = doc.get("data", doc)
    ts = d.get("timestamp") or []
    out = []
    for i, t in enumerate(ts):
        out.append({"t": india.to_ist(datetime.datetime.utcfromtimestamp(int(t))),
                    "o": float(d["open"][i]), "h": float(d["high"][i]), "l": float(d["low"][i]),
                    "c": float(d["close"][i]), "v": int((d.get("volume") or [0] * len(ts))[i] or 0)})
    return out


def dhan_intraday(security_id, segment, instrument, interval, from_date, to_date):
    doc = dhan_post("/v2/charts/intraday", {"securityId": str(security_id), "exchangeSegment": segment,
                                            "instrument": instrument, "interval": str(interval), "oi": "false",
                                            "fromDate": str(from_date), "toDate": str(to_date)})
    return {"source": "dhan", "delayed": False, "as_of": _ist_iso(), "bars": parse_dhan_bars(doc)}


def dhan_ltp(segment_ids):
    """{"NSE_EQ": [1333], "IDX_I": [13]} -> {"NSE_EQ:1333": price, ...}."""
    doc = dhan_post("/v2/marketfeed/ltp", segment_ids)
    out = {}
    for seg, items in (doc.get("data") or {}).items():
        for sid, v in (items or {}).items():
            out["%s:%s" % (seg, sid)] = (v or {}).get("last_price")
    return {"source": "dhan", "delayed": False, "as_of": _ist_iso(), "prices": out}


# ---------------------------------------------------------------- optfeed (Options Desk container)

def optfeed(*args, timeout=60):
    """Run options_data.py with the given args. Returns {"ok", "exit", "text", "json"?}.
    Exit code 3 means NO LIVE DATA (the feed's own rule)."""
    if not os.path.exists(OPTFEED):
        raise DataError("optfeed not found at %s (only inside the Options Desk container)" % OPTFEED)
    try:
        p = subprocess.run(["python3", OPTFEED] + [str(a) for a in args],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DataError("optfeed failed: %s" % e)
    out = {"source": "optfeed", "delayed": False, "as_of": _ist_iso(), "ok": p.returncode == 0,
           "exit": p.returncode, "text": (p.stdout or "").strip(), "stderr": (p.stderr or "").strip()}
    try:
        out["json"] = json.loads(out["text"])
    except ValueError:
        pass
    if p.returncode == 3:
        out["no_live_data"] = True
    return out


# ---------------------------------------------------------------- NSE public data (no key)

NSE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/131.0 Safari/537.36")
# NSE's own API links its files on nsearchives.nseindia.in, so that host is allowed too.
NSE_HOSTS = ("www.nseindia.com", "nsearchives.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.com")
NSE_API = "https://www.nseindia.com/api/"
NSE_ARCHIVE = "https://nsearchives.nseindia.com/"


def nse_get(url, timeout=30):
    """GET from NSE's public site (JSON API, CSV archives, XBRL). Only NSE hosts."""
    host = url.split("/")[2] if "://" in url else ""
    if host not in NSE_HOSTS:
        raise DataError("refused: %s is not an NSE host" % host)
    return http_get(url, timeout, {"User-Agent": NSE_UA, "Referer": "https://www.nseindia.com/",
                                   "Accept": "application/json, text/csv, */*"})


def nse_json(path, **params):
    q = "&".join("%s=%s" % (k, urllib.request.quote(str(v))) for k, v in params.items())
    raw = nse_get(NSE_API + path + ("?" + q if q else ""))
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise DataError("NSE %s did not return JSON (blocked or changed?)" % path)


def nse_csv(path):
    """An NSE archive CSV as a list of dicts (headers and cells stripped)."""
    import csv
    import io
    text = nse_get(NSE_ARCHIVE + path).decode("utf-8", "replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    head = [h.strip() for h in rows[0]]
    return [{head[i]: c.strip() for i, c in enumerate(r) if i < len(head)}
            for r in rows[1:] if any(x.strip() for x in r)]


def nse_date(text):
    """"16-Jan-2025 20:20:21" / "31-Mar-2024" / "24-DEC-2026" -> date."""
    t = str(text or "").strip().split(" ")[0]
    return datetime.datetime.strptime(t.title(), "%d-%b-%Y").date()


def fo_ban_list():
    """Today's NSE F&O ban list -> (trade_date_text, [symbols])."""
    raw = nse_get(NSE_ARCHIVE + "content/fo/fo_secban.csv").decode("utf-8", "replace").splitlines()
    head = raw[0] if raw else ""
    syms = [ln.split(",", 1)[1].strip() for ln in raw[1:] if "," in ln]
    return head.replace("Securities in Ban For Trade Date", "").strip(" :"), syms


def fo_lot_sizes():
    """{SYMBOL: {"MMM-YY": lot}} from NSE's fo_mktlots.csv (indices and stocks)."""
    raw = nse_get(NSE_ARCHIVE + "content/fo/fo_mktlots.csv").decode("utf-8", "replace").splitlines()
    head = [h.strip() for h in raw[0].split(",")]
    out = {}
    for ln in raw[1:]:
        cells = [c.strip() for c in ln.split(",")]
        if len(cells) < 3 or not cells[1] or cells[1].upper() == "SYMBOL":
            continue
        out[cells[1].upper()] = {head[i]: int(cells[i]) for i in range(2, min(len(head), len(cells)))
                                 if cells[i].isdigit()}
    return out


# ---------------------------------------------------------------- freshness

def age_seconds(as_of_ist_iso, now_utc=None):
    t = datetime.datetime.fromisoformat(str(as_of_ist_iso))
    if t.tzinfo is not None:
        t = (t - t.utcoffset()).replace(tzinfo=None) + india.IST_OFFSET
    return (india.to_ist(now_utc or india.now_utc()) - t).total_seconds()


def require_fresh(result, max_age_s, now_utc=None):
    """Raise unless the result is live and younger than max_age_s."""
    if result.get("delayed"):
        raise DataError("NO LIVE DATA: %s is delayed" % result.get("source"))
    age = age_seconds(result["as_of"], now_utc)
    if age > max_age_s:
        raise DataError("NO LIVE DATA: %s data is %.0fs old (limit %ds)" % (result.get("source"), age, max_age_s))
    return age


def load_offline(path):
    """Read a saved JSON (optionally .gz) response, for tests and replays."""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def polite_sleep(seconds=0.4):
    time.sleep(seconds)
