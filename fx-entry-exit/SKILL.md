---
name: fx-entry-exit
description: >-
  Session opening-range breakout plan for London (07:00 UTC) and New York (08:00
  New York time, 12:00 or 13:00 UTC by US daylight time). The range is the
  first N minutes (default 15); the trigger is the first completed bar that
  closes beyond it, either direction (wicks do not count). Stop options:
  or-mid, or-opposite, price, pct, atr:K. Target as an R multiple or price,
  plus a hard time-stop. Use when the user asks for an opening range, ORB,
  London breakout plan, New York open plan, or stop and target levels for one.
argument-hint: "--csv EURUSD_M5.csv --session london --stop or-mid --target-r 2"
---

# fx-entry-exit

**Analysis and education only.** This skill never places, modifies or closes an order, has no broker connection and holds no credentials. It never tells you to trade. Trading is risky and past performance is not an indication of future results. It prints a plan to study; it never places anything.

## Run

```bash
python3 orb.py --csv EURUSD_M5.csv --session london --range-minutes 15 --stop or-mid --target-r 2
python3 orb.py --yahoo EURUSD=X --spread 0.00012 --session ny --stop atr:1.5 --target-price 1.0950 --time-stop-minutes 120
```

Data: `--csv PATH` (an MT5 "Export Bars" M5 CSV, tab or comma separated; `--point` converts the spread column, `--utc-offset` shifts broker server time to UTC) or `--yahoo SYMBOL` (EURUSD=X, GBPUSD=X, USDJPY=X, GC=F; unofficial, can lag, no spread, so set `--spread`). All times are UTC. `--date` picks the UTC day (default: the last bar's day); `--now` replays "as of" a moment.

## Rules

- Range = bars from the session open for N minutes; it must be complete or the status says so.
- Trigger = first **completed** bar whose close is outside the range. A wick beyond it, or a bar still forming, does not trigger.
- A buy idea uses the ask (close + spread) as its entry reference; a sell uses the bid.
- Stops: `or-mid`, `or-opposite`, `price:X`, `pct:P`, `atr:K` (K times the 14-bar mean true range). A stop on the wrong side of the entry, or a risk under 2x the spread, is refused.
- Hard time-stop: the plan is void after `--time-stop-minutes` from the trigger bar close.
- London is fixed at 07:00 UTC. New York is 08:00 local time computed from the US daylight-time rule, so it is 12:00 UTC in summer and 13:00 UTC in winter.
