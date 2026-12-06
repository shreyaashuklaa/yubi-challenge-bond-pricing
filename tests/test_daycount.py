"""Unit and golden-example tests for day-count conventions."""

from datetime import date
from decimal import Decimal
import pytest

from bondengine.daycount import (
    DayCountConvention,
    parse_day_count,
    year_fraction,
    year_fraction_decimal,
)


def test_zero_length_period_is_zero():
    d = date(2024, 2, 29)
    for conv in DayCountConvention:
        kwargs = (
            {"ref_start": date(2024, 1, 1), "ref_end": date(2024, 7, 1), "frequency": 2}
            if conv == DayCountConvention.ACT_ACT_ICMA
            else {}
        )
        assert year_fraction(d, d, conv, **kwargs) == 0.0
        assert year_fraction_decimal(d, d, conv, **kwargs) == Decimal(0)


def test_end_before_start_raises():
    with pytest.raises(ValueError, match="must be >="):
        year_fraction(date(2024, 5, 2), date(2024, 5, 1), DayCountConvention.ACT_365)


def test_parse_day_count_aliases():
    assert parse_day_count("30/360 US") == DayCountConvention.US_30_360
    assert parse_day_count("30/360") == DayCountConvention.US_30_360
    assert parse_day_count("30E/360") == DayCountConvention.E_30_360
    assert parse_day_count("ACT/360") == DayCountConvention.ACT_360
    assert parse_day_count("ACT/365") == DayCountConvention.ACT_365
    assert parse_day_count("ACT/ACT ISDA") == DayCountConvention.ACT_ACT_ISDA
    assert parse_day_count("ACT/ACT ICMA") == DayCountConvention.ACT_ACT_ICMA
    with pytest.raises(ValueError):
        parse_day_count("UNKNOWN/360")


def test_30_360_us_golden_examples():
    conv = DayCountConvention.US_30_360
    # 31st -> 30th adjustments
    assert year_fraction(date(2023, 1, 31), date(2023, 3, 31), conv) == pytest.approx(60 / 360)
    assert year_fraction(date(2023, 1, 30), date(2023, 1, 31), conv) == pytest.approx(0.0)
    assert year_fraction(date(2023, 1, 29), date(2023, 1, 31), conv) == pytest.approx(2 / 360)

    # US Feb end-of-month rule
    assert year_fraction(date(2023, 2, 28), date(2023, 3, 31), conv) == pytest.approx(30 / 360)
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), conv) == pytest.approx(1.0)
    assert year_fraction(date(2023, 2, 28), date(2024, 2, 29), conv) == pytest.approx(1.0)

    # Feb 28 in a leap year is not end of month
    assert year_fraction(date(2024, 2, 28), date(2024, 3, 31), conv) == pytest.approx(33 / 360)


def test_30e_360_golden_examples():
    conv = DayCountConvention.E_30_360
    # Eurobond basis adjusts 31->30 independently, no Feb rule
    assert year_fraction(date(2023, 1, 31), date(2023, 2, 28), conv) == pytest.approx(28 / 360)
    assert year_fraction(date(2023, 1, 29), date(2023, 1, 31), conv) == pytest.approx(1 / 360)
    assert year_fraction(date(2023, 2, 28), date(2023, 3, 31), conv) == pytest.approx(32 / 360)
    assert year_fraction(date(2024, 2, 29), date(2025, 2, 28), conv) == pytest.approx(359 / 360)


def test_act_360_and_act_365():
    # 2024 is a leap year with 366 actual days
    start = date(2024, 1, 1)
    end = date(2025, 1, 1)
    assert year_fraction(start, end, DayCountConvention.ACT_360) == pytest.approx(366 / 360)
    assert year_fraction(start, end, DayCountConvention.ACT_365) == pytest.approx(366 / 365)


def test_act_act_isda_golden_examples():
    conv = DayCountConvention.ACT_ACT_ISDA
    # Full leap year and full non-leap year both equal 1.0
    assert year_fraction(date(2024, 1, 1), date(2025, 1, 1), conv) == pytest.approx(1.0)
    assert year_fraction(date(2023, 1, 1), date(2024, 1, 1), conv) == pytest.approx(1.0)

    # Cross year-end into leap year: 2 days in 2023, 1 day in 2024
    assert year_fraction(date(2023, 12, 30), date(2024, 1, 2), conv) == pytest.approx(
        2 / 365 + 1 / 366
    )

    # ISDA 2006 golden example across 2003-2004
    assert year_fraction(date(2003, 11, 1), date(2004, 5, 1), conv) == pytest.approx(
        61 / 365 + 121 / 366
    )


def test_act_act_icma_golden_examples():
    conv = DayCountConvention.ACT_ACT_ICMA
    # Regular semi-annual coupon period (182 days in 2024 leap year)
    ref_s, ref_e = date(2024, 2, 15), date(2024, 8, 15)
    assert year_fraction(ref_s, ref_e, conv, ref_start=ref_s, ref_end=ref_e, frequency=2) == pytest.approx(0.5)

    # Accrued fraction inside the coupon period (90 days / (2 * 182))
    assert year_fraction(
        ref_s, date(2024, 5, 15), conv, ref_start=ref_s, ref_end=ref_e, frequency=2
    ) == pytest.approx(90 / (2 * 182))

    # Long first stub partitioned backward by notional 6M periods
    # Prior notional period: 2023-08-15 to 2024-02-15 = 184 days; Nov 15 -> Feb 15 = 92 days
    assert year_fraction(
        date(2023, 11, 15),
        date(2024, 8, 15),
        conv,
        ref_start=ref_s,
        ref_end=ref_e,
        frequency=2,
    ) == pytest.approx(92 / (2 * 184) + 182 / (2 * 182))


def test_act_act_icma_requires_reference_period():
    conv = DayCountConvention.ACT_ACT_ICMA
    d1, d2 = date(2024, 1, 1), date(2024, 7, 1)

    with pytest.raises(ValueError, match="ref_start, ref_end, frequency"):
        year_fraction(d1, d2, conv)

    with pytest.raises(ValueError, match=r"missing required argument\(s\): ref_end, frequency$"):
        year_fraction(d1, d2, conv, ref_start=d1)

    with pytest.raises(ValueError, match=r"missing required argument\(s\): frequency$"):
        year_fraction(d1, d2, conv, ref_start=d1, ref_end=d2)


def test_decimal_matches_float_precision():
    d1, d2 = date(2023, 12, 30), date(2024, 1, 2)
    dec = year_fraction_decimal(d1, d2, DayCountConvention.ACT_ACT_ISDA)
    flt = year_fraction(d1, d2, DayCountConvention.ACT_ACT_ISDA)
    assert float(dec) == pytest.approx(flt, rel=1e-15, abs=1e-15)


def _to_ql_date(d: date):
    import QuantLib as ql
    return ql.Date(d.day, d.month, d.year)


def test_daycount_quantlib_crosscheck_all_six_conventions():
    import QuantLib as ql
    from hypothesis import given, settings, strategies as st

    conventions = [
        (DayCountConvention.US_30_360, ql.Thirty360(ql.Thirty360.USA)),
        (DayCountConvention.E_30_360, ql.Thirty360(ql.Thirty360.EurobondBasis)),
        (DayCountConvention.ACT_360, ql.Actual360()),
        (DayCountConvention.ACT_365, ql.Actual365Fixed()),
        (DayCountConvention.ACT_ACT_ISDA, ql.ActualActual(ql.ActualActual.ISDA)),
    ]

    @given(
        d1=st.dates(min_value=date(1995, 1, 1), max_value=date(2050, 12, 31)),
        delta_days=st.integers(min_value=0, max_value=3650),
    )
    @settings(max_examples=200, deadline=None)
    def check_five(d1: date, delta_days: int):
        from datetime import timedelta
        d2 = d1 + timedelta(days=delta_days)
        qd1, qd2 = _to_ql_date(d1), _to_ql_date(d2)
        for our_conv, ql_dc in conventions:
            ours = year_fraction(d1, d2, our_conv)
            ql_val = ql_dc.yearFraction(qd1, qd2)
            assert ours == pytest.approx(ql_val, abs=1e-12), (
                f"{our_conv} mismatch on {d1} -> {d2}: ours={ours}, ql={ql_val}"
            )

    check_five()

    # Cross-check ACT/ACT ICMA against QuantLib ActualActual.ISMA on regular reference periods
    ql_icma = ql.ActualActual(ql.ActualActual.ISMA)
    for freq, months in [(1, 12), (2, 6), (4, 3), (12, 1)]:
        from bondengine.calendar import add_months
        ref_s = date(2024, 1, 15)
        ref_e = add_months(ref_s, months)
        # Check sub-intervals inside [ref_s, ref_e]
        for day_offset in (0, 1, 15, 29, 31):
            d_mid = min(ref_e, date.fromordinal(ref_s.toordinal() + day_offset))
            ours = year_fraction(
                ref_s,
                d_mid,
                DayCountConvention.ACT_ACT_ICMA,
                ref_start=ref_s,
                ref_end=ref_e,
                frequency=freq,
            )
            ql_val = ql_icma.yearFraction(
                _to_ql_date(ref_s),
                _to_ql_date(d_mid),
                _to_ql_date(ref_s),
                _to_ql_date(ref_e),
            )
            assert ours == pytest.approx(ql_val, abs=1e-12)
