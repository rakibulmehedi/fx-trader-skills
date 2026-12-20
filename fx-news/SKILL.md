---
name: fx-news
description: >-
  Economic calendar for a forex or gold symbol from the public ForexFactory
  weekly feed. Derives the currencies from the symbol (XAU maps to USD),
  filters by impact (High/Medium), shows times in UTC and your own time zone,
  and flags a no-new-trade window (default 30 minutes before and after a High
  event). Use when the user asks "any news today", "is NFP/CPI/FOMC coming",
  "economic calendar for EURUSD", "news window".
argument-hint: "--symbol XAUUSD --tz Asia/Dhaka"
---

# fx-news

**Analysis and education only.** This skill never places, modifies or closes an order, has no broker connection and holds no credentials. It never tells you to trade. Trading is risky and past performance is not an indication of future results.

## Run

```bash
python3 news.py --symbol EURUSD --tz +06:00
python3 news.py --symbol XAUUSD --impact high --window-minutes 45 --json
python3 news.py --currencies USD,JPY --file saved_week.json
```

Source: `https://nfs.faireconomy.media/ff_calendar_thisweek.json` (public, unofficial, this week only; it can change or lag). `--file` reads a saved copy. Feed times are converted to UTC; `--tz` accepts an IANA name or an offset.

## Rules

- Symbol to currencies: EURUSD gives EUR and USD; USDJPY gives USD and JPY; XAUUSD and GC=F give USD. Use `--currencies` for anything else.
- A no-new-trade window is the event time plus or minus `--window-minutes` for the impacts in `--window-impact` (default High). The script reports if one is active now or when the next starts.
- It is a schedule, not a view on direction.
