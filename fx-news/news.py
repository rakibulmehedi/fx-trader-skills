#!/usr/bin/env python3
"""fx-news: economic calendar for your symbol, with a no-new-trade window around high-impact events.
Analysis only; it never places an order.

Source: the public weekly ForexFactory feed https://nfs.faireconomy.media/ff_calendar_thisweek.json (unofficial; it can
change or lag). Use --file to read a saved copy.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
USER_AGENT = "fx-trader-skills/1.0 (+https://github.com/rakibulmehedi/fx-trader-skills)"
SYMBOL_RE = re.compile(r"^[A-Za-z0-9=.\-#_]{1,20}$")


def currencies_of(symbol: str) -> list[str]:
    """Calendar currencies for a symbol. XAU/XAG have no calendar of their own, so only the quote side counts."""
    if not SYMBOL_RE.match(symbol or ""):
        raise ValueError(f"invalid symbol {symbol!r}")
    s = symbol.upper()
    if s.startswith(("GC=", "SI=")):
        return ["USD"]
    n = re.sub(r"[^A-Z]", "", s.replace("=X", ""))[:6]
    if len(n) != 6:
        raise ValueError(f"cannot derive currencies from {symbol!r}: pass --currencies USD,EUR")
    base, quote = n[:3], n[3:]
    return [quote] if base in ("XAU", "XAG") else [base, quote]


def parse_tz(text: str):
    m = re.fullmatch(r"(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?", text.strip())
    if m:
        delta = timedelta(hours=int(m[2]), minutes=int(m[3] or 0))
        return timezone(delta if m[1] == "+" else -delta, name=f"UTC{m[1]}{m[2]}")
    if text.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(text)
    except Exception as exc:  # missing tz database or unknown name
        raise ValueError(f"unknown time zone {text!r}: use an IANA name (Asia/Dhaka) or an offset (+06:00)") from exc


def parse_events(payload: list) -> list[dict]:
    out = []
    for e in payload:
        try:
            t = datetime.fromisoformat(e["date"]).astimezone(timezone.utc)
            out.append({"title": e["title"], "currency": e["country"], "impact": e["impact"], "time_utc": t,
                        "forecast": e.get("forecast", ""), "previous": e.get("previous", "")})
        except (KeyError, ValueError) as exc:
            raise ValueError(f"unexpected calendar shape: {exc!r}") from exc
    return sorted(out, key=lambda x: x["time_utc"])


def filter_events(events, currencies, impacts):
    cs, im = {c.upper() for c in currencies}, {i.lower() for i in impacts}
    return [e for e in events if e["currency"].upper() in cs and e["impact"].lower() in im]


def windows(events, minutes: int, impacts=("high",)):
    """No-new-trade windows: [event - minutes, event + minutes] around events of the given impacts."""
    d = timedelta(minutes=minutes)
    return [(e["time_utc"] - d, e["time_utc"] + d, e) for e in events if e["impact"].lower() in impacts]


def window_status(events, now: datetime, minutes: int, impacts=("high",)) -> dict:
    ws = windows(events, minutes, impacts)
    for s, e, ev in ws:
        if s <= now <= e:
            return {"no_new_trade": True, "until_utc": e.isoformat(), "event": ev["title"], "currency": ev["currency"]}
    nxt = next(((s, ev) for s, e, ev in ws if s > now), None)
    res = {"no_new_trade": False}
    if nxt:
        res.update(next_window_starts_utc=nxt[0].isoformat(), next_event=nxt[1]["title"], next_currency=nxt[1]["currency"])
    return res


def load_feed(path: str | None) -> list:
    if path:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    req = urllib.request.Request(FEED, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Economic calendar + no-new-trade window (analysis only; no orders).")
    p.add_argument("--symbol", help="e.g. EURUSD, USDJPY, XAUUSD, GC=F")
    p.add_argument("--currencies", help="comma-separated currencies instead of --symbol")
    p.add_argument("--impact", default="high,medium")
    p.add_argument("--tz", default="UTC", help="your time zone: IANA name or offset such as +06:00")
    p.add_argument("--window-minutes", type=int, default=30)
    p.add_argument("--window-impact", default="high", help="impacts that open a no-new-trade window")
    p.add_argument("--file", help="read the calendar JSON from a file instead of the live feed")
    p.add_argument("--now", help="ISO UTC time to treat as now")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    try:
        if bool(a.symbol) == bool(a.currencies):
            raise ValueError("give exactly one of --symbol or --currencies")
        cur = [c.strip() for c in a.currencies.split(",")] if a.currencies else currencies_of(a.symbol)
        tz = parse_tz(a.tz)
        now = datetime.fromisoformat(a.now.replace("Z", "+00:00")).astimezone(timezone.utc) if a.now else datetime.now(timezone.utc)
        events = filter_events(parse_events(load_feed(a.file)), cur, a.impact.split(","))
        status = window_status(events, now, a.window_minutes, tuple(x.strip().lower() for x in a.window_impact.split(",")))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"currencies": cur, "now_utc": now.isoformat(), "status": status,
                          "events": [{**e, "time_utc": e["time_utc"].isoformat(),
                                      "time_local": e["time_utc"].astimezone(tz).isoformat()} for e in events]}, indent=2))
        return 0
    print(f"Calendar for {', '.join(cur)}  (impact: {a.impact}; times UTC | {a.tz})")
    for e in events:
        mark = "*" if e["time_utc"] < now else " "
        print(f"{mark} {e['time_utc']:%a %d %b %H:%M} UTC | {e['time_utc'].astimezone(tz):%a %H:%M} | "
              f"{e['currency']} {e['impact'][:4]:<4} {e['title']}  (fcst {e['forecast'] or '-'}, prev {e['previous'] or '-'})")
    print("(* = already passed)")
    if status["no_new_trade"]:
        print(f"NO-NEW-TRADE WINDOW ACTIVE until {status['until_utc']} UTC: {status['currency']} {status['event']}")
    elif "next_window_starts_utc" in status:
        print(f"Next no-new-trade window starts {status['next_window_starts_utc']} UTC: "
              f"{status['next_currency']} {status['next_event']}")
    else:
        print("No upcoming no-new-trade window in this feed.")
    print("Schedule information only. Not advice to trade; nothing is placed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
