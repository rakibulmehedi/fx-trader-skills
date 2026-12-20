import json
import os
from datetime import timezone
import unittest

from tests.helpers import FIX, load

odds = load("fx-odds", "odds")


def read():
    with open(os.path.join(FIX, "mt5_sample.csv")) as fh:
        return fh.read()


class CsvTests(unittest.TestCase):
    def test_mt5_tab_csv_parses_times_prices_and_spread_points(self):
        bars = odds.parse_mt5_csv(read())
        self.assertEqual(len(bars), 3)
        self.assertEqual(bars[0].t.isoformat(), "2026-11-02T00:00:00+00:00")
        self.assertAlmostEqual(bars[0].c, 1.1003)
        self.assertAlmostEqual(bars[0].spread, 12 * 1e-5)  # point inferred from 5 digits

    def test_explicit_point_and_utc_offset_are_applied(self):
        text = read().replace("\t", ",")
        bars = odds.parse_mt5_csv(text, point=0.0001, utc_offset_hours=2)
        self.assertEqual(bars[0].t.hour, 22)  # 00:00 server time at UTC+2 is 22:00 UTC the day before
        self.assertAlmostEqual(bars[0].spread, 0.0012)

    def test_header_without_ohlc_is_refused(self):
        with self.assertRaises(ValueError):
            odds.parse_mt5_csv("a,b,c\n1,2,3\n")

    def test_real_yahoo_payload_parses_and_drops_null_rows(self):
        with open(os.path.join(FIX, "yahoo_chart_sample.json")) as fh:
            bars = odds.parse_yahoo(json.load(fh), spread=0.0001)
        self.assertEqual(len(bars), 39)  # 40 rows, one with null prices dropped, never filled
        self.assertEqual(bars[0].t.tzinfo, timezone.utc)
        self.assertEqual(bars[0].spread, 0.0001)

    def test_symbol_validation_accepts_fx_metal_and_futures_names(self):
        for ok in ("EURUSD=X", "GC=F", "XAUUSD", "US30.cash", "BTC-USD", "#EURUSD_m"):
            self.assertEqual(odds.valid_symbol(ok), ok)
        for bad in ("", "EUR USD", "A" * 21, "EUR/USD", "x;rm"):
            with self.assertRaises(ValueError):
                odds.valid_symbol(bad)


if __name__ == "__main__":
    unittest.main()
