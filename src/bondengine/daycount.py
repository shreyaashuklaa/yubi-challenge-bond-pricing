"""Day-count convention calculations with exact rational arithmetic."""

from __future__ import annotations

import calendar as std_calendar
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from fractions import Fraction

from bondengine.calendar import add_months, is_end_of_month


class DayCountConvention(str, Enum):
    """Supported bond market day-count conventions."""

    US_30_360 = "30/360 US"
    E_30_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365 = "ACT/365"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"


_DAY_COUNT_ALIASES: dict[str, DayCountConvention] = {
    "30/360 us": DayCountConvention.US_30_360,
    "30/360": DayCountConvention.US_30_360,
    "30u/360": DayCountConvention.US_30_360,
    "us_30_360": DayCountConvention.US_30_360,
    "30e/360": DayCountConvention.E_30_360,
    "30e_360": DayCountConvention.E_30_360,
    "eurobond": DayCountConvention.E_30_360,
    "act/360": DayCountConvention.ACT_360,
    "actual/360": DayCountConvention.ACT_360,
    "act/365": DayCountConvention.ACT_365,
    "act/365f": DayCountConvention.ACT_365,
    "actual/365": DayCountConvention.ACT_365,
    "actual/365 fixed": DayCountConvention.ACT_365,
    "act/act isda": DayCountConvention.ACT_ACT_ISDA,
    "actual/actual isda": DayCountConvention.ACT_ACT_ISDA,
    "act/act icma": DayCountConvention.ACT_ACT_ICMA,
    "actual/actual icma": DayCountConvention.ACT_ACT_ICMA,
    "act/act isma": DayCountConvention.ACT_ACT_ICMA,
}


def parse_day_count(value: str | DayCountConvention) -> DayCountConvention:
    """Normalize a string or enum into a DayCountConvention."""
    if isinstance(value, DayCountConvention):
        return value
    key = value.strip().lower()
    if key in _DAY_COUNT_ALIASES:
        return _DAY_COUNT_ALIASES[key]
    valid = ", ".join(c.value for c in DayCountConvention)
    raise ValueError(f"Unsupported day-count convention '{value}'. Valid: {valid}")


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and (d + timedelta(days=1)).month == 3


def _thirty_360_us_days(start: date, end: date) -> int:
    """Compute 30/360 US (SIA / US Corporate & Municipal) day-count numerator.

    Applies the February end-of-month adjustment (matching QuantLib Thirty360.USA).
    Note: ISDA 2006 Section 4.16(f) Bond Basis differs by omitting the February EOM rule.
    """
    d1, m1, y1 = start.day, start.month, start.year
    d2, m2, y2 = end.day, end.month, end.year

    # US / SIA 30/360 rule adjusts February month-end dates to 30.
    if _is_last_day_of_feb(start) and _is_last_day_of_feb(end):
        d2 = 30
    if _is_last_day_of_feb(start):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30

    return 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)


def _thirty_e_360_days(start: date, end: date) -> int:
    d1, m1, y1 = start.day, start.month, start.year
    d2, m2, y2 = end.day, end.month, end.year

    if d1 == 31:
        d1 = 30
    if d2 == 31:
        d2 = 30

    return 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)


def _act_act_isda_fraction(start: date, end: date) -> Fraction:
    total = Fraction(0)
    for year in range(start.year, end.year + 1):
        sub_start = max(start, date(year, 1, 1))
        sub_end = min(end, date(year + 1, 1, 1))
        if sub_end > sub_start:
            days_in_year = 366 if std_calendar.isleap(year) else 365
            total += Fraction((sub_end - sub_start).days, days_in_year)
    return total


def _act_act_isda_float(start: date, end: date) -> float:
    if start.year == end.year:
        days_in_year = 366.0 if std_calendar.isleap(start.year) else 365.0
        return (end - start).days / days_in_year
    total = 0.0
    for year in range(start.year, end.year + 1):
        sub_start = max(start, date(year, 1, 1))
        sub_end = min(end, date(year + 1, 1, 1))
        if sub_end > sub_start:
            days_in_year = 366.0 if std_calendar.isleap(year) else 365.0
            total += (sub_end - sub_start).days / days_in_year
    return total


def _icma_subperiods(
    start: date,
    end: date,
    ref_start: date | None,
    ref_end: date | None,
    frequency: int | None,
) -> list[tuple[int, int]]:
    missing = [
        name
        for name, val in (
            ("ref_start", ref_start),
            ("ref_end", ref_end),
            ("frequency", frequency),
        )
        if val is None
    ]
    if missing:
        raise ValueError(
            f"ACT/ACT ICMA missing required argument(s): {', '.join(missing)}"
        )
    assert ref_start is not None and ref_end is not None and frequency is not None
    if frequency <= 0 or 12 % frequency != 0:
        raise ValueError(f"frequency must divide 12 evenly, got {frequency}")
    if ref_end <= ref_start:
        raise ValueError("ref_end must be strictly after ref_start")

    if start >= ref_start and end <= ref_end:
        return [((end - start).days, frequency * (ref_end - ref_start).days)]

    step_months = 12 // frequency
    preserve_eom = is_end_of_month(ref_start) and is_end_of_month(ref_end)

    periods: list[tuple[date, date]] = [(ref_start, ref_end)]
    cur_start = ref_start
    back_idx = 1
    while cur_start > start:
        prev_start = add_months(ref_start, -back_idx * step_months, preserve_eom=preserve_eom)
        periods.append((prev_start, cur_start))
        cur_start = prev_start
        back_idx += 1

    cur_end = ref_end
    fwd_idx = 1
    while cur_end < end:
        next_end = add_months(ref_end, fwd_idx * step_months, preserve_eom=preserve_eom)
        periods.append((cur_end, next_end))
        cur_end = next_end
        fwd_idx += 1

    parts: list[tuple[int, int]] = []
    for p_start, p_end in periods:
        sub_start = max(start, p_start)
        sub_end = min(end, p_end)
        if sub_end > sub_start:
            parts.append(((sub_end - sub_start).days, frequency * (p_end - p_start).days))
    return parts


def _year_fraction_exact(
    start: date,
    end: date,
    convention: DayCountConvention | str,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
) -> Fraction:
    if end < start:
        raise ValueError(f"end date ({end.isoformat()}) must be >= start date ({start.isoformat()})")
    conv = parse_day_count(convention)
    if start == end:
        return Fraction(0)

    if conv == DayCountConvention.US_30_360:
        return Fraction(_thirty_360_us_days(start, end), 360)
    if conv == DayCountConvention.E_30_360:
        return Fraction(_thirty_e_360_days(start, end), 360)
    if conv == DayCountConvention.ACT_360:
        return Fraction((end - start).days, 360)
    if conv == DayCountConvention.ACT_365:
        return Fraction((end - start).days, 365)
    if conv == DayCountConvention.ACT_ACT_ISDA:
        return _act_act_isda_fraction(start, end)
    if conv == DayCountConvention.ACT_ACT_ICMA:
        return sum(
            (Fraction(num, den) for num, den in _icma_subperiods(start, end, ref_start, ref_end, frequency)),
            Fraction(0),
        )

    raise ValueError(f"Unhandled day-count convention: {conv}")


def year_fraction(
    start: date,
    end: date,
    convention: DayCountConvention | str,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
) -> float:
    """Compute the year fraction between start and end as a float."""
    if end < start:
        raise ValueError(f"end date ({end.isoformat()}) must be >= start date ({start.isoformat()})")
    conv = convention if isinstance(convention, DayCountConvention) else parse_day_count(convention)
    if start == end:
        return 0.0

    if conv == DayCountConvention.US_30_360:
        return _thirty_360_us_days(start, end) / 360.0
    if conv == DayCountConvention.E_30_360:
        return _thirty_e_360_days(start, end) / 360.0
    if conv == DayCountConvention.ACT_360:
        return (end - start).days / 360.0
    if conv == DayCountConvention.ACT_365:
        return (end - start).days / 365.0
    if conv == DayCountConvention.ACT_ACT_ISDA:
        return _act_act_isda_float(start, end)
    if conv == DayCountConvention.ACT_ACT_ICMA:
        return sum(num / den for num, den in _icma_subperiods(start, end, ref_start, ref_end, frequency))

    raise ValueError(f"Unhandled day-count convention: {conv}")


def year_fraction_decimal(
    start: date,
    end: date,
    convention: DayCountConvention | str,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
) -> Decimal:
    """Compute the year fraction between start and end using Decimal."""
    frac = _year_fraction_exact(
        start,
        end,
        convention,
        ref_start=ref_start,
        ref_end=ref_end,
        frequency=frequency,
    )
    return Decimal(frac.numerator) / Decimal(frac.denominator)
