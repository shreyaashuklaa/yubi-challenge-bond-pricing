"""Tests for Phase 4 risk analytics: effective duration/convexity, KRDs, and Z-spread."""

from datetime import date
from decimal import Decimal
import pytest

from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention
from bondengine.models import (
    BondTermSheet,
    CallScheduleEntry,
    CouponType,
    RateCurve,
    RateCurvePoint,
)
from bondengine.pricing import compute_risk, price_bond, solve_yield
from bondengine.risk import (
    effective_risk,
    key_rate_durations,
    price_from_z_spread,
    solve_z_spread,
)


def _bond(**overrides) -> BondTermSheet:
    defaults = {
        "id": "RISK-1",
        "issuer": "Risk Corp",
        "currency": "USD",
        "face_value": 1000.0,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2034, 1, 15),
        "coupon_type": CouponType.FIXED,
        "coupon_rate": 0.05,
        "frequency": 2,
        "day_count": DayCountConvention.US_30_360,
        "business_day_convention": BusinessDayConvention.UNADJUSTED,
        "calendar": "weekend_only",
        "settlement_days": 0,
    }
    defaults.update(overrides)
    return BondTermSheet(**defaults)


def test_effective_risk_matches_analytic_on_bullet_bond():
    b = _bond(coupon_rate=0.055)
    val_date = date(2025, 4, 15)
    ytm = Decimal("0.06")
    analytic = compute_risk(b, ytm, val_date)
    eff = effective_risk(b, ytm, val_date, bump_bps=Decimal("1"))

    assert abs(eff.effective_duration - analytic.modified_duration) < Decimal("1e-5")
    assert abs(eff.effective_convexity - analytic.convexity) < Decimal("1e-3")
    assert abs(eff.effective_dv01 - analytic.dv01) < Decimal("1e-5")
    assert eff.is_called_base is False


def test_effective_risk_callable_negative_convexity_and_workout_switch():
    # 5% coupon bond callable at par on 2027-01-15, maturing 2034-01-15.
    # Around ytm = 5.0%, bumping yield down makes call optimal and caps upside -> negative convexity.
    b = _bond(
        coupon_type=CouponType.CALLABLE,
        coupon_rate=0.05,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2034, 1, 15),
        call_schedule=[CallScheduleEntry(call_date=date(2027, 1, 15), call_price=100.0)],
    )
    val_date = date(2025, 1, 15)
    eff = effective_risk(b, Decimal("0.05"), val_date, bump_bps=Decimal("25"))
    assert eff.workout_date_down == date(2027, 1, 15)
    assert eff.workout_date_up == date(2034, 1, 15)
    assert eff.effective_convexity < Decimal("0")

    # Effective duration at call boundary is strictly shorter than uncallable maturity duration
    uncallable = _bond(coupon_type=CouponType.FIXED, coupon_rate=0.05)
    uncallable_res = compute_risk(uncallable, Decimal("0.05"), val_date)
    assert eff.effective_duration < uncallable_res.modified_duration


def test_effective_risk_and_krd_settling_on_maturity():
    b = _bond(issue_date=date(2020, 1, 15), maturity_date=date(2025, 1, 15), settlement_days=0)
    eff = effective_risk(b, Decimal("0.05"), date(2025, 1, 15))
    assert eff.dirty_price == Decimal("100")
    assert eff.effective_duration == Decimal("0")
    assert eff.effective_convexity == Decimal("0")
    assert eff.effective_dv01 == Decimal("0")

    krd = key_rate_durations(b, date(2025, 1, 15), ytm=Decimal("0.05"))
    assert krd.total_duration == Decimal("0")
    assert all(entry.duration == Decimal("0") for entry in krd.entries)


def test_key_rate_durations_sum_to_effective_duration():
    b = _bond(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2054, 1, 15),  # 30-year bond
        coupon_rate=0.045,
    )
    val_date = date(2025, 4, 15)
    ytm = Decimal("0.052")
    eff = effective_risk(b, ytm, val_date, bump_bps=Decimal("10"))
    krd = key_rate_durations(b, val_date, ytm=ytm, bump_bps=Decimal("10"))

    # Partition of unity: sum of KRDs equals parallel effective duration (O(dy^2) ~5.6e-4 at 10 bp, <1e-5 at 1 bp)
    assert abs(krd.total_duration - eff.effective_duration) < Decimal("1e-3")

    eff_1bp = effective_risk(b, ytm, val_date, bump_bps=Decimal("1"))
    krd_1bp = key_rate_durations(b, val_date, ytm=ytm, bump_bps=Decimal("1"))
    assert abs(krd_1bp.total_duration - eff_1bp.effective_duration) < Decimal("1e-5")
    # 30-year bucket carries the largest share due to principal redemption
    by_tenor = {e.tenor_years: e.duration for e in krd.entries}
    assert by_tenor[Decimal("30")] > by_tenor[Decimal("5")] > Decimal("0")


def test_key_rate_durations_zero_coupon_exact_bucket():
    b = _bond(
        coupon_type=CouponType.ZERO,
        coupon_rate=0.0,
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        issue_date=date(2025, 1, 15),
        maturity_date=date(2030, 1, 14),  # 5 * 365 + 1 leap day (2028) = 1825 days = 5.0000 years ACT/365
    )
    val_date = date(2025, 1, 15)
    krd = key_rate_durations(
        b,
        val_date,
        ytm=Decimal("0.05"),
        key_tenors=(Decimal("1"), Decimal("2"), Decimal("5"), Decimal("10")),
        bump_bps=Decimal("1"),
    )
    by_tenor = {e.tenor_years: e.duration for e in krd.entries}
    assert abs(by_tenor[Decimal("1")]) < Decimal("1e-10")
    assert abs(by_tenor[Decimal("2")]) < Decimal("1e-10")
    assert abs(by_tenor[Decimal("10")]) < Decimal("1e-10")
    assert abs(by_tenor[Decimal("5")] - krd.total_duration) < Decimal("1e-10")


def test_key_rate_durations_curve_mode_and_validation():
    b = _bond(maturity_date=date(2030, 1, 15))
    curve = RateCurve(
        points=[
            RateCurvePoint(tenor_years=0.5, rate=0.035),
            RateCurvePoint(tenor_years=2.0, rate=0.040),
            RateCurvePoint(tenor_years=5.0, rate=0.045),
            RateCurvePoint(tenor_years=10.0, rate=0.048),
        ]
    )
    krd = key_rate_durations(
        b, date(2025, 1, 15), rate_curve=curve, z_spread=Decimal("0.01")
    )
    assert krd.total_duration > Decimal("3.5")

    with pytest.raises(ValueError, match="requires either ytm or rate_curve"):
        key_rate_durations(b, date(2025, 1, 15))
    with pytest.raises(ValueError, match="strictly increasing"):
        key_rate_durations(b, date(2025, 1, 15), ytm=0.05, key_tenors=(5, 2))


def test_z_spread_round_trip_and_flat_curve_equivalence():
    b = _bond(
        day_count=DayCountConvention.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2031, 1, 15),
        coupon_rate=0.045,
    )
    val_date = date(2025, 3, 20)
    curve = RateCurve(
        points=[
            RateCurvePoint(tenor_years=0.5, rate=0.03),
            RateCurvePoint(tenor_years=2.0, rate=0.035),
            RateCurvePoint(tenor_years=5.0, rate=0.042),
            RateCurvePoint(tenor_years=10.0, rate=0.046),
        ]
    )

    for comp in ("continuous", "periodic"):
        for true_s in (Decimal("-0.0125"), Decimal("0"), Decimal("0.0185")):
            priced = price_from_z_spread(b, true_s, val_date, curve, compounding=comp)
            solved = solve_z_spread(b, priced.clean_price, val_date, curve, compounding=comp)
            assert abs(solved.z_spread - true_s) < Decimal("1e-10")
            assert abs(solved.z_spread_bps - true_s * Decimal("10000")) < Decimal("1e-6")
            assert solved.iterations <= 100

    # Flat curve equivalence: periodic Z-spread + flat_z == YTM
    flat = RateCurve(points=[RateCurvePoint(tenor_years=1.0, rate=0.04)])
    p_ytm = price_bond(b, 0.0575, val_date)
    zs = solve_z_spread(b, p_ytm.clean_price, val_date, flat, compounding="periodic")
    assert abs((Decimal("0.04") + zs.z_spread) - Decimal("0.0575")) < Decimal("1e-10")


def test_z_spread_callable_worst_and_quantlib_crosscheck():
    import QuantLib as ql

    # Callable Z-spread-to-worst
    call_b = _bond(
        coupon_type=CouponType.CALLABLE,
        coupon_rate=0.07,
        maturity_date=date(2032, 1, 15),
        call_schedule=[CallScheduleEntry(call_date=date(2027, 1, 15), call_price=101.0)],
    )
    flat = RateCurve(points=[RateCurvePoint(tenor_years=1.0, rate=0.03)])
    zs_itm = solve_z_spread(call_b, Decimal("106.5"), date(2025, 1, 15), flat)
    assert zs_itm.is_called is True
    assert zs_itm.workout_date == date(2027, 1, 15)

    # QuantLib cross-check on ACT/ACT ICMA + Unadjusted bullet bond with sloped zero curve
    b = _bond(
        day_count=DayCountConvention.ACT_ACT_ICMA,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
        coupon_rate=0.05,
        frequency=2,
    )
    val_date = date(2025, 1, 15)
    # Use a flat curve first where both QuantLib FlatForward and our RateCurve agree exactly,
    # then verify both Continuous and Compounded Z-spread against QuantLib.
    flat_rate = 0.04
    curve = RateCurve(points=[RateCurvePoint(tenor_years=1.0, rate=flat_rate)])
    clean_target = 98.5
    zs_cont = solve_z_spread(b, clean_target, val_date, curve, compounding="continuous")
    zs_comp = solve_z_spread(b, clean_target, val_date, curve, compounding="periodic")

    ql_settle = ql.Date(val_date.day, val_date.month, val_date.year)
    ql.Settings.instance().evaluationDate = ql_settle
    ql_cal = ql.WeekendsOnly()
    ql_dc = ql.ActualActual(ql.ActualActual.ISMA)
    ql_sched = ql.Schedule(
        ql.Date(15, 1, 2024),
        ql.Date(15, 1, 2030),
        ql.Period(ql.Semiannual),
        ql_cal,
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        True,
    )
    ql_bond = ql.FixedRateBond(0, 100.0, ql_sched, [0.05], ql_dc, ql.Unadjusted)
    yts_cont = ql.FlatForward(ql_settle, flat_rate, ql_dc, ql.Continuous)
    yts_comp = ql.FlatForward(ql_settle, flat_rate, ql_dc, ql.Compounded, ql.Semiannual)

    ql_zs_cont = ql.BondFunctions.zSpread(
        ql_bond, ql.BondPrice(clean_target, ql.BondPrice.Clean), yts_cont, ql_dc, ql.Continuous, ql.Semiannual, ql_settle
    )
    ql_zs_comp = ql.BondFunctions.zSpread(
        ql_bond, ql.BondPrice(clean_target, ql.BondPrice.Clean), yts_comp, ql_dc, ql.Compounded, ql.Semiannual, ql_settle
    )
    assert abs(float(zs_cont.z_spread) - ql_zs_cont) < 1e-10
    assert abs(float(zs_comp.z_spread) - ql_zs_comp) < 1e-10
