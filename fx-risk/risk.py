#!/usr/bin/env python3
"""fx-risk: pre-trade PASS/BLOCK check and lot sizing for forex and gold. Analysis only; it never places an order.

Lots are floored to the lot step and never sized up beyond the risk %. If even the minimum lot would risk more than
the budget, the answer is a plain refusal, not a rounded-up lot.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal, ROUND_FLOOR

CONTRACT = {"FX": 100_000.0, "XAU": 100.0, "XAG": 5_000.0}


def normalize(symbol: str) -> str:
    s = symbol.upper()
    if s.startswith("GC=") or s == "GC":
        return "XAUUSD"
    if s.startswith("SI=") or s == "SI":
        return "XAGUSD"
    return re.sub(r"[^A-Z]", "", s.replace("=X", ""))[:6]


def instrument(symbol: str) -> dict:
    """Defaults for a symbol: kind, contract size, pip size, base and quote."""
    n = normalize(symbol)
    if len(n) != 6:
        return {"kind": "unknown", "symbol": n}
    base, quote = n[:3], n[3:]
    if base in ("XAU", "XAG"):
        return {"kind": "metal", "symbol": n, "base": base, "quote": quote, "contract": CONTRACT[base],
                "pip": 0.1 if base == "XAU" else 0.01}
    return {"kind": "fx", "symbol": n, "base": base, "quote": quote, "contract": CONTRACT["FX"],
            "pip": 0.01 if quote == "JPY" else 0.0001}


def quote_to_usd(inst: dict, entry: float, override: float | None) -> float:
    if override is not None:
        return override
    q, b = inst.get("quote"), inst.get("base")
    if q == "USD":
        return 1.0
    if b == "USD":
        return 1.0 / entry  # USDJPY, USDCHF, USDCAD: the quote currency is worth 1/price USD
    raise ValueError(f"{inst['symbol']} is a cross: pass --quote-usd (USD value of 1 {q})")


def floor_to_step(x: float, step: float) -> float:
    d = (Decimal(str(round(x, 9))) / Decimal(str(step))).to_integral_value(rounding=ROUND_FLOOR)
    return float(d * Decimal(str(step)))


def size(balance, risk_pct, entry, stop, contract, qusd, pip, min_lot=0.01, step=0.01, max_lot=None) -> dict:
    dist = abs(entry - stop)
    if dist <= 0:
        raise ValueError("entry and stop must differ")
    per_lot = dist * contract * qusd  # USD lost at the stop per 1.00 lot
    budget = balance * risk_pct / 100.0
    lots = floor_to_step(budget / per_lot, step)
    lots = round(lots, 8)
    capped = False
    if max_lot is not None and lots > max_lot:
        lots, capped = floor_to_step(max_lot, step), True
    refused = lots < min_lot
    if refused:
        lots = 0.0
    return {
        "lots": lots, "refused": refused, "max_lot_applied": capped,
        "risk_budget_usd": round(budget, 2), "risk_at_stop_usd": round(lots * per_lot, 2),
        "risk_pct_actual": round(lots * per_lot / balance * 100, 3) if balance else 0.0,
        "loss_per_lot_usd": round(per_lot, 2), "min_lot_risk_usd": round(min_lot * per_lot, 2),
        "min_lot_risk_pct": round(min_lot * per_lot / balance * 100, 2) if balance else 0.0,
        "pip_value_per_lot_usd": round(pip * contract * qusd, 4), "stop_distance": dist,
        "stop_pips": round(dist / pip, 1),
    }


def check(plan: dict, limits: dict, state: dict) -> list[str]:
    """Return a list of BLOCK reasons (empty list = PASS)."""
    why = []
    if limits.get("require_stop", True) and plan.get("stop") is None:
        why.append("a stop is required")
    mr = limits.get("max_risk_pct")
    if mr is not None and plan["risk_pct"] > mr:
        why.append(f"risk {plan['risk_pct']}% is above your max risk {mr}%")
    if plan.get("refused"):
        why.append("zero lots fit: the stop is too wide for this account at this risk")
    mt = limits.get("max_trades_per_day")
    if mt is not None and state.get("trades_today", 0) >= mt:
        why.append(f"you already took {state.get('trades_today', 0)} trades today (max {mt})")
    db = limits.get("daily_loss_budget_usd")
    if db is not None and state.get("loss_today", 0.0) + plan.get("risk_at_stop_usd", 0.0) > db:
        why.append(f"today's loss {state.get('loss_today', 0.0):.2f} + this trade's risk "
                   f"{plan.get('risk_at_stop_usd', 0.0):.2f} exceeds the daily loss budget {db:.2f} USD")
    mrr = limits.get("min_reward_risk")
    if mrr is not None and (plan.get("reward_risk") is None or plan["reward_risk"] < mrr):
        got = "no target given" if plan.get("reward_risk") is None else f"{plan['reward_risk']:.2f}R"
        why.append(f"reward:risk is below your minimum {mrr}R ({got})")
    ml = limits.get("max_lot")
    if ml is not None and plan.get("requested_lots") is not None and plan["requested_lots"] > ml:
        why.append(f"requested {plan['requested_lots']} lots is above max_lot {ml}")
    return why


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Pre-trade PASS/BLOCK check and lot sizing (analysis only; no orders).")
    p.add_argument("--symbol", required=True)
    p.add_argument("--balance", type=float, required=True, help="account balance")
    p.add_argument("--currency", default="USD", help="account currency (USD only)")
    p.add_argument("--risk-pct", type=float, default=1.0)
    p.add_argument("--entry", type=float, required=True)
    p.add_argument("--stop", type=float)
    p.add_argument("--target", type=float)
    p.add_argument("--contract-size", type=float, help="units per 1.00 lot (default FX 100000, XAUUSD 100)")
    p.add_argument("--quote-usd", type=float, help="USD value of 1 unit of the quote currency (crosses)")
    p.add_argument("--min-lot", type=float, default=0.01)
    p.add_argument("--lot-step", type=float, default=0.01)
    p.add_argument("--lots", type=float, help="lots you intend to trade, checked against max_lot")
    p.add_argument("--limits", help="JSON limits file (see limits.example.json)")
    p.add_argument("--trades-today", type=int, default=0)
    p.add_argument("--loss-today", type=float, default=0.0, help="USD already lost today (positive number)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.currency.upper() != "USD":
            raise ValueError("only USD accounts are supported; convert your balance to USD first")
        if a.balance <= 0 or a.risk_pct <= 0 or a.entry <= 0:
            raise ValueError("balance, risk-pct and entry must be positive")
        limits = {}
        if a.limits:
            with open(a.limits, encoding="utf-8") as fh:
                limits = json.load(fh)
        inst = instrument(a.symbol)
        contract = a.contract_size or inst.get("contract")
        if not contract:
            raise ValueError("unknown symbol: pass --contract-size and --quote-usd")
        pip = inst.get("pip", 0.0001)
        res = {"symbol": inst["symbol"], "risk_pct": a.risk_pct, "stop": a.stop, "reward_risk": None,
               "requested_lots": a.lots, "refused": False, "risk_at_stop_usd": 0.0}
        if a.stop is not None:
            qusd = quote_to_usd(inst, a.entry, a.quote_usd) if inst["kind"] != "unknown" else (a.quote_usd or 0)
            if not qusd:
                raise ValueError("unknown symbol: pass --quote-usd")
            res.update(size(a.balance, a.risk_pct, a.entry, a.stop, contract, qusd, pip, a.min_lot, a.lot_step,
                            limits.get("max_lot")))
            if a.target is not None:
                if (a.target - a.entry) * (a.entry - a.stop) <= 0:
                    raise ValueError("target must be on the opposite side of entry from the stop")
                res["reward_risk"] = round(abs(a.target - a.entry) / abs(a.entry - a.stop), 2)
        blocks = check(res, limits, {"trades_today": a.trades_today, "loss_today": a.loss_today})
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    res["verdict"] = "BLOCK" if blocks else "PASS"
    res["reasons"] = blocks
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"{res['verdict']}  {res['symbol']}")
        for b in blocks:
            print(f"  - {b}")
        if a.stop is not None:
            if res["refused"]:
                print(f"Zero lots. The stop is too wide for this account at {a.risk_pct}% risk: the minimum "
                      f"{a.min_lot} lot would lose {res['min_lot_risk_usd']} USD at the stop "
                      f"({res['min_lot_risk_pct']}% of the account), above the {res['risk_budget_usd']} USD budget.")
                if inst["kind"] == "metal":
                    print("A small account (for example USD 50) often cannot take a gold trade at 1% risk. "
                          "Lots are not rounded up: use a tighter stop, a smaller contract, or skip it.")
            else:
                print(f"Lots: {res['lots']:.2f}  | risk at stop: {res['risk_at_stop_usd']} USD "
                      f"({res['risk_pct_actual']}% of balance, budget {res['risk_budget_usd']} USD)")
            print(f"Stop: {res['stop_distance']:.5g} price ({res['stop_pips']} pips)  | "
                  f"pip value per 1.00 lot: {res['pip_value_per_lot_usd']} USD")
            if res["reward_risk"] is not None:
                print(f"Reward:risk: {res['reward_risk']}R")
        print("Analysis only. It does not place orders and is not advice to trade.")
    return 1 if blocks else 0


if __name__ == "__main__":
    sys.exit(main())
