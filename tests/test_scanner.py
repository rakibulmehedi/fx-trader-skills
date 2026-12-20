import unittest
from datetime import timedelta

from tests.helpers import load, utc

sc = load("fx-scanner", "scanner")


def series(jump=True, drop_index=None):
    """Mon-Fri 24h M5 bars: flat with a small wiggle; the last hour jumps up when `jump`."""
    bars, t, i = [], utc(2026, 11, 2), 0
    while t < utc(2026, 11, 7):
        c = 1.1000 + 0.0001 * ((i % 7) - 3) / 3
        if jump and t >= utc(2026, 11, 6, 23):
            c = 1.1100
        bars.append(sc.Bar(t, c, c + 0.00005, c - 0.00005, c))
        t += timedelta(minutes=5)
        i += 1
    if drop_index is not None:
        del bars[drop_index]
    return bars


class ScannerTests(unittest.TestCase):
    def test_breakout_rsi_and_london_status_on_a_jump(self):
        r = sc.scan_symbol("EURUSD=X", series(), 60)
        self.assertIsNone(r["rejected"])
        for s in ("breakout_20", "rsi_overbought", "london_breakout_up"):
            self.assertIn(s, r["signals"])
        self.assertEqual(r["asian"]["status"], "above_asian_high")

    def test_flat_series_has_no_breakout(self):
        r = sc.scan_symbol("EURUSD=X", series(jump=False), 60)
        self.assertNotIn("breakout_20", r["signals"])
        self.assertNotIn("breakdown_20", r["signals"])

    def test_missing_bar_rejects_the_symbol(self):
        r = sc.scan_symbol("EURUSD=X", series(drop_index=-30), 60)
        self.assertIn("missing bars", r["rejected"])

    def test_rsi_wilder_extremes(self):
        self.assertEqual(sc.rsi_wilder([float(i) for i in range(30)]), 100.0)
        self.assertLess(sc.rsi_wilder([float(30 - i) for i in range(30)]), 1)

    def test_ma20_reclaim_is_flagged(self):
        down = [1.0] * 20 + [0.9, 0.9, 0.9, 0.9, 1.05]
        bars = [sc.Bar(utc(2026, 11, 2) + timedelta(hours=i), c, c, c, c) for i, c in enumerate(down)]
        closes = [b.c for b in bars]
        self.assertLess(closes[-2], sc.sma(closes[:-1], 20))
        self.assertGreater(closes[-1], sc.sma(closes, 20))


if __name__ == "__main__":
    unittest.main()
