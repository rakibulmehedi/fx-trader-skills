---
name: fx-scanner
description: >-
  Scans a list of forex and gold symbols on closes for 20-bar breakouts and
  breakdowns, RSI14 (Wilder) below 30 or above 70, reclaims of the 20-period
  moving average, and the Asian session range (00:00-07:00 UTC) with London-open
  breakout status. Rejects a symbol with missing bars instead of guessing.
  Outputs a ranked table or JSON. Use when the user asks "scan the majors",
  "what is breaking out", "which pairs are oversold", "Asian range status".
argument-hint: "--yahoo EURUSD=X,GBPUSD=X,USDJPY=X,GC=F --tf 60"
---

# fx-scanner

**Analysis and education only.** This skill never places, modifies or closes an order, has no broker connection and holds no credentials. It never tells you to trade. Trading is risky and past performance is not an indication of future results.

## Run

```bash
python3 scanner.py --yahoo EURUSD=X,GBPUSD=X,USDJPY=X,GC=F --tf 60
python3 scanner.py --dir ./exports --tf 15 --json     # folder of MT5 CSVs; file name = symbol
```

Unofficial Yahoo data can lag; check the last-bar time in the output. `--tf` is the signal timeframe in minutes (multiple of 5). Only completed bars are used.

## Signals

- `breakout_20` / `breakdown_20`: last close above the prior 20 closes / below them.
- `rsi_oversold` (under 30) / `rsi_overbought` (over 70), Wilder smoothing, 14 periods.
- `reclaim_ma20`: previous close below the 20-period average, last close above it.
- Asian range: high/low of 00:00-07:00 UTC of the latest bar's day; after 07:00 UTC, a close above or below it is flagged `london_breakout_up` or `london_breakdown`.
- Missing bars (outside weekends and the daily break) reject the symbol. An incomplete Asian session shows `asian_range_incomplete`.

The rank is a count of active signals, not a recommendation. Present the table; do not tell the user to trade any row.
