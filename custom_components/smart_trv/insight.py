"""Mould risk and heating compared with the weather. No Home Assistant imports, so it can be simulated.

- MoldRisk: how damp the coldest spots of the outer walls are, from room humidity and outdoors.
- HeatingHistory: how much each day heated against how cold it was, to spot a change.
- DraftDetector: an open window in a room without a window sensor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
import math
from typing import Any

# Surface temperature factor (fRsi) of a cold corner: 0.7 is the usual limit in building codes.
COLD_SPOT = 0.7
MOLD_ON = 80.0  # % relative humidity at the cold spot: mould can grow (ISO 13788, monthly mean)
MOLD_OFF = 75.0
MOLD_HOURS = 7 * 24.0  # averaged over a week: one damp day warned in every room of a normal house

DEGREE_DAY_BASE = 17.0  # °C: the usual base for heating degree days, the rest is free heat
RECENT_DAYS = 7
HISTORY_DAYS = 35  # the recent week and the four weeks before it
MIN_RECENT, MIN_BASELINE = 4, 10  # days needed before comparing
MIN_OBSERVED = 20.0  # hours of a day we must have seen
MAX_INACTIVE = 18.0  # a day off, on holiday or in summer mode this long says nothing
MIN_EXPECTED = 0.5  # full-heat hours a day: below this a percentage is only noise
MORE_THAN_NORMAL = 30  # % more than expected for the weather...
MORE_HOURS = 1.0  # ...and at least this many full-heat hours a day, to be worth a warning
# How far (°C) the setpoint must be above the TRV's own reading before the valve is fully open.
# A TV02 doesn't tell, and guessing wrong can make a night setback look like *more* heat. So
# reckon with both a narrow and a wide band, and only trust what they agree on.
BANDS = (0.5, 2.0)

DRAFT_WINDOW_HOURS = 0.25
DRAFT_DROP = 0.6  # °C within the window: an open window; a closed room cools 0.1-0.2 °C
DRAFT_RECOVERED = 0.2  # °C above the lowest reading: the window is shut again
DRAFT_MAX_HOURS = 0.5  # then heat again anyway, in case it was something else
DRAFT_OUTDOOR = 8.0  # °C colder outside than in, or airing can't cool the room that fast


def saturation_pressure(temp: float) -> float:
    """Water vapour saturation pressure in hPa (Magnus)."""
    return 6.112 * math.exp(17.62 * temp / (243.12 + temp))


def surface_humidity(room: float, humidity: float, outdoor: float) -> float:
    """Relative humidity (%) at the coldest spots of an outer wall."""
    surface = outdoor + COLD_SPOT * (room - outdoor)
    return min(100.0, humidity * saturation_pressure(room) / saturation_pressure(surface))


@dataclass
class MoldRisk:
    """Week's average of the wall humidity: mould needs it damp for long, not for a shower or a day."""

    average: float | None = None
    hours: float = 0.0  # observed so far; no verdict before a full week
    risk: bool = False

    def observe(self, room: float, humidity: float, outdoor: float, dt_hours: float) -> None:
        now = surface_humidity(room, humidity, outdoor)
        if self.average is None:
            self.average = now
        if dt_hours <= 0:
            return
        self.hours = min(MOLD_HOURS, self.hours + dt_hours)
        self.average += (now - self.average) * min(1.0, dt_hours / self.hours)
        if self.average < MOLD_OFF or self.hours < MOLD_HOURS - 1e-6:
            self.risk = False
        elif self.average >= MOLD_ON:
            self.risk = True

    def to_dict(self) -> dict[str, Any]:
        return {"average": self.average, "hours": self.hours, "risk": self.risk}

    def load(self, data: Any) -> None:
        if isinstance(data, dict) and isinstance(data.get("average"), (int, float)):
            self.average = float(data["average"])
            self.hours = float(data.get("hours") or 0.0)
            # Up to 0.14.0 a day was enough: such a verdict doesn't count.
            self.risk = bool(data.get("risk")) and self.hours >= MOLD_HOURS - 1e-6


def openings(setpoint: float, trv_temp: float) -> tuple[float, float]:
    """How open the valve is (0-1), guessed with the narrow and the wide band."""
    narrow, wide = (max(0.0, min(1.0, (setpoint - trv_temp) / band)) for band in BANDS)
    return narrow, wide


@dataclass
class HeatingHistory:
    """Full-heat hours and mean outdoor temperature per day, for the last five weeks.

    Full-heat hours: an hour with the valve half open counts as half. Not kWh, but comparable
    from week to week in the same room. Kept for both bands (equal if the TRV reports its valve).
    """

    days: list[list] = field(default_factory=list)  # [ISO date, outdoor mean, narrow h, wide h]
    today: str | None = None
    observed: float = 0.0
    narrow: float = 0.0
    wide: float = 0.0
    outdoor_sum: float = 0.0
    inactive: float = 0.0

    def observe(
        self, day: str, dt_hours: float, opening: tuple[float, float],
        outdoor: float | None, inactive: bool,
    ) -> None:
        if day != self.today:
            self._finish_day()
            self.today = day
            self.observed = self.narrow = self.wide = self.outdoor_sum = self.inactive = 0.0
            oldest = (date.fromisoformat(day) - timedelta(days=HISTORY_DAYS)).isoformat()
            self.days = [d for d in self.days if d[0] >= oldest]
        if outdoor is None or dt_hours <= 0:
            return
        self.observed += dt_hours
        self.narrow += opening[0] * dt_hours
        self.wide += opening[1] * dt_hours
        self.outdoor_sum += outdoor * dt_hours
        self.inactive += dt_hours if inactive else 0.0

    def _finish_day(self) -> None:
        if self.today is None or self.observed < MIN_OBSERVED or self.inactive >= MAX_INACTIVE:
            return
        full_day = 24 / self.observed
        self.days.append([
            self.today,
            round(self.outdoor_sum / self.observed, 1),
            round(self.narrow * full_day, 2),
            round(self.wide * full_day, 2),
        ])

    def compare(self) -> tuple[float, float] | None:
        """(% more or less than expected, extra full-heat hours a day) for the last week.

        Expected comes from the weeks before, at the last week's temperatures. The smallest
        change both bands agree on; 0 if one says more and the other less.
        """
        if self.today is None:
            return None
        since = (date.fromisoformat(self.today) - timedelta(days=RECENT_DAYS)).isoformat()
        recent = [d for d in self.days if d[0] >= since]
        before = [d for d in self.days if d[0] < since]
        if len(recent) < MIN_RECENT or len(before) < MIN_BASELINE:
            return None
        changes = []
        for column in (2, 3):
            base, slope = self._fit([d[1] for d in before], [d[column] for d in before])
            actual = sum(d[column] for d in recent) / len(recent)
            expected = sum(slope * max(0.0, base - d[1]) for d in recent) / len(recent)
            if expected < MIN_EXPECTED:
                return None  # too mild to say anything
            changes.append((100 * (actual / expected - 1), actual - expected))
        if changes[0][0] * changes[1][0] <= 0:
            return 0.0, 0.0
        return min(changes, key=lambda c: abs(c[0]))

    @staticmethod
    def _fit(temps: list[float], heat: list[float]) -> tuple[float, float]:
        """heat = slope * (base - outdoor). The outdoor temperature where a room stops needing
        heat differs, so find it when the weather has varied enough to tell."""
        mean = sum(temps) / len(temps)
        spread = math.sqrt(sum((t - mean) ** 2 for t in temps) / len(temps))
        bases = [12 + k / 2 for k in range(25)] if spread >= 2.0 else [DEGREE_DAY_BASE]
        best = (math.inf, DEGREE_DAY_BASE, 0.0)
        for base in bases:
            degrees = [max(0.0, base - t) for t in temps]
            squares = sum(x * x for x in degrees)
            if squares <= 0:
                continue
            slope = sum(x * h for x, h in zip(degrees, heat, strict=True)) / squares
            miss = sum((h - slope * x) ** 2 for x, h in zip(degrees, heat, strict=True))
            if miss < best[0]:
                best = (miss, base, slope)
        return best[1], best[2]

    def uses_more(self) -> float | None:
        """% more than normal when it is enough to be worth telling, else None."""
        if (result := self.compare()) is None:
            return None
        percent, hours = result
        return percent if percent >= MORE_THAN_NORMAL and hours >= MORE_HOURS else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "days": [list(d) for d in self.days], "today": self.today, "observed": self.observed,
            "narrow": self.narrow, "wide": self.wide, "outdoor_sum": self.outdoor_sum,
            "inactive": self.inactive,
        }

    def load(self, data: Any) -> None:
        if not isinstance(data, dict) or not isinstance(data.get("days"), list):
            return
        self.days = [list(d) for d in data["days"] if isinstance(d, (list, tuple)) and len(d) == 4]
        self.today = data.get("today")
        for key in ("observed", "narrow", "wide", "outdoor_sum", "inactive"):
            setattr(self, key, float(data.get(key) or 0.0))


@dataclass
class DraftDetector:
    """An open window in a room without a window sensor: the room cools far faster than it can
    with everything shut. Fed at every control run."""

    since: float | None = None  # hours; None while no window seems open
    _lowest: float = 0.0
    _history: list[tuple[float, float]] = field(default_factory=list)

    @property
    def open(self) -> bool:
        return self.since is not None

    def reset(self) -> None:
        self.since = None
        self._history = []

    def observe(self, now_hours: float, room: float, ignore: bool = False) -> None:
        """ignore: the room is cooling back after a shower or a stove, or it isn't cold outside."""
        if self.since is not None:
            self._lowest = min(self._lowest, room)
            if (
                room >= self._lowest + DRAFT_RECOVERED - 1e-6
                or now_hours - self.since >= DRAFT_MAX_HOURS - 1e-6
            ):
                self.reset()  # start measuring afresh
            return
        if ignore:
            self._history = []
            return
        self._history = [h for h in self._history if now_hours - h[0] <= DRAFT_WINDOW_HOURS + 1e-6]
        if self._history and max(r for _, r in self._history) - room >= DRAFT_DROP - 1e-6:
            self.since, self._lowest = now_hours, room
            return
        self._history.append((now_hours, room))
