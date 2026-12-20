import unittest
from datetime import timedelta

from tests.helpers import load, utc, weekday_bars

odds = load("fx-odds", "odds")
T_PUB = utc(2026, 11, 11, 10, 0)


def plan(side, entry, stop, target, price, valid=60):
    return odds.Plan(side, entry, stop, target, T_PUB, T_PUB + timedelta(minutes=valid), price)


def market(drift):
    bars = weekday_bars(odds.Bar, utc(2026, 10, 5), 30, drift=drift)
    return [b for b in bars if b.t + odds.STEP <= T_PUB], bars


class OddsTests(unittest.TestCase):
    def test_same_idea_gives_the_same_number(self):
        bars, _ = market(0.0)
        p = plan("buy", 1.1002, 1.0970, 1.1040, 1.1000)
        self.assertEqual(odds.calculate(p, bars, replays=300), odds.calculate(p, bars, replays=300))

    def test_too_little_history_gives_no_number(self):
        bars = weekday_bars(odds.Bar, utc(2026, 11, 9), 3)
        o = odds.calculate(plan("buy", 1.1002, 1.0970, 1.1040, 1.1000), bars, replays=300)
        self.assertEqual(o.verdict, odds.INSUFFICIENT)
        self.assertIsNone(o.target_pct)

    def test_past_drift_never_hands_one_side_an_edge(self):
        # Past direction is noise at this sample size: a market that drifted up must read the same for a buy and a
        # sell with mirrored levels, and a 1R idea must sit near its 50% break-even.
        bars = [b for b in weekday_bars(odds.Bar, utc(2026, 10, 5), 30, drift=0.00003, spread=0.0)
                if b.t + odds.STEP <= T_PUB]  # no spread: only the drift (a 20%+ rise over the month) could tell the sides apart
        price = bars[-1].c
        buy = odds.calculate(plan("buy", price, price * 0.9992, price * 1.0008, price), bars, replays=3000)
        sell = odds.calculate(plan("sell", price, price * 1.0008, price * 0.9992, price), bars, replays=3000)
        self.assertLessEqual(abs(buy.target_pct - sell.target_pct), 6)
        self.assertTrue(40 <= buy.target_pct <= 60, buy)

    def test_stop_and_target_in_one_bar_counts_as_a_loss(self):
        p = plan("buy", 1.1000, 1.0950, 1.1050, 1.1000)
        t = T_PUB
        path = [(t, 1.1000, 1.1000, 1.0999, 1.1000, 0.0), (t + odds.STEP, 1.1000, 1.1060, 1.0940, 1.1000, 0.0)]
        self.assertEqual(odds.walk(p, path), odds.LOSS)

    def test_incoherent_levels_are_refused(self):
        with self.assertRaises(ValueError):
            plan("buy", 1.10, 1.11, 1.12, 1.10)

    def test_cli_prints_a_verdict_from_a_csv(self):
        import io, os, tempfile
        from contextlib import redirect_stdout
        _, bars = market(0.0002)
        lines = ["<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>"]
        for b in bars:
            if b.t + odds.STEP <= T_PUB:
                lines.append(f"{b.t:%Y.%m.%d}\t{b.t:%H:%M:%S}\t{b.o:.5f}\t{b.h:.5f}\t{b.l:.5f}\t{b.c:.5f}\t1\t0\t10")
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
            fh.write("\n".join(lines))
        try:
            price = [b for b in bars if b.t + odds.STEP <= T_PUB][-1].c
            out = io.StringIO()
            with redirect_stdout(out):
                code = odds.main(["--csv", fh.name, "--side", "buy", "--entry", f"{price*1.0002:.5f}", "--stop", f"{price*0.9992:.5f}",
                                  "--target", f"{price*1.0012:.5f}", "--valid-minutes", "60", "--replays", "1000"])
            self.assertEqual(code, 0)
            self.assertIn("not a forecast", out.getvalue())
        finally:
            os.unlink(fh.name)


if __name__ == "__main__":
    unittest.main()
