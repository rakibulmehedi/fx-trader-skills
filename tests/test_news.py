import json
import os
import unittest

from tests.helpers import FIX, load, utc

news = load("fx-news", "news")


def events():
    with open(os.path.join(FIX, "ff_calendar_sample.json")) as fh:
        return news.parse_events(json.load(fh))


class NewsTests(unittest.TestCase):
    def test_symbol_to_currencies_maps_gold_to_usd(self):
        self.assertEqual(news.currencies_of("EURUSD=X"), ["EUR", "USD"])
        self.assertEqual(news.currencies_of("XAUUSD"), ["USD"])
        self.assertEqual(news.currencies_of("GC=F"), ["USD"])

    def test_parse_converts_feed_offsets_to_utc(self):
        pce = next(e for e in events() if e["title"].startswith("Core PCE"))
        self.assertEqual(pce["time_utc"], utc(2026, 12, 23, 13, 30))  # 08:30 at UTC-5

    def test_filter_keeps_only_chosen_currency_and_impact(self):
        got = news.filter_events(events(), ["USD"], ["high", "medium"])
        self.assertTrue(got)
        self.assertTrue(all(e["currency"] == "USD" and e["impact"] in ("High", "Medium") for e in got))

    def test_no_trade_window_is_active_around_a_high_event_only(self):
        ev = news.filter_events(events(), ["USD"], ["high", "medium"])
        inside = news.window_status(ev, utc(2026, 12, 23, 13, 10), 30)
        self.assertTrue(inside["no_new_trade"])
        self.assertEqual(inside["until_utc"], utc(2026, 12, 23, 14, 0).isoformat())
        before = news.window_status(ev, utc(2026, 12, 23, 12, 0), 30)
        self.assertFalse(before["no_new_trade"])
        self.assertEqual(before["next_window_starts_utc"], utc(2026, 12, 23, 13, 0).isoformat())
        medium_only = news.window_status(ev, utc(2026, 12, 22, 15, 0), 30)  # CB Consumer Confidence is Medium
        self.assertFalse(medium_only["no_new_trade"])

    def test_timezone_offsets_and_names(self):
        t = utc(2026, 12, 23, 13, 30)
        self.assertEqual(t.astimezone(news.parse_tz("+06:00")).hour, 19)
        self.assertEqual(t.astimezone(news.parse_tz("UTC-5")).hour, 8)
        with self.assertRaises(ValueError):
            news.parse_tz("Not/AZone")

    def test_odd_feed_shape_is_reported(self):
        with self.assertRaises(ValueError):
            news.parse_events([{"title": "x"}])


if __name__ == "__main__":
    unittest.main()
