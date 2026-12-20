#!/usr/bin/env python3
"""fx-scanner: scan FX/gold symbols on closes. Analysis only; it never places an order.

Per symbol (on completed bars only): 20-bar breakout / breakdown, RSI14 (Wilder) below 30 or above 70, reclaim of the
20-period moving average, and the Asian session range (00:00-07:00 UTC) with London-open breakout status.
A symbol with missing bars is rejected, never patched.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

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

ASIA_START, ASIA_END, LONDON_OPEN = 0, 7, 7  # UTC hours


def resample(bars: list[Bar], minutes: int) -> list[Bar]:
    """Aggregate base bars into `minutes` bars. Only groups that hold every base bar are kept."""
    if minutes == 5:
        return list(bars)
    if minutes % 5:
        raise ValueError("--tf must be a multiple of 5 minutes")
    need = minutes // 5
    groups: dict[datetime, list[Bar]] = {}
    for b in bars:
        key = b.t.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=(b.t.minute // minutes) * minutes) \
            if minutes < 60 else datetime.fromtimestamp((b.t.timestamp() // (minutes * 60)) * minutes * 60, timezone.utc)
        groups.setdefault(key, []).append(b)
    out = []
    for k in sorted(groups):
        g = groups[k]
        if len(g) == need:
            out.append(Bar(k, g[0].o, max(x.h for x in g), min(x.l for x in g), g[-1].c, g[-1].spread))
    return out


def gaps_ok(bars: list[Bar], step: timedelta, lookback: int = 100) -> str | None:
    """None if the last `lookback` bars are continuous; otherwise a reason. Allowed: weekend closes and a daily break."""
    tail = bars[-lookback:]
    for a, b in zip(tail, tail[1:]):
        gap = b.t - a.t
        if gap == step:
            continue
        minutes = int(gap.total_seconds() // 60)
        spans_weekend = any((a.t + timedelta(minutes=m)).weekday() == 5 for m in range(5, minutes, 5))
        daily_break = a.t.hour >= 20 and gap <= timedelta(minutes=90) and gap > step
        if not (spans_weekend or daily_break):
            return f"missing bars between {a.t:%Y-%m-%d %H:%M} and {b.t:%Y-%m-%d %H:%M} UTC"
    return None


def sma(xs: list[float], n: int) -> float:
    return sum(xs[-n:]) / n


def rsi_wilder(closes: list[float], n: int = 14) -> float | None:
    if len(closes) < n + 1:
        return None
    ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    ag = sum(max(c, 0) for c in ch[:n]) / n
    al = sum(max(-c, 0) for c in ch[:n]) / n
    for c in ch[n:]:
        ag = (ag * (n - 1) + max(c, 0)) / n
        al = (al * (n - 1) + max(-c, 0)) / n
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return 100 - 100 / (1 + ag / al)


def asian_status(base: list[Bar]) -> dict:
    """Asian range of the latest bar's UTC day and where price stands relative to it (completed bars only)."""
    day = base[-1].t.date()
    asia = [b for b in base if b.t.date() == day and ASIA_START <= b.t.hour < ASIA_END]
    expected = (ASIA_END - ASIA_START) * 12
    last = base[-1]
    if last.t.hour < ASIA_END and last.t.date() == day:
        return {"status": "asia_in_progress"}
    if len(asia) != expected:
        return {"status": "asian_range_incomplete", "bars": len(asia), "expected": expected}
    hi, lo = max(b.h for b in asia), min(b.l for b in asia)
    status = "above_asian_high" if last.c > hi else "below_asian_low" if last.c < lo else "inside_asian_range"
    after = last.t.hour >= LONDON_OPEN
    return {"status": status, "asian_high": hi, "asian_low": lo, "after_london_open": after}


def scan_symbol(symbol: str, base: list[Bar], tf: int) -> dict:
    if len(base) < 40:
        return {"symbol": symbol, "rejected": "too few bars"}
    bars = resample(base, tf)
    reason = gaps_ok(base, BASE_STEP) or (None if tf == 5 else gaps_ok(bars, timedelta(minutes=tf)))
    if len(bars) < 40:
        return {"symbol": symbol, "rejected": "fewer than 40 complete bars at this timeframe"}
    if reason:
        return {"symbol": symbol, "rejected": reason}
    closes = [b.c for b in bars]
    last = closes[-1]
    signals = []
    prior20 = closes[-21:-1]
    if last > max(prior20):
        signals.append("breakout_20")
    if last < min(prior20):
        signals.append("breakdown_20")
    r = rsi_wilder(closes)
    if r is not None and r < 30:
        signals.append("rsi_oversold")
    if r is not None and r > 70:
        signals.append("rsi_overbought")
    ma_now, ma_prev = sma(closes, 20), sma(closes[:-1], 20)
    if closes[-2] < ma_prev and last > ma_now:
        signals.append("reclaim_ma20")
    asia = asian_status(base)
    if asia.get("after_london_open") and asia["status"] in ("above_asian_high", "below_asian_low"):
        signals.append("london_breakout_up" if asia["status"] == "above_asian_high" else "london_breakdown")
    score = sum(2 if s.startswith(("breakout", "breakdown", "london")) else 1 for s in signals)
    return {"symbol": symbol, "rejected": None, "last_bar": bars[-1].t.isoformat(), "close": last,
            "rsi14": round(r, 1) if r is not None else None, "ma20": round(ma_now, 6), "signals": signals,
            "asian": asia, "score": score}


def render(rows: list[dict]) -> str:
    ok = sorted([r for r in rows if not r["rejected"]], key=lambda r: (-r["score"], r["symbol"]))
    out = [f"{'SYMBOL':<12}{'SCORE':>5}  {'CLOSE':>10} {'RSI14':>6}  {'ASIAN RANGE':<22} SIGNALS"]
    for r in ok:
        out.append(f"{r['symbol']:<12}{r['score']:>5}  {r['close']:>10.5g} {r['rsi14'] if r['rsi14'] is not None else '-':>6}  "
                   f"{r['asian']['status']:<22} {', '.join(r['signals']) or '-'}")
    for r in rows:
        if r["rejected"]:
            out.append(f"{r['symbol']:<12}rejected: {r['rejected']}")
    out.append("Descriptive signals on closes. Not a trade recommendation; nothing is placed.")
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Scan FX/gold symbols on closes (analysis only; no orders).")
    p.add_argument("--yahoo", help="comma-separated Yahoo symbols, e.g. EURUSD=X,GBPUSD=X,GC=F")
    p.add_argument("--dir", help="folder of MT5 CSVs; the file name (without .csv) is the symbol")
    p.add_argument("--spread", type=float, default=0.0)
    p.add_argument("--point", type=float)
    p.add_argument("--utc-offset", type=float, default=0.0)
    p.add_argument("--tf", type=int, default=60, help="timeframe in minutes for the close signals (multiple of 5)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    rows = []
    try:
        if bool(a.yahoo) == bool(a.dir):
            raise ValueError("give exactly one of --yahoo SYM1,SYM2 or --dir FOLDER")
        if a.yahoo:
            for s in [x.strip() for x in a.yahoo.split(",") if x.strip()]:
                try:
                    rows.append(scan_symbol(s, fetch_yahoo(valid_symbol(s), a.spread), a.tf))
                except (ValueError, OSError) as exc:
                    rows.append({"symbol": s, "rejected": str(exc)})
        else:
            for f in sorted(os.listdir(a.dir)):
                if f.lower().endswith(".csv"):
                    sym = f[:-4]
                    try:
                        with open(os.path.join(a.dir, f), encoding="utf-8-sig") as fh:
                            rows.append(scan_symbol(valid_symbol(sym), parse_mt5_csv(fh.read(), a.point, a.utc_offset), a.tf))
                    except (ValueError, OSError) as exc:
                        rows.append({"symbol": sym, "rejected": str(exc)})
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rows, indent=2) if a.json else render(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
