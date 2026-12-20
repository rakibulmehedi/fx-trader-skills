#!/usr/bin/env python3
"""fx-entry-exit: session opening-range breakout plan for London and New York. Prints a plan; never places anything.

Range = the first N minutes of the session. Trigger = the first COMPLETED bar that closes beyond the range (a wick
does not count), in either direction. Stop: or-mid, or-opposite, price:X, pct:P or atr:K (14-bar ATR). Target: an R
multiple or a price. A hard time-stop ends the plan.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

# ---- shared helpers (duplicated in every skill on purpose: each skill folder is self-contained) ----
USER_AGENT = "fx-trader-skills/1.0 (+https://github.com/rakibulmehedi/fx-trader-skills)"
SYMBOL_RE = re.compile(r"^[A-Za-z0-9=.\-#_]{1,20}$")
BASE_STEP = timedelta(minutes=5)


@dataclass(frozen=True)
class Bar:
    """One bar: UTC open time, bid OHLC, spread (ask minus bid) in price units."""

    t: datetime
    o: float
    h: float
    l: float
    c: float
    spread: float = 0.0


def valid_symbol(symbol: str) -> str:
    if not SYMBOL_RE.match(symbol or ""):
        raise ValueError(f"invalid symbol {symbol!r}: use letters, digits and = . - # _ (max 20)")
    return symbol


def _decimals(text: str) -> int:
    return len(text.split(".")[1]) if "." in text else 0


def parse_mt5_csv(text: str, point: float | None = None, utc_offset_hours: float = 0.0) -> list[Bar]:
    """Parse an MT5 'Export Bars' CSV (tab or comma separated). Times are shifted by -utc_offset_hours to UTC.
    The <SPREAD> column is in points; `point` converts it to price units (default: 10^-digits of the prices)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("empty CSV")
    delim = "\t" if "\t" in lines[0] else ","
    head = [h.strip().strip("<>").upper() for h in lines[0].split(delim)]
    need = ["DATE", "TIME", "OPEN", "HIGH", "LOW", "CLOSE"]
    if any(n not in head for n in need):
        raise ValueError("CSV header must contain <DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> (MT5 Export Bars)")
    col = {n: head.index(n) for n in head}
    rows, digits = [], 0
    for ln in lines[1:]:
        f = [x.strip() for x in ln.split(delim)]
        digits = max(digits, _decimals(f[col["OPEN"]]), _decimals(f[col["CLOSE"]]))
        rows.append(f)
    pt = point if point is not None else 10.0 ** -digits
    shift = timedelta(hours=utc_offset_hours)
    bars = []
    for f in rows:
        d, tm = f[col["DATE"]].replace(".", "-"), f[col["TIME"]]
        if len(tm) == 5:
            tm += ":00"
        t = datetime.fromisoformat(f"{d}T{tm}") - shift
        sp = float(f[col["SPREAD"]]) * pt if "SPREAD" in col and f[col["SPREAD"]] != "" else 0.0
        bars.append(Bar(t.replace(tzinfo=timezone.utc), float(f[col["OPEN"]]), float(f[col["HIGH"]]),
                        float(f[col["LOW"]]), float(f[col["CLOSE"]]), sp))
    bars.sort(key=lambda b: b.t)
    return bars


def parse_yahoo(payload: dict, spread: float = 0.0) -> list[Bar]:
    """Turn a Yahoo chart payload into bars. Rows with missing values are dropped, never filled."""
    res = (payload.get("chart") or {}).get("result")
    if not res:
        err = (payload.get("chart") or {}).get("error")
        raise ValueError(f"Yahoo returned no data: {err}")
    r = res[0]
    q = r["indicators"]["quote"][0]
    out = []
    for i, ts in enumerate(r.get("timestamp") or []):
        vals = [q[k][i] for k in ("open", "high", "low", "close")]
        if any(v is None for v in vals):
            continue
        out.append(Bar(datetime.fromtimestamp(ts, timezone.utc), *map(float, vals), spread))
    return out


def fetch_yahoo(symbol: str, spread: float = 0.0, interval: str = "5m", rng: str = "60d") -> list[Bar]:
    valid_symbol(symbol)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval={interval}&range={rng}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return parse_yahoo(json.load(resp), spread)


def add_data_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("data (UTC)")
    g.add_argument("--csv", help="MT5 'Export Bars' CSV (tab or comma separated)")
    g.add_argument("--yahoo", metavar="SYMBOL", help="Yahoo symbol, e.g. EURUSD=X, USDJPY=X, GC=F (unofficial, can lag)")
    g.add_argument("--spread", type=float, default=0.0, help="fixed spread in price units (Yahoo has none)")
    g.add_argument("--point", type=float, help="price value of one point, to convert the CSV <SPREAD> column")
    g.add_argument("--utc-offset", type=float, default=0.0, help="hours the CSV times are ahead of UTC (broker server time)")


def load_bars(args) -> list[Bar]:
    if bool(args.csv) == bool(args.yahoo):
        raise ValueError("give exactly one of --csv PATH or --yahoo SYMBOL")
    if args.csv:
        with open(args.csv, encoding="utf-8-sig") as fh:
            return parse_mt5_csv(fh.read(), args.point, args.utc_offset)
    return fetch_yahoo(args.yahoo, args.spread)


def parse_when(text: str | None) -> datetime | None:
    if not text:
        return None
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
# ---- end shared helpers ----


def nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def us_dst(d: date) -> bool:
    """US daylight time: second Sunday of March through the day before the first Sunday of November (2:00 local)."""
    return nth_sunday(d.year, 3, 2) <= d < nth_sunday(d.year, 11, 1)


def session_open(session: str, d: date) -> datetime:
    """UTC open of the session on day d. London is fixed at 07:00 UTC; New York is 08:00 New York time."""
    if session == "london":
        h = 7
    elif session == "ny":
        h = 12 if us_dst(d) else 13
    else:
        raise ValueError("session must be london or ny")
    return datetime(d.year, d.month, d.day, h, 0, tzinfo=timezone.utc)


def atr(bars: list[Bar], n: int = 14) -> float:
    """Mean true range of the last n bars (needs n+1 bars)."""
    if len(bars) < n + 1:
        raise ValueError(f"atr needs {n + 1} bars, have {len(bars)}")
    trs = [max(b.h - b.l, abs(b.h - p.c), abs(b.l - p.c)) for p, b in zip(bars[-n - 1:-1], bars[-n:])]
    return sum(trs) / n


def stop_for(spec: str, side: str, entry: float, hi: float, lo: float, bars_to_trigger: list[Bar]) -> float:
    kind, _, val = spec.partition(":")
    if kind == "or-mid":
        return (hi + lo) / 2
    if kind == "or-opposite":
        return lo if side == "buy" else hi
    if kind == "price":
        return float(val)
    if kind == "pct":
        return entry * (1 - float(val) / 100) if side == "buy" else entry * (1 + float(val) / 100)
    if kind == "atr":
        d = float(val) * atr(bars_to_trigger)
        return entry - d if side == "buy" else entry + d
    raise ValueError("stop must be or-mid, or-opposite, price:X, pct:P or atr:K")


def plan(bars: list[Bar], session: str, day: date, range_min: int, stop_spec: str, target_r: float | None,
         target_price: float | None, time_stop_min: int, now: datetime, spread_override: float | None = None) -> dict:
    step = min(b2.t - b1.t for b1, b2 in zip(bars, bars[1:]))
    done = [b for b in bars if b.t + step <= now]  # completed bars only
    start = session_open(session, day)
    end = start + timedelta(minutes=range_min)
    out = {"session": session, "session_open_utc": start.isoformat(), "range_minutes": range_min, "status": None}
    if now < start:
        out["status"] = "session_not_open_yet"
        return out
    rng = [b for b in done if start <= b.t < end]
    need = range_min * 60 // int(step.total_seconds())
    if now < end or len(rng) < need:
        out["status"] = "range_forming" if now < end else "range_incomplete_missing_bars"
        return out
    hi, lo = max(b.h for b in rng), min(b.l for b in rng)
    out.update(range_high=hi, range_low=lo)
    after = [b for b in done if b.t >= end]
    trig = next((b for b in after if b.c > hi or b.c < lo), None)
    if trig is None:
        out["status"] = "waiting_no_completed_bar_closed_outside_the_range"
        return out
    side = "buy" if trig.c > hi else "sell"
    spread = spread_override if spread_override is not None else trig.spread
    entry = trig.c + spread if side == "buy" else trig.c  # a buy fills at the ask, a sell at the bid
    history = [b for b in done if b.t <= trig.t]
    stop = stop_for(stop_spec, side, entry, hi, lo, history)
    if (side == "buy" and stop >= entry) or (side == "sell" and stop <= entry):
        raise ValueError(f"the stop {stop:.5g} is on the wrong side of the {side} entry {entry:.5g}")
    risk = abs(entry - stop)
    if risk < 2 * spread:
        raise ValueError(f"risk {risk:.5g} is smaller than 2x the spread ({2 * spread:.5g}): the stop is too tight")
    if target_price is not None:
        target = target_price
        if (side == "buy" and target <= entry) or (side == "sell" and target >= entry):
            raise ValueError("the target is on the wrong side of the entry")
    else:
        target = entry + (target_r or 2.0) * risk if side == "buy" else entry - (target_r or 2.0) * risk
    deadline = trig.t + step + timedelta(minutes=time_stop_min)
    out.update(status="triggered" if now < deadline else "plan_expired_time_stop_passed", side=side,
               trigger_bar_open_utc=trig.t.isoformat(), trigger_close=trig.c, spread=spread, entry=entry, stop=stop,
               target=target, risk=risk, reward_risk=round(abs(target - entry) / risk, 2),
               time_stop_utc=deadline.isoformat())
    return out


def render(p: dict) -> str:
    if p["status"] in ("session_not_open_yet", "range_forming", "range_incomplete_missing_bars",
                       "waiting_no_completed_bar_closed_outside_the_range"):
        extra = f"  range {p['range_low']:.5g} - {p['range_high']:.5g}" if "range_high" in p else ""
        return f"{p['session'].upper()} open {p['session_open_utc']}: {p['status']}{extra}"
    return "\n".join([
        f"{p['session'].upper()} opening-range plan ({p['status']})",
        f"Range {p['range_minutes']} min: {p['range_low']:.5g} - {p['range_high']:.5g}",
        f"Trigger: completed bar {p['trigger_bar_open_utc']} closed {p['trigger_close']:.5g} -> {p['side'].upper()} idea",
        f"Entry ref {p['entry']:.5g} | stop {p['stop']:.5g} | target {p['target']:.5g} | {p['reward_risk']}R | "
        f"risk {p['risk']:.5g} (spread {p['spread']:.5g})",
        f"Hard time-stop: {p['time_stop_utc']} UTC. If it is reached, the plan is void.",
        "A plan to study, not an order and not advice. Nothing is placed."])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Opening-range breakout plan (analysis only; no orders).")
    add_data_args(ap)
    ap.add_argument("--session", required=True, choices=["london", "ny"])
    ap.add_argument("--date", help="UTC day YYYY-MM-DD (default: day of the last bar)")
    ap.add_argument("--range-minutes", type=int, default=15)
    ap.add_argument("--stop", default="or-mid", help="or-mid | or-opposite | price:X | pct:P | atr:K")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--target-r", type=float, help="target as a multiple of risk (default 2)")
    g.add_argument("--target-price", type=float)
    ap.add_argument("--time-stop-minutes", type=int, default=180, help="hard time-stop after the trigger bar closes")
    ap.add_argument("--now", help="ISO UTC time to treat as now (default: the clock)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        bars = load_bars(a)
        if len(bars) < 3:
            raise ValueError("not enough bars")
        day = date.fromisoformat(a.date) if a.date else bars[-1].t.date()
        now = parse_when(a.now) or datetime.now(timezone.utc)
        p = plan(bars, a.session, day, a.range_minutes, a.stop, a.target_r, a.target_price, a.time_stop_minutes, now,
                 a.spread if a.yahoo else None)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(p, indent=2) if a.json else render(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
