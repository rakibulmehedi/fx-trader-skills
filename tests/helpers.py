"""Test helpers: load each skill script by path (folder names contain hyphens) and build synthetic bars."""
import importlib.util
import os
import random
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")


def load(folder, name):
    modname = f"{folder.replace('-', '_')}_{name}"
    spec = importlib.util.spec_from_file_location(modname, os.path.join(ROOT, folder, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod  # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def weekday_bars(Bar, start, days, price=1.10, drift=0.0, noise=0.0001, spread=0.0001, seed=1):
    """M5 bars for `days` weekdays from `start` (a Monday 00:00 UTC), 24h a day, none on Saturday/Sunday."""
    rng = random.Random(seed)
    out, t, c = [], start, price
    while days:
        if t.weekday() < 5:
            o = c
            c = o * (1 + drift + rng.uniform(-noise, noise))
            out.append(Bar(t, o, max(o, c) * 1.00005, min(o, c) * 0.99995, c, spread))
        t += timedelta(minutes=5)
        if t.weekday() < 5 and t.hour == 0 and t.minute == 0:
            days -= 1
    return out
