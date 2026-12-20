# fx-trader-skills

Five Claude skills for forex and gold traders, for Claude Code. Each one is a `SKILL.md` plus a single Python script
that uses only the standard library. Built by Rakibul Islam Mehedi (LogicLedgerFX).

> **Analysis and education only.** These skills never place, modify or close an order, have no broker connection and
> hold no credentials or API keys. They do not give advice and never tell you to trade. Trading forex and gold is
> risky and you can lose more than you expect. Past performance is not an indication of future results.

## Install

Plugin marketplace, inside Claude Code:

```
/plugin marketplace add rakibulmehedi/fx-trader-skills
/plugin install fx-trader-skills@fx-trader-skills
```

Or copy the skill folders (`fx-odds`, `fx-risk`, `fx-scanner`, `fx-entry-exit`, `fx-news`) into `~/.claude/skills`.
Every folder is self-contained, so you can copy just one. Python 3.10 or newer is required; nothing else to install.

## The five skills

| Skill | What it does | Example |
|---|---|---|
| `fx-odds` | History check for a trade idea: replays it 10,000 times on resampled M5 history (size and time-of-day shape of moves kept, past direction taken out as noise), re-runs it on every real past day, and compares the target share with break-even. Not a forecast. | `python3 fx-odds/odds.py --csv EURUSD_M5.csv --side buy --entry 1.1002 --stop 1.0970 --target 1.1040 --valid-minutes 60` |
| `fx-risk` | PASS/BLOCK check and lot sizing for FX and gold. Never sizes up past your risk %; says plainly when the stop is too wide for the account. | `python3 fx-risk/risk.py --symbol XAUUSD --balance 1000 --entry 2000 --stop 1995 --limits fx-risk/limits.example.json` |
| `fx-scanner` | Ranks symbols on 20-bar breakouts, RSI14, 20-period MA reclaim and the Asian range with London-open status. Rejects symbols with missing bars. | `python3 fx-scanner/scanner.py --yahoo EURUSD=X,GBPUSD=X,GC=F --tf 60` |
| `fx-entry-exit` | London / New York opening-range breakout plan: trigger on a completed closing bar, stop and target options, hard time-stop. Prints a plan only. | `python3 fx-entry-exit/orb.py --csv EURUSD_M5.csv --session ny --stop atr:1.5 --target-r 2` |
| `fx-news` | Economic calendar for the symbol's currencies, UTC and your time zone, with a no-new-trade window around High events. | `python3 fx-news/news.py --symbol XAUUSD --tz Asia/Dhaka` |

In Claude Code you can also just ask in plain words ("run an odds check on this EURUSD buy") and the matching skill loads.

## Data sources and their limits

All times are UTC. Every price script takes one of:

- `--csv PATH`: an MT5 "Export Bars" file (tab or comma separated) with `<DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> <TICKVOL> <VOL> <SPREAD>`.
  The spread column is in points; `--point` converts it to price (default: inferred from the price digits). If your
  broker server time is not UTC, pass `--utc-offset HOURS`. This is the better source: it carries a real spread.
- `--yahoo SYMBOL`: the Yahoo chart endpoint, 5-minute bars for 60 days. Symbols look like `EURUSD=X`, `GBPUSD=X`,
  `USDJPY=X`, `GC=F` (gold futures). **Yahoo data is unofficial and can lag or change without notice.** It has no
  spread, so `--spread` sets a fixed one in price units.
- `fx-news` reads the public ForexFactory weekly feed at `nfs.faireconomy.media`, also unofficial and this-week only.
  `--file` reads a saved copy.

Network use is limited to those endpoints, with the User-Agent `fx-trader-skills/1.0 (+https://github.com/rakibulmehedi/fx-trader-skills)`.
No telemetry, no accounts, no keys.

## Tests

```
python -m unittest discover -s tests -t . -v
```

Offline only: synthetic bars plus two trimmed real samples (one calendar feed, one Yahoo chart). The small helper
functions are copied into each script on purpose, because skills are installed one folder at a time.

## Credits

The idea of replaying a trade many times on past price behaviour, and the pack layout, come from
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) by Jake Schincariol (MIT). That pack targets
US equities. This one is a rewrite for 24-hour forex and gold, with its own code; the engine in `fx-odds` is the
author's own. Thank you to Jake for publishing his work.

## License

MIT. Copyright (c) 2026 Rakibul Islam Mehedi; portions inspired by day-trader-skill, Copyright (c) 2026 Jake
Schincariol. See [LICENSE](LICENSE).
