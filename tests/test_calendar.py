"""Unit and invariant tests for holiday calendars and business-day conventions."""

from datetime import date, timedelta
import pytest

from bondengine.calendar import (
    BusinessDayConvention,
    HolidayCalendar,
    add_months,
    is_end_of_month,
    load_calendar,
    parse_business_day_convention,
)


def test_load_bundled_calendars():
    us = load_calendar("US")
    uk = load_calendar("UK")
    target = load_calendar("TARGET")
    weekend_only = load_calendar("weekend_only")

    # Good Friday 2024-03-29 is a holiday in US, UK, TARGET, not weekend_only
    good_friday = date(2024, 3, 29)
    assert us.is_holiday(good_friday)
    assert uk.is_holiday(good_friday)
    assert target.is_holiday(good_friday)
    assert not weekend_only.is_holiday(good_friday)
    assert weekend_only.is_business_day(good_friday)


def test_unknown_calendar_raises():
    with pytest.raises(ValueError, match="Unknown holiday calendar"):
        load_calendar("MARS")


def test_parse_business_day_convention():
    assert parse_business_day_convention("Following") == BusinessDayConvention.FOLLOWING
    assert parse_business_day_convention("modified_following") == BusinessDayConvention.MODIFIED_FOLLOWING
    assert parse_business_day_convention("Preceding") == BusinessDayConvention.PRECEDING
    with pytest.raises(ValueError):
        parse_business_day_convention("NextTuesday")


def test_business_day_adjustments():
    us = load_calendar("US")
    # Saturday Nov 30, 2024 -> Following is Mon Dec 2, Modified Following is Fri Nov 29
    sat_eom = date(2024, 11, 30)
    assert us.adjust(sat_eom, BusinessDayConvention.UNADJUSTED) == sat_eom
    assert us.adjust(sat_eom, BusinessDayConvention.FOLLOWING) == date(2024, 12, 2)
    assert us.adjust(sat_eom, BusinessDayConvention.MODIFIED_FOLLOWING) == date(2024, 11, 29)
    assert us.adjust(sat_eom, BusinessDayConvention.PRECEDING) == date(2024, 11, 29)

    # Dec 31, 2021 was observed US New Year's Day (Friday) for Jan 1, 2022 (Saturday)
    observed_nyd = date(2021, 12, 31)
    assert us.is_holiday(observed_nyd)
    assert us.adjust(observed_nyd, BusinessDayConvention.FOLLOWING) == date(2022, 1, 3)
    assert us.adjust(observed_nyd, BusinessDayConvention.MODIFIED_FOLLOWING) == date(2021, 12, 30)
    assert us.adjust(observed_nyd, BusinessDayConvention.PRECEDING) == date(2021, 12, 30)


def test_adjusted_dates_never_land_on_weekend_or_holiday():
    convs = [
        BusinessDayConvention.FOLLOWING,
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.PRECEDING,
    ]
    for cal_name in ("US", "UK", "TARGET", "weekend_only"):
        cal = load_calendar(cal_name)
        start = date(2023, 1, 1)
        for offset in range(730):
            d = start + timedelta(days=offset)
            for conv in convs:
                adj = cal.adjust(d, conv)
                assert cal.is_business_day(adj), f"{cal_name} {conv} failed on {d} -> {adj}"
                assert not cal.is_weekend(adj)
                assert not cal.is_holiday(adj)


def test_advance_business_days():
    us = load_calendar("US")
    # Thursday July 3, 2025 -> T+1 skips Fri July 4 (holiday) and weekend -> Mon July 7
    thu = date(2025, 7, 3)
    assert us.advance_business_days(thu, 0) == thu
    assert us.advance_business_days(thu, 1) == date(2025, 7, 7)
    assert us.advance_business_days(thu, 2) == date(2025, 7, 8)
    assert us.advance_business_days(date(2025, 7, 7), -1) == thu


def test_add_months_and_eom():
    assert is_end_of_month(date(2024, 2, 29))
    assert not is_end_of_month(date(2024, 2, 28))
    assert is_end_of_month(date(2023, 2, 28))

    assert add_months(date(2024, 2, 29), 12, preserve_eom=True) == date(2025, 2, 28)
    assert add_months(date(2023, 2, 28), 12, preserve_eom=True) == date(2024, 2, 29)
    assert add_months(date(2023, 2, 28), 12, preserve_eom=False) == date(2024, 2, 28)
    assert add_months(date(2024, 1, 31), 1, preserve_eom=False) == date(2024, 2, 29)


def test_custom_calendar_from_constructor():
    cal = HolidayCalendar(name="CUSTOM", holidays=frozenset({date(2025, 5, 1)}))
    assert cal.adjust(date(2025, 5, 1), BusinessDayConvention.FOLLOWING) == date(2025, 5, 2)


def test_adjusted_dates_property_hypothesis():
    from hypothesis import given, settings, strategies as st

    convs = [
        BusinessDayConvention.FOLLOWING,
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.PRECEDING,
    ]
    cals = [load_calendar(name) for name in ("US", "UK", "TARGET", "weekend_only")]

    @given(
        d=st.dates(min_value=date(1990, 1, 1), max_value=date(2080, 12, 31)),
        cal_idx=st.integers(min_value=0, max_value=len(cals) - 1),
        conv_idx=st.integers(min_value=0, max_value=len(convs) - 1),
    )
    @settings(max_examples=200, deadline=None)
    def check(d: date, cal_idx: int, conv_idx: int):
        cal = cals[cal_idx]
        conv = convs[conv_idx]
        adj = cal.adjust(d, conv)
        assert cal.is_business_day(adj)
        if cal.is_business_day(d):
            assert adj == d

    check()
