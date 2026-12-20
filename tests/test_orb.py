import unittest
from datetime import date, timedelta

from tests.helpers import load, utc

orb = load("fx-entry-exit", "orb")
SP = 0.0001


def bars(extra):
    """06:55-07:10 range bars (3 bars 07:00-07:10 are the 15-minute range) plus `extra` (hh, mm, o, h, l, c)."""
    rows = [(6, 55, 1.1000, 1.1002, 1.0998, 1.1000),
            (7, 0, 1.1000, 1.1010, 1.0995, 1.1005),
            (7, 5, 1.1005, 1.1008, 1.0990, 1.0995),
            (7, 10, 1.0995, 1.1006, 1.0992, 1.1000)] + extra
    return [orb.Bar(utc(2026, 11, 4, h, m), o, hi, lo, c, SP) for h, m, o, hi, lo, c in rows]


def plan(b, now, stop="or-mid", **kw):
    return orb.plan(b, "london", date(2026, 11, 4), 15, stop, kw.get("target_r", 2.0), kw.get("target_price"), 180, now)


class OrbTests(unittest.TestCase):
    def test_wick_above_the_range_does_not_trigger(self):
        b = bars([(7, 15, 1.1000, 1.1030, 1.0999, 1.1005)])  # wick to 1.1030, close back inside
        p = plan(b, utc(2026, 11, 4, 7, 20))
        self.assertEqual(p["status"], "waiting_no_completed_bar_closed_outside_the_range")

    def test_closed_bar_beyond_range_triggers_and_builds_the_plan(self):
        b = bars([(7, 15, 1.1000, 1.1030, 1.0999, 1.1005), (7, 20, 1.1005, 1.1022, 1.1004, 1.1015)])
        p = plan(b, utc(2026, 11, 4, 7, 30))
        self.assertEqual(p["status"], "triggered")
        self.assertEqual(p["side"], "buy")
        self.assertAlmostEqual(p["entry"], 1.1016)  # close + spread (a buy fills at the ask)
        self.assertAlmostEqual(p["stop"], 1.1000)   # range mid of 1.1010 / 1.0990
        self.assertAlmostEqual(p["target"], 1.1016 + 2 * 0.0016)

    def test_bar_still_forming_is_not_a_trigger(self):
        b = bars([(7, 15, 1.1005, 1.1022, 1.1004, 1.1015)])
        p = plan(b, utc(2026, 11, 4, 7, 17))  # the 07:15 bar closes at 07:20
        self.assertEqual(p["status"], "waiting_no_completed_bar_closed_outside_the_range")

    def test_short_side_triggers_below_the_range(self):
        b = bars([(7, 15, 1.1000, 1.1001, 1.0970, 1.0980)])
        p = plan(b, utc(2026, 11, 4, 7, 30), stop="or-opposite")
        self.assertEqual((p["side"], p["stop"]), ("sell", 1.1010))

    def test_wrong_side_and_too_tight_stops_are_refused(self):
        b = bars([(7, 15, 1.1005, 1.1022, 1.1004, 1.1015)])
        with self.assertRaises(ValueError):
            plan(b, utc(2026, 11, 4, 7, 30), stop="price:1.1100")
        with self.assertRaises(ValueError):
            plan(b, utc(2026, 11, 4, 7, 30), stop="price:1.10155")

    def test_new_york_open_follows_us_daylight_time(self):
        self.assertEqual(orb.session_open("ny", date(2026, 7, 1)).hour, 12)
        self.assertEqual(orb.session_open("ny", date(2026, 12, 1)).hour, 13)
        self.assertEqual(orb.session_open("ny", date(2026, 3, 7)).hour, 13)
        self.assertEqual(orb.session_open("ny", date(2026, 3, 8)).hour, 12)  # DST starts that day
        self.assertEqual(orb.session_open("ny", date(2026, 10, 31)).hour, 12)
        self.assertEqual(orb.session_open("ny", date(2026, 11, 1)).hour, 13)  # DST ended that day

    def test_atr_stop_uses_mean_true_range(self):
        flat = [orb.Bar(utc(2026, 11, 4, 0, 0) + timedelta(minutes=5 * i), 1.0, 1.001, 0.999, 1.0) for i in range(20)]
        self.assertAlmostEqual(orb.atr(flat), 0.002)
        self.assertAlmostEqual(orb.stop_for("atr:1.5", "buy", 1.0, 1.001, 0.999, flat), 1.0 - 0.003)


if __name__ == "__main__":
    unittest.main()
