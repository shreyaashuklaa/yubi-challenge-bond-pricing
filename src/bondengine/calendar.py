"""Holiday calendars and business-day adjustment conventions."""

from __future__ import annotations

import calendar as std_calendar
import json
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from functools import lru_cache
from pathlib import Path


class BusinessDayConvention(str, Enum):
    """Supported business-day adjustment conventions."""

    UNADJUSTED = "Unadjusted"
    FOLLOWING = "Following"
    MODIFIED_FOLLOWING = "Modified Following"
    PRECEDING = "Preceding"


_CONVENTION_ALIASES: dict[str, BusinessDayConvention] = {
    "unadjusted": BusinessDayConvention.UNADJUSTED,
    "none": BusinessDayConvention.UNADJUSTED,
    "following": BusinessDayConvention.FOLLOWING,
    "modified following": BusinessDayConvention.MODIFIED_FOLLOWING,
    "modified_following": BusinessDayConvention.MODIFIED_FOLLOWING,
    "modifiedfollowing": BusinessDayConvention.MODIFIED_FOLLOWING,
    "mod_following": BusinessDayConvention.MODIFIED_FOLLOWING,
    "preceding": BusinessDayConvention.PRECEDING,
}

_DEFAULT_HOLIDAYS_DIR = Path(__file__).resolve().parents[2] / "data" / "holidays"

_CALENDAR_ALIASES: dict[str, str] = {
    "us": "us",
    "us_sifma": "us",
    "sifma": "us",
    "ny": "us",
    "uk": "uk",
    "london": "uk",
    "target": "target",
    "target2": "target",
    "eur": "target",
    "weekend_only": "weekend_only",
    "weekends_only": "weekend_only",
    "in": "in",
    "india": "in",
    "nse": "in",
    "fbil": "in",
}


def parse_business_day_convention(
    value: str | BusinessDayConvention,
) -> BusinessDayConvention:
    """Normalize a string or enum into a BusinessDayConvention."""
    if isinstance(value, BusinessDayConvention):
        return value
    key = value.strip().lower()
    if key in _CONVENTION_ALIASES:
        return _CONVENTION_ALIASES[key]
    valid = ", ".join(c.value for c in BusinessDayConvention)
    raise ValueError(f"Unsupported business-day convention '{value}'. Valid: {valid}")


_DAYS_IN_MONTH = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _days_in_month(year: int, month: int) -> int:
    if month == 2 and (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
        return 29
    return _DAYS_IN_MONTH[month]


def end_of_month(year: int, month: int) -> date:
    """Return the last calendar day of the given year and month."""
    return date(year, month, _days_in_month(year, month))


def is_end_of_month(d: date) -> bool:
    """Return True if d is the last calendar day of its month."""
    return d.day == _days_in_month(d.year, d.month)


def add_months(d: date, months: int, preserve_eom: bool = False) -> date:
    """Shift a date by a signed number of months, clamping to month length."""
    total_months = d.year * 12 + (d.month - 1) + months
    target_year, zero_based_month = divmod(total_months, 12)
    target_month = zero_based_month + 1
    last_day = _days_in_month(target_year, target_month)
    if preserve_eom and d.day == _days_in_month(d.year, d.month):
        target_day = last_day
    else:
        target_day = d.day if d.day < last_day else last_day
    return date(target_year, target_month, target_day)


@dataclass(frozen=True)
class HolidayCalendar:
    """Calendar combining weekend days and explicit holiday dates."""

    name: str
    holidays: frozenset[date]
    weekend_days: frozenset[int] = frozenset({5, 6})

    def is_weekend(self, d: date) -> bool:
        """Return True if d falls on a configured weekend day."""
        return d.weekday() in self.weekend_days

    def is_holiday(self, d: date) -> bool:
        """Return True if d is listed as a holiday."""
        return d in self.holidays

    def is_business_day(self, d: date) -> bool:
        """Return True if d is neither a weekend nor a holiday."""
        return not self.is_weekend(d) and not self.is_holiday(d)

    def adjust(
        self,
        d: date,
        convention: BusinessDayConvention | str,
    ) -> date:
        """Adjust d to a business day according to the given convention."""
        conv = parse_business_day_convention(convention)
        if conv == BusinessDayConvention.UNADJUSTED:
            return d

        if conv == BusinessDayConvention.FOLLOWING:
            return self._step_until_business_day(d, step=1)

        if conv == BusinessDayConvention.PRECEDING:
            return self._step_until_business_day(d, step=-1)

        # Modified Following: move forward unless that crosses a month boundary.
        candidate = self._step_until_business_day(d, step=1)
        if candidate.month != d.month:
            return self._step_until_business_day(d, step=-1)
        return candidate

    def advance_business_days(self, d: date, count: int) -> date:
        """Advance d by count business days (negative steps backward)."""
        if count == 0:
            return d
        step = 1 if count > 0 else -1
        remaining = abs(count)
        current = d
        while remaining > 0:
            current += timedelta(days=step)
            if self.is_business_day(current):
                remaining -= 1
        return current

    def _step_until_business_day(self, d: date, step: int) -> date:
        current = d
        # Guard against degenerate all-holiday calendars.
        for _ in range(3660):
            if self.is_business_day(current):
                return current
            current += timedelta(days=step)
        raise RuntimeError(
            f"No business day found within 10 years of {d.isoformat()} on calendar '{self.name}'"
        )

    @classmethod
    def from_json_file(cls, path: Path) -> HolidayCalendar:
        """Load a HolidayCalendar from a JSON data file."""
        payload = json.loads(path.read_text(encoding="utf-8"))
        name = str(payload.get("name", path.stem.upper()))
        weekend_days = frozenset(int(day) for day in payload.get("weekend_days", [5, 6]))
        holidays = frozenset(date.fromisoformat(item) for item in payload.get("holidays", []))
        return cls(name=name, holidays=holidays, weekend_days=weekend_days)


@lru_cache(maxsize=32)
def _load_cached_calendar(resolved_path: str) -> HolidayCalendar:
    return HolidayCalendar.from_json_file(Path(resolved_path))


def load_calendar(
    name: str,
    data_dir: Path | None = None,
) -> HolidayCalendar:
    """Load a named holiday calendar from the data/holidays directory."""
    key = name.strip().lower()
    canonical = _CALENDAR_ALIASES.get(key, key)
    base_dir = data_dir if data_dir is not None else _DEFAULT_HOLIDAYS_DIR
    path = (base_dir / f"{canonical}.json").resolve()
    if not path.exists():
        available = sorted(p.stem for p in base_dir.glob("*.json")) if base_dir.exists() else []
        raise ValueError(
            f"Unknown holiday calendar '{name}'. Available calendars: {', '.join(available)}"
        )
    return _load_cached_calendar(str(path))
