---
name: fx-odds
description: >-
  Odds history check for a forex or gold trade idea. Given a side, entry, stop,
  target and how long the entry stays valid, it replays the idea 10,000 times
  on resampled recent M5 history, re-runs the same levels on every real past
  day, and compares how often target 1 came before the stop with the break-even
  share for that reward:risk. Use when the user asks "what are the odds of this
  setup", "has this level worked before", "is this R:R realistic", or wants a
  history check on a buy or sell idea for EURUSD, GBPUSD, USDJPY or XAUUSD.
argument-hint: "--csv bars.csv --side buy --entry 1.1002 --stop 1.0970 --target 1.1040 --valid-minutes 60"
---

# fx-odds

**Analysis and education only.** This skill never places, modifies or closes an order, has no broker connection and holds no credentials. It never tells you to trade. Trading is risky and past performance is not an indication of future results.

It is a **history check, not a forecast**: it shows how the recent market behaved around levels like yours.

## Run

```bash
python3 odds.py --csv EURUSD_M5.csv --side buy --entry 1.1002 --stop 1.0970 --target 1.1040 --valid-minutes 60
python3 odds.py --yahoo EURUSD=X --spread 0.00012 --side sell --entry 1.1050 --stop 1.1085 --target 1.0980 --valid-minutes 90 --json
```

Data: `--csv PATH` (an MT5 "Export Bars" M5 CSV, tab or comma separated; `--point` converts the spread column, `--utc-offset` shifts broker server time to UTC) or `--yahoo SYMBOL` (EURUSD=X, GBPUSD=X, USDJPY=X, GC=F; unofficial, can lag, no spread, so set `--spread`). All times are UTC. `--at ISO` sets the publish time (default: right after the last bar).

## Rules (fixed, so the same idea always gives the same number)

- M5 steps are kept as ratios to the previous close, filed by UTC time-of-day slot (plus or minus 2 slots).
- Replays skip times never seen open in at least 2 different weeks (weekends, the daily break).
- A buy fills when the ask (bid + spread) touches the entry or gaps across it; a sell when the bid does. Only inside the entry window.
- A filled idea runs at most 24 hours. Entry and an exit in one bar, or stop and target in one bar, count as a loss.
- 10,000 replays, seeded by the idea. Target share = wins / (wins + losses) against break-even 1 / (1 + R) on target 1.
- Verdict bands on the edge (target share minus break-even, in points): at most -5 against, under 5 coin flip, under 15 lean, else strong.
- Refuses to give a number below 20 trading days of history or 200 decided replays.

## How to report it

Lead with the verdict and the edge, then the replay counts and the same-geometry history line. Say it is a history check. Do not tell the user to take or skip the trade.

## Why past direction is taken out

Each time-of-day slot holds only a few hundred past steps, so their average direction is noise that every replay would share: before this fix a driftless market read anywhere from 42% to 58% for a 1R idea. The replay keeps the size of moves, their time-of-day shape and the spread, and leaves direction to your idea. The number answers "given how this market moves, how often do these levels hit target before stop", not "where will price go".
