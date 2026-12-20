import io
import json
import unittest
from contextlib import redirect_stdout

from tests.helpers import load

risk = load("fx-risk", "risk")


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = risk.main(argv + ["--json"])
    return code, json.loads(out.getvalue())


class RiskTests(unittest.TestCase):
    def test_eurusd_lots_floor_to_step_at_one_percent(self):
        _, r = run(["--symbol", "EURUSD", "--balance", "1000", "--entry", "1.1000", "--stop", "1.0950"])
        self.assertEqual(r["lots"], 0.02)  # 50 pips = 500 USD per lot, budget 10 USD
        self.assertEqual(r["verdict"], "PASS")
        self.assertLessEqual(r["risk_at_stop_usd"], r["risk_budget_usd"])

    def test_usdjpy_converts_quote_currency_by_dividing_by_price(self):
        _, r = run(["--symbol", "USDJPY=X", "--balance", "1000", "--entry", "150.00", "--stop", "149.50"])
        self.assertAlmostEqual(r["loss_per_lot_usd"], 333.33, places=2)
        self.assertEqual(r["lots"], 0.03)

    def test_gold_uses_100_oz_contract_and_ten_dollar_pip(self):
        _, r = run(["--symbol", "XAUUSD", "--balance", "1000", "--entry", "2000", "--stop", "1995"])
        self.assertEqual(r["loss_per_lot_usd"], 500.0)
        self.assertEqual(r["lots"], 0.02)
        self.assertEqual(r["pip_value_per_lot_usd"], 10.0)

    def test_small_account_gold_is_refused_not_rounded_up(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = risk.main(["--symbol", "XAUUSD", "--balance", "50", "--entry", "2000", "--stop", "1995"])
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("BLOCK", text)
        self.assertIn("Zero lots", text)
        self.assertIn("cannot take a gold trade at 1% risk", text)

    def test_cross_pair_requires_quote_usd(self):
        code = risk.main(["--symbol", "EURGBP", "--balance", "1000", "--entry", "0.85", "--stop", "0.84"])
        self.assertEqual(code, 2)
        code, r = run(["--symbol", "EURGBP", "--balance", "1000", "--entry", "0.85", "--stop", "0.8496", "--quote-usd", "1.27"])
        self.assertEqual(code, 0)

    def test_limits_block_over_risk_and_low_reward_risk_and_max_lot_caps(self):
        import os, tempfile
        lim = {"max_risk_pct": 1.0, "min_reward_risk": 2.0, "max_trades_per_day": 1, "max_lot": 0.01}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(lim, fh)
        try:
            code, r = run(["--symbol", "EURUSD", "--balance", "1000", "--risk-pct", "2", "--entry", "1.1", "--stop", "1.095",
                           "--target", "1.1060", "--limits", fh.name, "--trades-today", "1"])
        finally:
            os.unlink(fh.name)
        self.assertEqual(code, 1)
        joined = " ".join(r["reasons"])
        for needle in ("max risk", "reward:risk", "trades today"):
            self.assertIn(needle, joined)
        self.assertEqual(r["lots"], 0.01)  # capped by max_lot, never raised


if __name__ == "__main__":
    unittest.main()
