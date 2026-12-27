"""India market basics shared by every trader-* skill. Standard library only.

Source of truth is common/india.py; `python3 common/sync.py` copies it into each
skill folder so a skill still works when it is installed on its own.

Clock: India Standard Time, UTC+05:30, no daylight saving.
Session: NSE/BSE equity and F&O 09:15-15:30, pre-open 09:00-09:15.
Holidays: NSE F&O circulars NSE/FAOP/71777 (2026) and NSE/FAOP/78112 (2027).
"""

import datetime
import math
import re
import sys

# "₹" must print on a Windows console (cp1252) too.
for _s in (sys.stdout, sys.stderr):
    try:
        if (getattr(_s, "encoding", "") or "").lower() not in ("utf-8", "utf8"):
            _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

IST_OFFSET = datetime.timedelta(hours=5, minutes=30)
PRE_OPEN = datetime.time(9, 0)
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
SESSION_MINUTES = 375            # 09:15 to 15:30
TICK = 0.05                      # NSE/BSE tick for options and most stocks

# Weekday trading holidays (equity and F&O). Weekend holidays are left out:
# the weekend check already closes those days.
NSE_HOLIDAYS = {
    # NSE/FAOP/71777, 12 Dec 2025
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
    # NSE/FAOP/78112, 22 Dec 2026
    "2027-01-26": "Republic Day",
    "2027-03-10": "Id-Ul-Fitr (Ramadan Eid)",
    "2027-03-22": "Holi",
    "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2027-04-15": "Shri Ram Navami",
    "2027-04-19": "Shri Mahavir Jayanti",
    "2027-05-17": "Bakri Id",
    "2027-06-16": "Muharram",
    "2027-10-29": "Diwali Laxmi Pujan (Muhurat trading, timing notified later)",
}
CALENDAR_YEARS = (2026, 2027)

# Index underlyings. Yahoo symbols are for delayed history only; Dhan ids are
# overridable in config ("dhan_ids") and checked against the scrip master.
INDICES = {
    "NIFTY": {"yahoo": "^NSEI", "exchange": "NSE", "dhan_id": 13, "strike_step": 50},
    "BANKNIFTY": {"yahoo": "^NSEBANK", "exchange": "NSE", "dhan_id": 25, "strike_step": 100},
    "FINNIFTY": {"yahoo": "NIFTY_FIN_SERVICE.NS", "exchange": "NSE", "dhan_id": 27, "strike_step": 50},
    "SENSEX": {"yahoo": "^BSESN", "exchange": "BSE", "dhan_id": 51, "strike_step": 100},
}
INDIA_VIX = "^INDIAVIX"

SYMBOL = re.compile(r"^(?:(NSE|BSE):)?([A-Z0-9][A-Z0-9&\-]{0,19})$")
HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class IndiaError(Exception):
    pass


# ---------------------------------------------------------------- clock

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)


def to_ist(utc):
    """Naive UTC -> naive IST."""
    return utc.replace(tzinfo=None) + IST_OFFSET


def ist_to_utc(local):
    return local.replace(tzinfo=None) - IST_OFFSET


def parse_now(text):
    """ISO time -> naive UTC. A time without an offset is India time (IST)."""
    if not text:
        return now_utc()
    t = str(text).strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise IndiaError("--now wants a time like \"2026-12-28 10:15\" (IST) or ...Z (UTC)")
    if dt.tzinfo is None:
        return ist_to_utc(dt)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_hhmm(value, key="time"):
    """"09:30" -> time(9, 30); None or "" -> None (that bound is off)."""
    if value in (None, "", False):
        return None
    m = HHMM.match(str(value).strip())
    if not m:
        raise IndiaError("%s must be an IST time like \"09:30\", got %r" % (key, value))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def stamp(ist):
    return ist.strftime("%a %Y-%m-%d %H:%M IST")


# ---------------------------------------------------------------- calendar

def trading_day(d, strict=True):
    """(is_trading_day, reason). Weekends and the NSE holiday list.
    strict: a year outside the list raises, so a missing holiday is never
    silently treated as a trading day."""
    if d.weekday() >= 5:
        return False, "weekend"
    if d.year not in CALENDAR_YEARS:
        if strict:
            raise IndiaError("the NSE holiday list covers %s only; add %d from the NSE circular"
                             % (" and ".join(map(str, CALENDAR_YEARS)), d.year))
        return True, "holiday list unknown for %d" % d.year
    name = NSE_HOLIDAYS.get(d.isoformat())
    if name:
        return False, "NSE holiday: " + name
    return True, ""


def previous_trading_day(d, strict=True):
    d -= datetime.timedelta(days=1)
    for _ in range(15):
        if trading_day(d, strict)[0]:
            return d
        d -= datetime.timedelta(days=1)
    raise IndiaError("no trading day in the 15 days before %s" % d)


def next_trading_day(d, strict=True):
    d += datetime.timedelta(days=1)
    for _ in range(15):
        if trading_day(d, strict)[0]:
            return d
        d += datetime.timedelta(days=1)
    raise IndiaError("no trading day in the 15 days after %s" % d)


def market_status(ist, strict=True):
    """("open" | "pre-open" | "closed", reason)."""
    ok, why = trading_day(ist.date(), strict)
    if not ok:
        return "closed", why
    t = ist.time()
    if PRE_OPEN <= t < OPEN:
        return "pre-open", "pre-open session 09:00-09:15"
    if OPEN <= t < CLOSE:
        return "open", "regular session 09:15-15:30"
    return "closed", "outside 09:15-15:30"


def session_bounds(d):
    """(open, close) as naive IST datetimes for a trading day."""
    return datetime.datetime.combine(d, OPEN), datetime.datetime.combine(d, CLOSE)


# ---------------------------------------------------------------- symbols

def parse_symbol(text):
    """"NSE:RELIANCE" / "reliance" / "NIFTY" -> (exchange, symbol, is_index)."""
    raw = str(text or "").strip().upper()
    if raw in INDICES:
        return INDICES[raw]["exchange"], raw, True
    m = SYMBOL.match(raw)
    if not m:
        raise IndiaError("not an NSE/BSE symbol: %r (use RELIANCE, NSE:RELIANCE or NIFTY)" % text)
    exch, sym = m.group(1) or "NSE", m.group(2)
    if sym in INDICES:
        return INDICES[sym]["exchange"], sym, True
    return exch, sym, False


def yahoo_symbol(text):
    if str(text or "").strip().upper() in ("INDIAVIX", "INDIA VIX", INDIA_VIX):
        return INDIA_VIX
    exch, sym, is_index = parse_symbol(text)
    if is_index:
        return INDICES[sym]["yahoo"]
    return sym + (".BO" if exch == "BSE" else ".NS")


def display(text):
    exch, sym, is_index = parse_symbol(text)
    return sym if is_index else "%s:%s" % (exch, sym)


# ---------------------------------------------------------------- options

def strike_step(index, cfg=None):
    steps = (cfg or {}).get("strike_steps") or {}
    if index in steps:
        return float(steps[index])
    if index in INDICES:
        return float(INDICES[index]["strike_step"])
    raise IndiaError("no strike step for %s: set \"strike_steps\" in the config" % index)


def atm_strike(spot, step):
    return round(float(spot) / step) * step


def pick_strike(spot, step, side, offset=0):
    """ATM plus `offset` strikes in the direction of the trade.
    side CE: offset +1 is one strike out of the money (higher); PE the reverse."""
    atm = atm_strike(spot, step)
    if side not in ("CE", "PE"):
        raise IndiaError("option side must be CE or PE, got %r" % side)
    if abs(int(offset)) > 1:
        raise IndiaError("strike must be ATM or one strike either side")
    sign = 1 if side == "CE" else -1
    return atm + sign * int(offset) * step


def option_name(index, expiry, strike, side):
    """Human name, e.g. NIFTY 30-Dec-2026 26000 CE."""
    d = datetime.date.fromisoformat(str(expiry))
    s = int(strike) if float(strike).is_integer() else strike
    return "%s %s %s %s" % (index, d.strftime("%d-%b-%Y"), s, side)


# ---------------------------------------------------------------- money and ticks

def tick_floor(x, tick=TICK):
    return round(math.floor(float(x) / tick + 1e-9) * tick, 2)


def tick_ceil(x, tick=TICK):
    return round(math.ceil(float(x) / tick - 1e-9) * tick, 2)


def tick_round(x, tick=TICK):
    return round(math.floor(float(x) / tick + 0.5 + 1e-9) * tick, 2)


def inr(x, decimals=2):
    """Indian digit grouping: 1234567.5 -> "₹12,34,567.50"; whole rupees drop .00."""
    v = float(x)
    neg = v < 0
    v = abs(v)
    whole = int(v)
    frac = ("%.*f" % (decimals, v - whole))[1:] if decimals else ""
    if frac and frac[1:] == "0" * decimals:
        frac = ""
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return ("-" if neg else "") + "₹" + s + frac


# ---------------------------------------------------------------- costs

# Approximate statutory charges, configurable under "costs" in config.json.
# Check your broker's current schedule; these change with SEBI/exchange circulars.
DEFAULT_COSTS = {
    "model": "flat_per_lot",          # "flat_per_lot" (Options Desk paper rule) or "itemised"
    "flat_per_lot_inr": 120.0,        # round trip per lot, all-in
    "brokerage_per_order_inr": 20.0,
    "stt_option_sell_pct": 0.1,       # on sell premium
    "stt_equity_intraday_sell_pct": 0.025,
    "exchange_option_pct": 0.03503,   # NSE options, on premium turnover
    "exchange_equity_pct": 0.00297,
    "sebi_per_crore_inr": 10.0,
    "stamp_buy_option_pct": 0.003,
    "stamp_buy_equity_intraday_pct": 0.003,
    "gst_pct": 18.0,
}


def round_trip_costs(buy_value, sell_value, lots=1, option=True, cfg=None):
    """Costs in rupees for one buy and one sell."""
    c = dict(DEFAULT_COSTS)
    c.update((cfg or {}).get("costs") or {})
    if c["model"] == "flat_per_lot":
        return round(float(c["flat_per_lot_inr"]) * max(int(lots), 1), 2)
    turnover = float(buy_value) + float(sell_value)
    brokerage = 2 * float(c["brokerage_per_order_inr"])
    if option:
        stt = float(sell_value) * c["stt_option_sell_pct"] / 100
        exch = turnover * c["exchange_option_pct"] / 100
        stamp_d = float(buy_value) * c["stamp_buy_option_pct"] / 100
    else:
        stt = float(sell_value) * c["stt_equity_intraday_sell_pct"] / 100
        exch = turnover * c["exchange_equity_pct"] / 100
        stamp_d = float(buy_value) * c["stamp_buy_equity_intraday_pct"] / 100
    sebi = turnover * c["sebi_per_crore_inr"] / 1e7
    gst = (brokerage + exch + sebi) * c["gst_pct"] / 100
    return round(brokerage + stt + exch + sebi + stamp_d + gst, 2)


def lots_for_risk(max_loss, lot_size, entry, stop):
    """floor(max_loss / (lot_size x (entry - stop))). 0 means no trade."""
    per_unit = float(entry) - float(stop)
    if per_unit <= 0 or int(lot_size) <= 0:
        return 0
    return int(math.floor(float(max_loss) / (int(lot_size) * per_unit) + 1e-9))
