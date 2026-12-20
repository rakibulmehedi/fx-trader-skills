---
name: fx-risk
description: >-
  Pre-trade PASS/BLOCK check and lot sizing for forex and gold. Computes the
  lot size from account balance, risk % and stop distance (floored to the lot
  step, never rounded up), the money at risk, the pip value and reward:risk,
  then checks your limits file: max risk %, daily loss budget, max trades per
  day, required stop, minimum reward:risk and a max lot. Use when the user asks
  "how many lots", "position size", "risk check", "can I afford this stop",
  "lot size for gold on a small account".
argument-hint: "--symbol XAUUSD --balance 1000 --entry 2000 --stop 1995 [--limits limits.json]"
---

# fx-risk

**Analysis and education only.** This skill never places, modifies or closes an order, has no broker connection and holds no credentials. It never tells you to trade. Trading is risky and past performance is not an indication of future results.

## Run

```bash
python3 risk.py --symbol EURUSD --balance 1000 --risk-pct 1 --entry 1.1000 --stop 1.0950 --target 1.1100
python3 risk.py --symbol USDJPY --balance 1000 --entry 150.00 --stop 149.50
python3 risk.py --symbol EURGBP --balance 1000 --entry 0.8500 --stop 0.8496 --quote-usd 1.27
python3 risk.py --symbol XAUUSD --balance 1000 --entry 2000 --stop 1995 --limits limits.example.json --trades-today 1 --loss-today 4
```

Exit code 0 = PASS, 1 = BLOCK, 2 = input error. `--json` prints the full result.

## Defaults

- Contract size: FX 100,000 units per lot, XAUUSD 100 oz, XAGUSD 5,000 oz (`--contract-size` overrides). Minimum lot and step 0.01 (`--min-lot`, `--lot-step`).
- USD account only. Quote to USD: direct for USD-quoted pairs; divided by price for USDJPY, USDCHF, USDCAD; other crosses need `--quote-usd`.
- Pip: 0.0001 (0.01 for JPY pairs, 0.10 for gold). Gold pip value is 10 USD per lot.

## Rules

- Lots are floored to the step. **It never sizes up beyond the risk %.** If the minimum lot would risk more than the budget, the answer is a refusal ("zero lots"), not a rounded-up lot.
- A small account (for example USD 50) often cannot take a gold trade at 1% risk. The script says so instead of rounding up.
- Limits file (see `limits.example.json`): `max_risk_pct`, `daily_loss_budget_usd`, `max_trades_per_day`, `require_stop`, `min_reward_risk`, `max_lot` (caps lots, never raises them).

Report PASS or BLOCK with the reasons. The decision to trade is the user's.
