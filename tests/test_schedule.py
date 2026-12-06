"""Unit, property, and QuantLib cross-check tests for Phase 2 schedules."""

from datetime import date
import pytest
from hypothesis import given, settings, strategies as st

from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention
from bondengine.models import (
    AmortizationEntry,
    BondTermSheet,
    CallScheduleEntry,
    CouponType,
    RateCurve,
    RateCurvePoint,
    StepUpEntry,
    StubConvention,
)
from bondengine.schedule import (
    compute_settlement_date,
    generate_schedule,
    truncate_schedule_to_call,
)


def _base_bond(**overrides) -> BondTermSheet:
    defaults = {
        "id": "TEST-1",
        "issuer": "Test Corp",
        "currency": "USD",
        "face_value": 1000.0,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2026, 1, 15),
        "coupon_type": CouponType.FIXED,
        "coupon_rate": 0.05,
        "frequency": 2,
        "day_count": DayCountConvention.US_30_360,
        "business_day_convention": BusinessDayConvention.MODIFIED_FOLLOWING,
        "calendar": "US",
        "settlement_days": 1,
    }
    defaults.update(overrides)
    return BondTermSheet(**defaults)


def test_zero_coupon_schedule():
    bond = _base_bond(
        coupon_type=CouponType.ZERO,
        coupon_rate=0.0,
        frequency=0,
        maturity_date=date(2027, 1, 15),
    )
    sched = generate_schedule(bond)
    assert len(sched) == 1
    cf = sched[0]
    assert cf.coupon_amount == 0.0
    assert cf.principal_amount == 1000.0
    assert cf.total_amount == 1000.0
    assert cf.kind == "zero_redemption"


def test_fixed_frequencies_backward_from_maturity():
    for freq, expected_len in [(1, 2), (2, 4), (4, 8), (12, 24)]:
        bond = _base_bond(frequency=freq)
        sched = generate_schedule(bond)
        assert len(sched) == expected_len
        assert sched[0].accrual_start == bond.issue_date
        assert sched[-1].accrual_end == bond.maturity_date
        assert sum(cf.principal_amount for cf in sched) == pytest.approx(1000.0)


def test_stub_conventions():
    # 2024-03-01 to 2026-01-15 semi-annual -> regular dates backward:
    # 2026-01-15, 2025-07-15, 2025-01-15, 2024-07-15 (and 2024-01-15 < issue)
    short_front = _base_bond(
        issue_date=date(2024, 3, 1),
        maturity_date=date(2026, 1, 15),
        stub_convention=StubConvention.SHORT_FRONT,
    )
    s_sf = generate_schedule(short_front)
    assert [(cf.accrual_start, cf.accrual_end) for cf in s_sf] == [
        (date(2024, 3, 1), date(2024, 7, 15)),
        (date(2024, 7, 15), date(2025, 1, 15)),
        (date(2025, 1, 15), date(2025, 7, 15)),
        (date(2025, 7, 15), date(2026, 1, 15)),
    ]
    assert s_sf[0].is_stub is True
    assert all(not cf.is_stub for cf in s_sf[1:])

    long_front = _base_bond(
        issue_date=date(2024, 3, 1),
        maturity_date=date(2026, 1, 15),
        stub_convention=StubConvention.LONG_FRONT,
    )
    s_lf = generate_schedule(long_front)
    assert [(cf.accrual_start, cf.accrual_end) for cf in s_lf] == [
        (date(2024, 3, 1), date(2025, 1, 15)),
        (date(2025, 1, 15), date(2025, 7, 15)),
        (date(2025, 7, 15), date(2026, 1, 15)),
    ]
    assert s_lf[0].is_stub is True

    short_back = _base_bond(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2025, 10, 1),
        stub_convention=StubConvention.SHORT_BACK,
    )
    s_sb = generate_schedule(short_back)
    assert [(cf.accrual_start, cf.accrual_end) for cf in s_sb] == [
        (date(2024, 1, 15), date(2024, 7, 15)),
        (date(2024, 7, 15), date(2025, 1, 15)),
        (date(2025, 1, 15), date(2025, 7, 15)),
        (date(2025, 7, 15), date(2025, 10, 1)),
    ]
    assert s_sb[-1].is_stub is True

    long_back = _base_bond(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2025, 10, 1),
        stub_convention=StubConvention.LONG_BACK,
    )
    s_lb = generate_schedule(long_back)
    assert [(cf.accrual_start, cf.accrual_end) for cf in s_lb] == [
        (date(2024, 1, 15), date(2024, 7, 15)),
        (date(2024, 7, 15), date(2025, 1, 15)),
        (date(2025, 1, 15), date(2025, 10, 1)),
    ]
    assert s_lb[-1].is_stub is True


def test_end_of_month_rule_and_feb_29():
    # Maturity Feb 28, 2026 with EOM=True aligns backward to Feb 29, 2024 and Aug 31
    bond_eom = _base_bond(
        issue_date=date(2024, 2, 29),
        maturity_date=date(2026, 2, 28),
        end_of_month=True,
        frequency=2,
    )
    sched_eom = generate_schedule(bond_eom)
    assert [(cf.accrual_start, cf.accrual_end) for cf in sched_eom] == [
        (date(2024, 2, 29), date(2024, 8, 31)),
        (date(2024, 8, 31), date(2025, 2, 28)),
        (date(2025, 2, 28), date(2025, 8, 31)),
        (date(2025, 8, 31), date(2026, 2, 28)),
    ]
    assert all(not cf.is_stub for cf in sched_eom)

    # Without EOM, stepping backward from Feb 28 stays on day 28 (so Feb 28 -> Aug 28)
    bond_no_eom = _base_bond(
        issue_date=date(2024, 2, 28),
        maturity_date=date(2026, 2, 28),
        end_of_month=False,
        frequency=2,
    )
    sched_no_eom = generate_schedule(bond_no_eom)
    assert [(cf.accrual_start, cf.accrual_end) for cf in sched_no_eom] == [
        (date(2024, 2, 28), date(2024, 8, 28)),
        (date(2024, 8, 28), date(2025, 2, 28)),
        (date(2025, 2, 28), date(2025, 8, 28)),
        (date(2025, 8, 28), date(2026, 2, 28)),
    ]


def test_step_up_bond_schedule():
    bond = _base_bond(
        coupon_type=CouponType.STEP_UP,
        coupon_rate=0.04,
        frequency=1,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        step_up_schedule=[
            StepUpEntry(effective_date=date(2025, 1, 15), coupon_rate=0.05),
            StepUpEntry(effective_date=date(2026, 1, 15), coupon_rate=0.06),
        ],
    )
    sched = generate_schedule(bond)
    assert [cf.coupon_rate for cf in sched] == [0.04, 0.05, 0.06]
    assert [cf.coupon_amount for cf in sched] == pytest.approx([40.0, 50.0, 60.0])


def test_amortizing_bond_schedule():
    bond = _base_bond(
        coupon_type=CouponType.AMORTIZING,
        coupon_rate=0.06,
        frequency=1,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        amortization_schedule=[
            AmortizationEntry(date=date(2025, 1, 15), principal_pct=0.25),
            AmortizationEntry(date=date(2026, 1, 15), principal_pct=0.25),
        ],
    )
    sched = generate_schedule(bond)
    assert [cf.notional for cf in sched] == pytest.approx([1000.0, 750.0, 500.0])
    assert [cf.principal_amount for cf in sched] == pytest.approx([250.0, 250.0, 500.0])
    assert [cf.coupon_amount for cf in sched] == pytest.approx([60.0, 45.0, 30.0])


def test_floating_bond_schedule_requires_curve_and_projects_rates():
    bond = _base_bond(
        coupon_type=CouponType.FLOATING,
        coupon_rate=0.0,
        spread=0.01,
        frequency=2,
        day_count=DayCountConvention.ACT_365,
    )
    with pytest.raises(ValueError, match="requires a rate_curve"):
        generate_schedule(bond)

    curve = RateCurve(
        points=[
            RateCurvePoint(tenor_years=0.0, rate=0.04),
            RateCurvePoint(tenor_years=5.0, rate=0.04),
        ]
    )
    sched = generate_schedule(bond, valuation_date=bond.issue_date, rate_curve=curve)
    assert len(sched) == 4
    # Flat 4% continuously compounded forward over ~0.5y is ~4.04% + 1% spread
    for cf in sched:
        assert 0.050 < cf.coupon_rate < 0.051
        assert cf.coupon_amount > 0.0


def test_callable_schedule_truncation():
    bond = _base_bond(
        coupon_type=CouponType.CALLABLE,
        coupon_rate=0.06,
        frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        call_schedule=[
            CallScheduleEntry(call_date=date(2025, 1, 15), call_price=102.0),
            CallScheduleEntry(call_date=date(2025, 4, 15), call_price=100.0),
        ],
    )
    full = generate_schedule(bond)

    # Call on regular coupon date: full coupon + call price (102 per 100 = 1020 on 1000 face)
    on_coupon = truncate_schedule_to_call(full, bond, date(2025, 1, 15), 102.0)
    assert len(on_coupon) == 2
    assert on_coupon[-1].coupon_amount == pytest.approx(30.0)
    assert on_coupon[-1].principal_amount == pytest.approx(1020.0)

    # Mid-period call: accrued coupon up to call_date + call price (100 per 100 = 1000)
    mid_period = truncate_schedule_to_call(full, bond, date(2025, 4, 15), 100.0)
    assert len(mid_period) == 3
    assert mid_period[-1].accrual_end == date(2025, 4, 15)
    assert mid_period[-1].coupon_amount == pytest.approx(15.0)
    assert mid_period[-1].principal_amount == pytest.approx(1000.0)


def test_settlement_lag_skips_weekends_and_holidays():
    bond = _base_bond(calendar="US", settlement_days=2)
    # Thursday 2025-07-03 + 2 business days skips Fri July 4 (US holiday) and weekend -> Tue July 8
    settle = compute_settlement_date(date(2025, 7, 3), bond)
    assert settle == date(2025, 7, 8)


def test_term_sheet_validation_rejects_bad_inputs():
    with pytest.raises(ValueError, match="finite"):
        _base_bond(coupon_rate=float("nan"))
    with pytest.raises(ValueError, match="finite"):
        _base_bond(face_value=float("inf"))
    with pytest.raises(ValueError, match="maturity_date"):
        _base_bond(issue_date=date(2026, 1, 15), maturity_date=date(2026, 1, 15))
    with pytest.raises(ValueError, match="Zero-coupon bond"):
        _base_bond(coupon_type=CouponType.ZERO, coupon_rate=0.05)


def test_schedule_payment_dates_property_hypothesis():
    cals = ["US", "UK", "TARGET", "weekend_only"]
    bdcs = [
        BusinessDayConvention.FOLLOWING,
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.PRECEDING,
    ]

    @given(
        issue=st.dates(min_value=date(2020, 1, 1), max_value=date(2025, 12, 31)),
        years=st.integers(min_value=1, max_value=10),
        freq=st.sampled_from([1, 2, 4, 12]),
        cal_name=st.sampled_from(cals),
        bdc=st.sampled_from(bdcs),
        eom=st.booleans(),
    )
    @settings(max_examples=100, deadline=None)
    def check(issue: date, years: int, freq: int, cal_name: str, bdc: BusinessDayConvention, eom: bool):
        maturity = date(issue.year + years, issue.month, min(issue.day, 28))
        bond = _base_bond(
            issue_date=issue,
            maturity_date=maturity,
            frequency=freq,
            calendar=cal_name,
            business_day_convention=bdc,
            end_of_month=eom,
        )
        cal = load_calendar(cal_name)
        sched = generate_schedule(bond, calendar=cal)
        assert len(sched) >= 1
        for cf in sched:
            assert cal.is_business_day(cf.payment_date)
            assert cf.accrual_end > cf.accrual_start

    check()


def test_schedule_quantlib_crosscheck():
    import QuantLib as ql

    ql_freqs = {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}
    cal = load_calendar("weekend_only")
    ql_cal = ql.WeekendsOnly()

    cases = [
        (date(2024, 1, 15), date(2028, 1, 15), 2, True, StubConvention.SHORT_FRONT),
        (date(2024, 3, 1), date(2027, 1, 15), 2, True, StubConvention.SHORT_FRONT),
        (date(2024, 2, 29), date(2028, 2, 29), 1, True, StubConvention.SHORT_FRONT),
        (date(2024, 4, 30), date(2026, 10, 31), 4, True, StubConvention.SHORT_FRONT),
        (date(2024, 1, 15), date(2025, 10, 1), 2, False, StubConvention.SHORT_BACK),
    ]
    for issue, mat, freq, eom, stub in cases:
        bond = _base_bond(
            issue_date=issue,
            maturity_date=mat,
            frequency=freq,
            end_of_month=eom,
            stub_convention=stub,
            calendar="weekend_only",
            business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
        )
        sched = generate_schedule(bond, calendar=cal)

        ql_gen = (
            ql.DateGeneration.Forward
            if stub in (StubConvention.SHORT_BACK, StubConvention.LONG_BACK)
            else ql.DateGeneration.Backward
        )
        ql_sched = ql.Schedule(
            ql.Date(issue.day, issue.month, issue.year),
            ql.Date(mat.day, mat.month, mat.year),
            ql.Period(ql_freqs[freq]),
            ql_cal,
            ql.Unadjusted,
            ql.Unadjusted,
            ql_gen,
            eom,
        )
        ql_dates = [date(d.year(), d.month(), d.dayOfMonth()) for d in ql_sched]
        our_dates = [sched[0].accrual_start] + [cf.accrual_end for cf in sched]
        assert our_dates == ql_dates

        # Also check payment date adjustments match QuantLib ModifiedFollowing
        for cf in sched:
            qd = ql_cal.adjust(
                ql.Date(cf.accrual_end.day, cf.accrual_end.month, cf.accrual_end.year),
                ql.ModifiedFollowing,
            )
            assert cf.payment_date == date(qd.year(), qd.month(), qd.dayOfMonth())
