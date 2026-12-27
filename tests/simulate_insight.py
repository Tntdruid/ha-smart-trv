"""False alarms and misses: heating compared with the weather, and open window without a sensor.

Run:  python tests/simulate_insight.py
"""

from datetime import date, timedelta
import math
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components" / "smart_trv"))
from controller import PIController  # noqa: E402
from insight import DraftDetector, HeatingHistory, openings  # noqa: E402


def season(seed: int, change: str | None, band: float, days: int = 70):
    """A room from January into spring (or autumn). From day 50 on: change "loss" (+50 % heat
    loss, e.g. a window ajar) or "night" (3 °C lower at night). Yields the comparison per day."""
    rng = random.Random(seed)
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0, step=0.5, hysteresis=0.5)
    history = HeatingHistory()
    room, rad, setpoint, weather = 21.0, 0.3, 21.0, 0.0
    spring = seed % 2 == 0
    for day in range(days):
        progress = day / days if spring else 1 - day / days
        weather = 0.7 * weather + rng.gauss(0, 2.2)
        mean = 0.0 + 11.0 * progress + weather
        sunny = rng.random() < 0.35
        label = (date(2026, 1, 5) + timedelta(days=day)).isoformat()
        changed = day >= 50
        for minute in range(1440):
            hour = minute / 60
            out = mean - 3 * math.cos(2 * math.pi * (hour - 5) / 24)
            trv = room + 0.5 + 2.5 * rad
            if minute % 5 == 0:
                night = change == "night" and changed and (hour >= 22 or hour < 6)
                setpoint = pi.update(18.0 if night else 21.0, room, 5 / 60, trv, 0.1 * (21 - out))
                history.observe(label, 5 / 60, openings(setpoint, trv), out, False)
            valve = max(0.0, min(1.0, (setpoint - trv) / band))
            rad += (valve - rad) / 20
            loss = 0.10 * (1.5 if change == "loss" and changed else 1.0)
            gain = 0.25 + (0.8 if sunny and 12 <= hour < 16 else 0.0)
            room += (3.0 * rad - loss * (room - out) + gain) / 60
        yield day, history.compare(), history.uses_more()


def draft(seed: int, days: int = 10):
    """The same kind of room aired 10 min a day at 11 (the sensor lags 5 min), with a night
    setback. Returns (airings found, days, times it cried window without one)."""
    rng = random.Random(seed)
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0, step=0.5, hysteresis=0.5)
    detector = DraftDetector()
    air, walls, rad, setpoint, sensor = 21.0, 20.5, 0.3, 21.0, 21.0
    found, false = 0, 0
    for day in range(days):
        out = rng.uniform(-5, 10)
        seen = False
        for minute in range(1440):
            hour = minute / 60
            airing = 11 <= hour < 11 + 10 / 60
            trv = air + 0.5 + 2.5 * rad
            if minute % 5 == 0:
                was = detector.open
                detector.observe(day * 24 + hour, round(sensor + rng.gauss(0, 0.05), 1))
                if detector.open and not was:
                    if 11 <= hour < 11.5:
                        seen = True
                    else:
                        false += 1
                night = hour >= 22 or hour < 6
                setpoint = pi.update(18.0 if night else 21.0, sensor, 5 / 60, trv)
            valve = 0.0 if detector.open else max(0.0, min(1.0, (setpoint - trv) / 0.5))
            rad += (valve - rad) / 20
            # Air follows the walls and furniture within the hour; those cool slowly.
            exchange = 6.0 if airing else 0.05
            air += (2.0 * (walls - air) + 6.0 * rad * 0.6 - exchange * (air - out)) / 60
            walls += (0.25 * (air - walls) + 0.5 * rad - 0.02 * (walls - out)) / 60
            sensor += (air - sensor) / 5
        found += seen
    return found, days, false


if __name__ == "__main__":
    for band, change in ((b, c) for b in (0.5, 2.0) for c in (None, "loss", "night")):
        final, alarms, compared = [], 0, 0
        for seed in range(10):
            for day, result, more in season(seed, change, band):
                if result is None:
                    continue
                if change is None:
                    compared += 1
                    alarms += more is not None
                    final.append(result[0])
                elif day == 58:  # a full week after the change
                    final.append(result[0])
                    compared += 1
                    alarms += more is not None
        final.sort()
        print(f"valve band {band}  {change or 'no change':<10} median {final[len(final) // 2]:+.0f} %  "
              f"5-95 % {final[len(final) // 20]:+.0f}..{final[-1 - len(final) // 20]:+.0f} %  "
              f"warnings {alarms} of {compared}")
    runs = [draft(seed) for seed in range(20)]
    print(f"airing found {sum(r[0] for r in runs)} of {sum(r[1] for r in runs)}, "
          f"false alarms {sum(r[2] for r in runs)}")
