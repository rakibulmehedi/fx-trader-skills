#!/usr/bin/env python3
"""fx-odds: a history check for a forex or gold trade idea. Analysis only; it never places an order.

Method (an idea from the MIT-licensed day-trader-skill "timemachine", rewritten for 24-hour FX and gold):
- M5 bars become steps, kept as ratios to the previous close and filed by UTC time-of-day slot (5 minutes wide).
- Each replay walks forward from the publish time, drawing for every bar a random past step from the same slot
  (plus or minus 2 slots), scaled to the current price. Times never seen open in at least 2 different weeks
  (weekends, the daily break) are skipped.
- A buy fills when the ask (bid + spread) touches the entry or gaps across it, a sell when the bid does, only inside
  the entry window. A filled idea runs at most 24 hours. Entry and an exit level in the same bar, or stop and target
  in the same bar, count as a loss: uncertainty never resolves in the idea's favour.
- 10,000 replays, seeded by the idea itself, so the same idea always gives the same number.
- Target share = wins / (wins + losses), compared with break-even 1 / (1 + R) on target 1.
- The history check re-runs the same geometry on every past day, from the same time of day, on the real bars.
- Fewer than 20 trading days or 200 decided replays: no number.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import sys
import urllib.parse
import urllib.request
from collections.abc import Sequence
from dataclasses import asdict, dataclass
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

STEP = BASE_STEP
HORIZON = timedelta(hours=24)
REPLAYS = 10_000
MIN_DAYS = 20
MIN_DECIDED = 200
SLOT_WINDOW = 2
_SLOTS_PER_DAY = 24 * 12

INSUFFICIENT, AGAINST, COIN_FLIP, LEAN, STRONG = "insufficient", "against", "coin_flip", "lean", "strong"
WIN, LOSS, NOT_FILLED, OPEN = "win", "loss", "not_filled", "open"


@dataclass(frozen=True)
class Plan:
    side: str
    entry: float
    stop: float
    target: float
    t_pub: datetime
    t_valid: datetime
    price: float

    def __post_init__(self) -> None:
        if self.side not in ("buy", "sell"):
            raise ValueError(f"side {self.side!r}")
        sign = 1 if self.side == "buy" else -1
        if not sign * self.stop < sign * self.entry < sign * self.target:
            raise ValueError("levels are not coherent for the side (buy: stop < entry < target; sell: reverse)")
        if self.t_valid <= self.t_pub:
            raise ValueError("the entry window must end after the publish time")
        if self.price <= 0:
            raise ValueError("price must be positive")

    @property
    def reward_risk(self) -> float:
        return abs(self.target - self.entry) / abs(self.entry - self.stop)


@dataclass(frozen=True)
class Odds:
    target_pct: int | None
    breakeven_pct: int
    edge_points: int | None
    verdict: str
    wins: int
    losses: int
    not_filled: int
    open_at_horizon: int
    replays: int
    days: int
    history_wins: int
    history_losses: int
    history_days: int
    seed: int


def _slot(t: datetime) -> int:
    return (t.hour * 60 + t.minute) // 5


def _week_slot(t: datetime) -> int:
    return t.weekday() * _SLOTS_PER_DAY + _slot(t)


Step = tuple  # open, high, low, close, spread: each over the previous close


def _steps(bars: Sequence[Bar]):
    by_slot: dict[int, list] = {}
    seen: dict[int, set] = {}
    days = {b.t.date() for b in bars}
    for prev, b in zip(bars, bars[1:]):
        wk = b.t.isocalendar()
        seen.setdefault(_week_slot(b.t), set()).add((wk[0], wk[1]))
        if b.t - prev.t != STEP or prev.c <= 0:
            continue
        pc = prev.c
        by_slot.setdefault(_slot(b.t), []).append((b.o / pc, b.h / pc, b.l / pc, b.c / pc, b.spread / pc))
    return by_slot, {s for s, w in seen.items() if len(w) >= 2}, len(days)


def seed_of(plan: Plan) -> int:
    key = f"{plan.side}|{plan.entry!r}|{plan.stop!r}|{plan.target!r}|{plan.t_pub.isoformat()}"
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")


def _first_bar(t: datetime) -> datetime:
    base = t.replace(second=0, microsecond=0)
    base -= timedelta(minutes=base.minute % 5)
    return base if base == t else base + STEP


def walk(plan: Plan, bars: Sequence[tuple], scale: float = 1.0, start: float | None = None) -> str:
    """One path. `bars` are (open time, bid o, h, l, c, spread) in time order; `scale` multiplies the plan levels;
    `start`, the bid just before the first bar, lets a gap across the entry at the first bar count."""
    buy = plan.side == "buy"
    sign = 1.0 if buy else -1.0
    e, s, tg = sign * plan.entry * scale, sign * plan.stop * scale, sign * plan.target * scale
    prev_fc = None
    end = None
    for at, o, h, lo, c, sp in bars:
        if buy:
            fo, fh, fl, fc = o + sp, h + sp, lo + sp, c + sp
            xl, xh = lo, h
        else:
            fo, fh, fl, fc = -o, -lo, -h, -c
            xl, xh = -(h + sp), -(lo + sp)
        if end is None:
            if at >= plan.t_valid:
                return NOT_FILLED
            if prev_fc is None and start is not None:
                prev_fc = start + sp if buy else -start
            crossed = prev_fc is not None and (prev_fc - e) * (fo - e) < 0
            prev_fc = fc
            touched = crossed or fl <= e <= fh
            if at + STEP > plan.t_valid:
                # The window ends inside this bar. Live ideas resolve on ticks, where a fill before the end is an
                # ordinary fill and one after it is none; a bar cannot tell which, so it leaves the decided pool.
                return NOT_FILLED
            if not touched:
                continue
            if xl <= s or xh >= tg:
                return LOSS
            end = at + HORIZON
            continue
        if at + STEP > end:
            return OPEN
        if xl <= s:
            return LOSS
        if xh >= tg:
            return WIN
    return OPEN if end is not None else NOT_FILLED


def _schedule(plan: Plan, open_slots: set) -> list:
    out, t, last = [], _first_bar(plan.t_pub), plan.t_valid + HORIZON
    while t < last:
        if _week_slot(t) in open_slots:
            out.append(t)
        t += STEP
    return out


def _replay(plan: Plan, schedule, pools, rng: random.Random) -> str:
    price = plan.price
    path = []
    for t, pool in zip(schedule, pools):
        if not pool:
            continue
        ro, rh, rl, rc, rs = pool[int(rng.random() * len(pool))]
        path.append((t, price * ro, price * rh, price * rl, price * rc, price * rs))
        price *= rc
    return walk(plan, path, start=plan.price)


def history_check(plan: Plan, bars: Sequence[Bar]) -> tuple[int, int, int]:
    """The idea's own geometry re-run on the real bars of every past day, from the same time of day."""
    start = _first_bar(plan.t_pub)
    slot, window, life = _slot(start), plan.t_valid - start, plan.t_valid - start + HORIZON
    rows = [(b.t, b.o, b.h, b.l, b.c, b.spread) for b in bars]
    wins = losses = days = 0
    for i in range(1, len(rows)):
        at = rows[i][0]
        if _slot(at) != slot or at >= start or at + life > start:
            continue
        ref = rows[i - 1][4]
        if ref <= 0:
            continue
        moved = Plan(plan.side, plan.entry, plan.stop, plan.target, plan.t_pub + (at - start), at + window, plan.price)
        path = []
        for row in rows[i:]:
            if row[0] >= at + life:
                break
            path.append(row)
        days += 1
        verdict = walk(moved, path, scale=ref / plan.price, start=ref)
        wins += verdict == WIN
        losses += verdict == LOSS
    return wins, losses, days


def _driftless(pool):
    """The pool with its average close-to-close move taken out. With a few hundred steps per time-of-day slot the
    average is noise every replay would share (a driftless market read 42-58% at 1R before this), so the replay keeps
    the size of move, its time-of-day shape and the spread, and leaves direction to the idea."""
    if not pool:
        return pool
    k = math.exp(-sum(math.log(st[3]) for st in pool) / len(pool))
    return [(o * k, h * k, lo * k, c * k, sp) for o, h, lo, c, sp in pool]


def _verdict(edge: int) -> str:
    if edge <= -5:
        return AGAINST
    if edge < 5:
        return COIN_FLIP
    return LEAN if edge < 15 else STRONG


def calculate(plan: Plan, bars: Sequence[Bar], *, replays: int = REPLAYS) -> Odds:
    history = [b for b in bars if b.t + STEP <= plan.t_pub]
    by_slot, open_slots, days = _steps(history)
    breakeven = round(100 / (1 + plan.reward_risk))
    seed = seed_of(plan)
    counts = {WIN: 0, LOSS: 0, NOT_FILLED: 0, OPEN: 0}
    if days >= MIN_DAYS:
        schedule = _schedule(plan, open_slots)
        pools = []
        for t in schedule:
            s = _slot(t)
            pools.append(_driftless([st for k in range(s - SLOT_WINDOW, s + SLOT_WINDOW + 1)
                                     for st in by_slot.get(k % _SLOTS_PER_DAY, ())]))
        rng = random.Random(seed)
        for _ in range(replays):
            counts[_replay(plan, schedule, pools, rng)] += 1
    hw, hl, hd = history_check(plan, history)
    decided = counts[WIN] + counts[LOSS]
    if days < MIN_DAYS or decided < MIN_DECIDED:
        target, edge, verdict = None, None, INSUFFICIENT
    else:
        target = round(100 * counts[WIN] / decided)
        edge = target - breakeven
        verdict = _verdict(edge)
    return Odds(target, breakeven, edge, verdict, counts[WIN], counts[LOSS], counts[NOT_FILLED], counts[OPEN],
                replays if days >= MIN_DAYS else 0, days, hw, hl, hd, seed)


_TEXT = {
    AGAINST: "history is against this idea: it reached target 1 less often than break-even needs",
    COIN_FLIP: "history shows no real edge for this idea: close to a coin flip against break-even",
    LEAN: "history leans toward this idea, a modest margin over break-even",
    STRONG: "history favours this idea clearly over break-even",
}


def describe(o: Odds, plan: Plan) -> str:
    if o.verdict == INSUFFICIENT:
        return (f"No number. History is too thin: {o.days} trading days (need {MIN_DAYS}) "
                f"or fewer than {MIN_DECIDED} decided replays. Load more bars.")
    lines = [
        f"Verdict: {_TEXT[o.verdict]}.",
        f"Target 1 came before the stop in {o.target_pct}% of decided replays; break-even at "
        f"{plan.reward_risk:.2f}R is {o.breakeven_pct}% (edge {o.edge_points:+d} points).",
        f"Replays: {o.replays} ({o.wins} wins, {o.losses} losses, {o.not_filled} never filled, "
        f"{o.open_at_horizon} still open at 24h). Trading days used: {o.days}.",
    ]
    if o.history_days:
        lines.append(f"Same geometry on {o.history_days} real past days: {o.history_wins} reached target 1 first, "
                     f"{o.history_losses} hit the stop first.")
    lines.append("This is a check of past price behaviour, not a forecast, and it is not advice to trade.")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="History check for a forex/gold idea (analysis only; no orders).")
    add_data_args(p)
    p.add_argument("--side", required=True, choices=["buy", "sell"])
    p.add_argument("--entry", type=float, required=True)
    p.add_argument("--stop", type=float, required=True)
    p.add_argument("--target", type=float, required=True)
    p.add_argument("--valid-minutes", type=int, required=True, help="how long the entry stays valid")
    p.add_argument("--at", help="ISO publish time, UTC (default: right after the last bar)")
    p.add_argument("--replays", type=int, default=REPLAYS)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    try:
        bars = load_bars(a)
        if not bars:
            raise ValueError("no bars loaded")
        t_pub = parse_when(a.at) or bars[-1].t + STEP
        prior = [b for b in bars if b.t + STEP <= t_pub]
        if not prior:
            raise ValueError("no bars before the publish time")
        plan = Plan(a.side, a.entry, a.stop, a.target, t_pub, t_pub + timedelta(minutes=a.valid_minutes), prior[-1].c)
        odds = calculate(plan, bars, replays=a.replays)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"plan": {**asdict(plan), "t_pub": plan.t_pub.isoformat(), "t_valid": plan.t_valid.isoformat()},
                          "odds": asdict(odds)}, indent=2))
    else:
        print(describe(odds, plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
