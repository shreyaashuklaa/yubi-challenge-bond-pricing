"""Tests for Phase 3 Decimal pricing, yield solver, analytic risk, and QuantLib cross-check."""

from datetime import date, timedelta
from decimal import Decimal
import random
import pytest
from hypothesis import given, settings, strategies as st

from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention, year_fraction_decimal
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
from bondengine.pricing import accrued_interest, compute_risk, price_bond, solve_yield


def _bond(**overrides) -> BondTermSheet:
    defaults = {
        "id": "BOND-1",
        "issuer": "Acme Treasury",
        "currency": "USD",
        "face_value": 1000.0,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2029, 1, 15),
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


def test_price_yield_round_trip_hypothesis():
    @given(
        coupon=st.floats(min_value=0.0, max_value=0.12, allow_nan=False, allow_infinity=False),
        ytm=st.floats(min_value=-0.08, max_value=0.35, allow_nan=False, allow_infinity=False),
        freq=st.sampled_from([1, 2, 4]),
        dc=st.sampled_from(
            [
                DayCountConvention.US_30_360,
                DayCountConvention.E_30_360,
                DayCountConvention.ACT_360,
                DayCountConvention.ACT_365,
                DayCountConvention.ACT_ACT_ISDA,
                DayCountConvention.ACT_ACT_ICMA,
            ]
        ),
        offset_days=st.integers(min_value=0, max_value=900),
    )
    @settings(max_examples=100, deadline=None)
    def check(coupon: float, ytm: float, freq: int, dc: DayCountConvention, offset_days: int):
        b = _bond(coupon_rate=round(coupon, 4), frequency=freq, day_count=dc, settlement_days=1)
        val_date = date(2024, 2, 1) + timedelta(days=offset_days)
        priced = price_bond(b, round(ytm, 6), val_date)
        solved = solve_yield(b, priced.clean_price, val_date, price_type="clean")
        re_priced = price_bond(b, solved.ytm, val_date)
        assert abs(re_priced.clean_price - priced.clean_price) < Decimal("1e-10")
        assert abs(solved.ytm - priced.ytm) < Decimal("1e-10")

    check()


def test_yield_equals_coupon_on_coupon_date_gives_par():
    for dc in (
        DayCountConvention.US_30_360,
        DayCountConvention.E_30_360,
        DayCountConvention.ACT_ACT_ICMA,
    ):
        for freq in (1, 2, 4, 12):
            b = _bond(
                coupon_rate=0.06,
                frequency=freq,
                day_count=dc,
                settlement_days=0,
                issue_date=date(2024, 1, 15),
                maturity_date=date(2029, 1, 15),
            )
            res = price_bond(b, 0.06, date(2025, 1, 15))
            assert res.accrued_interest == Decimal("0")
            assert abs(res.clean_price - Decimal("100")) < Decimal("1e-11")
            assert abs(res.dirty_price - Decimal("100")) < Decimal("1e-11")


def test_price_strictly_decreasing_in_yield():
    b = _bond(issue_date=date(2024, 1, 15), maturity_date=date(2034, 1, 15))
    val_date = date(2025, 4, 10)
    yields = [-0.05, -0.01, 0.0, 0.0001, 0.03, 0.05, 0.12, 0.45]
    prices = [price_bond(b, y, val_date).dirty_price for y in yields]
    for p_hi, p_lo in zip(prices, prices[1:]):
        assert p_hi > p_lo


def test_dirty_equals_clean_plus_accrued_and_accrued_bounds():
    b = _bond(coupon_rate=0.08, frequency=2, settlement_days=1)
    # On coupon date (settlement_date = 2025-01-15 via val_date = 2025-01-14)
    res_coupon = price_bond(b, 0.05, date(2025, 1, 14))
    assert res_coupon.settlement_date == date(2025, 1, 15)
    assert res_coupon.accrued_interest == Decimal("0")
    assert res_coupon.dirty_price == res_coupon.clean_price + res_coupon.accrued_interest

    # Mid-period
    one_coupon = Decimal("100") * Decimal("0.08") / Decimal("2")
    for day in (date(2025, 2, 10), date(2025, 4, 15), date(2025, 7, 11)):
        res = price_bond(b, 0.05, day)
        assert res.dirty_price == res.clean_price + res.accrued_interest
        assert Decimal("0") <= res.accrued_interest <= one_coupon


def test_discounted_cash_flows_sum_to_dirty_price():
    b = _bond(
        issue_date=date(2024, 3, 1),
        maturity_date=date(2030, 1, 15),
        stub_convention=StubConvention.SHORT_FRONT,
        day_count=DayCountConvention.ACT_ACT_ICMA,
    )
    res = price_bond(b, 0.0475, date(2025, 5, 20))
    dcf_sum = sum(cf.present_value_per_100 for cf in res.discounted_cash_flows)
    assert abs(dcf_sum - res.dirty_price) < Decimal("1e-10")


def test_zero_coupon_macaulay_duration_equals_time_to_maturity():
    for dc in (DayCountConvention.ACT_365, DayCountConvention.ACT_ACT_ISDA, DayCountConvention.US_30_360):
        b = _bond(
            coupon_type=CouponType.ZERO,
            coupon_rate=0.0,
            frequency=2,
            day_count=dc,
            settlement_days=1,
            issue_date=date(2024, 1, 15),
            maturity_date=date(2031, 7, 15),
        )
        val_date = date(2025, 3, 10)
        res = compute_risk(b, 0.052, val_date)
        ttm = year_fraction_decimal(res.settlement_date, b.maturity_date, dc)
        assert abs(res.macaulay_duration - ttm) < Decimal("1e-11")
        expected_mod = res.macaulay_duration / (Decimal("1") + Decimal("0.052") / Decimal("2"))
        assert abs(res.modified_duration - expected_mod) < Decimal("1e-11")


def test_analytic_dv01_matches_bump_and_reprice():
    b = _bond(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2034, 1, 15),
        coupon_rate=0.055,
        frequency=2,
    )
    val_date = date(2025, 4, 15)
    y = Decimal("0.062")
    res = compute_risk(b, y, val_date)

    # Central DV01 at 1 bp (<1e-6) and 0.1 bp (<1e-9)
    bump = Decimal("0.0001")  # 1 bp
    p_up = price_bond(b, y + bump, val_date).dirty_price
    p_dn = price_bond(b, y - bump, val_date).dirty_price
    central_dv01 = (p_dn - p_up) / Decimal("2")
    assert abs(res.dv01 - central_dv01) < Decimal("1e-6")

    bump_fine = Decimal("0.00001")  # 0.1 bp
    p_up_f = price_bond(b, y + bump_fine, val_date).dirty_price
    p_dn_f = price_bond(b, y - bump_fine, val_date).dirty_price
    fine_dv01 = (p_dn_f - p_up_f) / (Decimal("2") * bump_fine) * Decimal("0.0001")
    assert abs(res.dv01 - fine_dv01) < Decimal("1e-9")

    # 1 bp one-sided 2nd-order Taylor matches to <1e-8
    t2_1bp = res.dirty_price * (
        Decimal("1")
        - res.modified_duration * bump
        + Decimal("0.5") * res.convexity * bump * bump
    )
    assert abs(p_up - t2_1bp) < Decimal("1e-8")

    # 10 bp one-sided 2nd-order Taylor matches to <1e-5
    dy_small = Decimal("0.001")
    p_small = price_bond(b, y + dy_small, val_date).dirty_price
    taylor_small = res.dirty_price * (
        Decimal("1")
        - res.modified_duration * dy_small
        + Decimal("0.5") * res.convexity * dy_small * dy_small
    )
    assert abs(p_small - taylor_small) < Decimal("1e-5")

    # 50 bp one-sided shock compared against 4th-order Taylor estimate (strict <1e-6)
    dy = Decimal("0.005")
    p_up50 = price_bond(b, y + dy, val_date).dirty_price
    base = Decimal("1") + y / Decimal(b.frequency)
    inv_f = Decimal("1") / Decimal(b.frequency)
    d3_p = Decimal("0")
    d4_p = Decimal("0")
    for dcf_row in res.discounted_cash_flows:
        tau = dcf_row.time_years
        pv = dcf_row.present_value_per_100
        d3_p -= tau * (tau + inv_f) * (tau + Decimal("2") * inv_f) * pv / (base ** 3)
        d4_p += (
            tau * (tau + inv_f) * (tau + Decimal("2") * inv_f) * (tau + Decimal("3") * inv_f)
            * pv / (base ** 4)
        )
    taylor4_up50 = (
        res.dirty_price
        - res.dirty_price * res.modified_duration * dy
        + Decimal("0.5") * res.dirty_price * res.convexity * dy * dy
        + d3_p * (dy ** 3) / Decimal("6")
        + d4_p * (dy ** 4) / Decimal("24")
    )
    assert abs(p_up50 - taylor4_up50) < Decimal("1e-6")


def test_edge_cases_negative_zero_100y_tomorrow_and_matured():
    # Negative yield and near-zero yield
    b = _bond(coupon_rate=0.01, maturity_date=date(2029, 1, 15), settlement_days=0)
    for y in (-0.035, -0.0001, 0.0, 1e-8, 0.45):
        res = price_bond(b, y, date(2025, 3, 15))
        solved = solve_yield(b, res.clean_price, date(2025, 3, 15))
        assert abs(solved.ytm - Decimal(str(y))) < Decimal("1e-10")

    # 0% coupon fixed bond and zero-coupon bond
    b_zero_coupon = _bond(
        coupon_type=CouponType.ZERO,
        coupon_rate=0.0,
        frequency=2,
        settlement_days=0,
        day_count=DayCountConvention.ACT_365,
    )
    rz = price_bond(b_zero_coupon, 0.05, date(2025, 1, 15))
    sz = solve_yield(b_zero_coupon, rz.clean_price, date(2025, 1, 15))
    assert abs(sz.ytm - Decimal("0.05")) < Decimal("1e-11")

    # 100-year tenor
    b_100y = _bond(
        issue_date=date(2025, 1, 15),
        maturity_date=date(2125, 1, 15),
        coupon_rate=0.045,
        frequency=2,
        settlement_days=0,
    )
    r100 = price_bond(b_100y, 0.05, date(2025, 6, 15))
    s100 = solve_yield(b_100y, r100.clean_price, date(2025, 6, 15))
    assert abs(s100.ytm - Decimal("0.05")) < Decimal("1e-11")

    # Maturing tomorrow (T+0: 1 day left; T+1: settles ON maturity without div-by-zero)
    b_t0 = _bond(issue_date=date(2020, 1, 15), maturity_date=date(2025, 1, 15), settlement_days=0)
    r_tmrw = price_bond(b_t0, 0.04, date(2025, 1, 14))
    assert r_tmrw.dirty_price > Decimal("100")
    s_tmrw = solve_yield(b_t0, r_tmrw.clean_price, date(2025, 1, 14))
    assert abs(s_tmrw.ytm - Decimal("0.04")) < Decimal("1e-10")

    b_t1 = _bond(issue_date=date(2020, 1, 15), maturity_date=date(2025, 1, 15), settlement_days=1)
    r_at_mat = price_bond(b_t1, 0.04, date(2025, 1, 14))
    assert r_at_mat.settlement_date == date(2025, 1, 15)
    assert r_at_mat.clean_price == Decimal("100")
    assert r_at_mat.dirty_price == Decimal("100")
    assert r_at_mat.macaulay_duration == Decimal("0")
    assert r_at_mat.dv01 == Decimal("0")
    with pytest.raises(ValueError, match="Cannot solve yield"):
        solve_yield(b_t1, 100.0, date(2025, 1, 14))

    # Already matured
    with pytest.raises(ValueError, match="already matured"):
        price_bond(b_t0, 0.04, date(2025, 1, 16))
    with pytest.raises(ValueError, match="before settlement_date"):
        price_bond(b_t1, 0.04, date(2025, 1, 15))


def test_solver_bracket_error_and_bisection_fallback():
    b = _bond(settlement_days=0)
    with pytest.raises(ValueError, match="No yield solution in bracket"):
        solve_yield(b, 200.0, date(2025, 1, 15), bracket=(-0.05, 0.50))

    # Deep discount with tight bracket forcing safeguarded bisection or hybrid path
    b_long = _bond(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2064, 1, 15),
        coupon_rate=0.01,
        settlement_days=0,
    )
    target = price_bond(b_long, 0.40, date(2025, 3, 15)).clean_price
    res = solve_yield(b_long, target, date(2025, 3, 15), bracket=(-0.80, 3.0))
    assert abs(res.ytm - Decimal("0.40")) < Decimal("1e-11")
    assert res.iterations <= 100


def test_callable_price_to_worst_and_yield_to_worst():
    # High coupon bond (7%) priced at low yield (3%) -> worth calling at 101 on 2026-01-15
    b = _bond(
        coupon_type=CouponType.CALLABLE,
        coupon_rate=0.07,
        frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
        settlement_days=0,
        call_schedule=[
            CallScheduleEntry(call_date=date(2026, 1, 15), call_price=101.0),
            CallScheduleEntry(call_date=date(2028, 1, 15), call_price=100.0),
        ],
    )
    res_low_y = price_bond(b, 0.03, date(2025, 1, 15))
    assert res_low_y.is_called is True
    assert res_low_y.workout_date == date(2026, 1, 15)
    assert res_low_y.clean_price < res_low_y.price_to_maturity_clean

    # Solve yield from that clean price -> YTW recovers 0.03 and workout_date 2026-01-15
    ytw = solve_yield(b, res_low_y.clean_price, date(2025, 1, 15))
    assert ytw.is_called is True
    assert ytw.workout_date == date(2026, 1, 15)
    assert abs(ytw.ytm - Decimal("0.03")) < Decimal("1e-11")

    # At high yield (10%), bond trades below par so maturity is worst
    res_high_y = price_bond(b, 0.10, date(2025, 1, 15))
    assert res_high_y.is_called is False
    assert res_high_y.workout_date == date(2030, 1, 15)

    # In-the-money callable priced from market clean price -> YTW returns call date
    itm_price = Decimal("105.0")
    ytw_itm = solve_yield(b, itm_price, date(2025, 1, 15))
    assert ytw_itm.is_called is True
    assert ytw_itm.workout_date == date(2026, 1, 15)

    # Deep out-of-the-money callable with imminent call date (call yield > 500%)
    # still returns maturity yield cleanly without failing on dominated call date
    b_imminent_call = _bond(
        coupon_type=CouponType.CALLABLE,
        coupon_rate=0.04,
        frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2030, 1, 15),
        settlement_days=0,
        call_schedule=[CallScheduleEntry(call_date=date(2025, 1, 20), call_price=100.0)],
    )
    ytw_otm = solve_yield(b_imminent_call, Decimal("85.0"), date(2025, 1, 15))
    assert ytw_otm.is_called is False
    assert ytw_otm.workout_date == date(2030, 1, 15)


def test_step_up_amortizing_and_floating_pricing():
    step_b = _bond(
        coupon_type=CouponType.STEP_UP,
        coupon_rate=0.04,
        frequency=1,
        maturity_date=date(2027, 1, 15),
        settlement_days=0,
        step_up_schedule=[StepUpEntry(effective_date=date(2026, 1, 15), coupon_rate=0.08)],
    )
    rs = price_bond(step_b, 0.05, date(2025, 1, 15))
    ss = solve_yield(step_b, rs.clean_price, date(2025, 1, 15))
    assert abs(ss.ytm - Decimal("0.05")) < Decimal("1e-11")

    amort_b = _bond(
        coupon_type=CouponType.AMORTIZING,
        coupon_rate=0.06,
        frequency=1,
        maturity_date=date(2027, 1, 15),
        settlement_days=0,
        amortization_schedule=[AmortizationEntry(date=date(2026, 1, 15), principal_pct=0.5)],
    )
    ra = price_bond(amort_b, 0.06, date(2025, 1, 15))
    assert abs(ra.clean_price - Decimal("100")) < Decimal("1e-11")

    curve = RateCurve(
        points=[
            RateCurvePoint(tenor_years=0.0, rate=0.04),
            RateCurvePoint(tenor_years=5.0, rate=0.045),
        ]
    )
    frn = _bond(
        coupon_type=CouponType.FLOATING,
        coupon_rate=0.0,
        spread=0.01,
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        settlement_days=0,
    )
    rf = price_bond(frn, 0.05, date(2025, 1, 15), rate_curve=curve)
    assert rf.dirty_price > Decimal("95")


def test_quantlib_crosscheck_200_random_bonds():
    import QuantLib as ql

    ql_dc_map = {
        DayCountConvention.US_30_360: ql.Thirty360(ql.Thirty360.USA),
        DayCountConvention.E_30_360: ql.Thirty360(ql.Thirty360.EurobondBasis),
        DayCountConvention.ACT_360: ql.Actual360(),
        DayCountConvention.ACT_365: ql.Actual365Fixed(),
        DayCountConvention.ACT_ACT_ISDA: ql.ActualActual(ql.ActualActual.ISDA),
        DayCountConvention.ACT_ACT_ICMA: ql.ActualActual(ql.ActualActual.ISMA),
    }
    ql_freq_map = {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly}
    ql_bdc_map = {
        BusinessDayConvention.UNADJUSTED: ql.Unadjusted,
        BusinessDayConvention.FOLLOWING: ql.Following,
        BusinessDayConvention.MODIFIED_FOLLOWING: ql.ModifiedFollowing,
        BusinessDayConvention.PRECEDING: ql.Preceding,
    }

    cal = load_calendar("weekend_only")
    ql_cal = ql.WeekendsOnly()
    rng = random.Random(42)

    # First check exact-agreement core (ACT/ACT ICMA with Unadjusted payment dates,
    # where w + i equals QuantLib's f * yearFraction(settle, cf_date) identically)
    for idx in range(25):
        dc = DayCountConvention.ACT_ACT_ICMA
        freq = [1, 2, 4][idx % 3]
        issue = date(2023, 1, 15) + timedelta(days=rng.randint(0, 60))
        mat = date(issue.year + rng.randint(2, 12), issue.month, min(issue.day, 28))
        val = issue + timedelta(days=rng.randint(10, 400))
        cpn = round(rng.uniform(0.01, 0.09), 4)
        yld = round(rng.uniform(-0.02, 0.12), 5)

        b = _bond(
            id=f"EXACT-{idx}",
            issue_date=issue,
            maturity_date=mat,
            coupon_rate=cpn,
            frequency=freq,
            day_count=dc,
            business_day_convention=BusinessDayConvention.UNADJUSTED,
            calendar="weekend_only",
            settlement_days=0,
            end_of_month=True,
        )
        res = price_bond(b, yld, val, calendar=cal)
        solved = solve_yield(b, res.clean_price, val, calendar=cal)

        ql_settle = ql.Date(val.day, val.month, val.year)
        ql.Settings.instance().evaluationDate = ql_settle
        ql_sched = ql.Schedule(
            ql.Date(issue.day, issue.month, issue.year),
            ql.Date(mat.day, mat.month, mat.year),
            ql.Period(ql_freq_map[freq]),
            ql_cal,
            ql.Unadjusted,
            ql.Unadjusted,
            ql.DateGeneration.Backward,
            True,
        )
        ql_dc = ql_dc_map[dc]
        ql_bond = ql.FixedRateBond(0, 100.0, ql_sched, [cpn], ql_dc, ql.Unadjusted)
        ql_clean = ql_bond.cleanPrice(yld, ql_dc, ql.Compounded, ql_freq_map[freq], ql_settle)
        ql_accrued = ql_bond.accruedAmount(ql_settle)
        ql_ytm = ql_bond.bondYield(
            ql.BondPrice(ql_clean, ql.BondPrice.Clean),
            ql_dc,
            ql.Compounded,
            ql_freq_map[freq],
            ql_settle,
        )
        assert abs(float(res.accrued_interest) - ql_accrued) < 1e-10
        assert abs(float(res.clean_price) - ql_clean) < 1e-9
        assert abs(float(solved.ytm) - ql_ytm) < 1e-9

    # Full 200 random bonds across all 6 day counts, BDCs, frequencies, zero/fixed,
    # and odd first (short_front) & odd last (short_back) stub periods
    max_clean = (0.0, "")
    max_dirty = (0.0, "")
    max_accrued = (0.0, "")
    max_ytm_roundtrip = (0.0, "")
    max_ytm_same_price = (0.0, "")
    max_non_act360_clean = (0.0, "")
    max_non_act360_ytm = (0.0, "")

    dcs = list(ql_dc_map.keys())
    bdcs = list(ql_bdc_map.keys())
    freqs = [1, 2, 4]
    odd_front_count = 0
    odd_back_count = 0

    for idx in range(200):
        dc = dcs[idx % len(dcs)]
        bdc = bdcs[idx % len(bdcs)]
        freq = freqs[idx % len(freqs)]
        is_zero = (idx % 10 == 0)

        issue = date(2022, 1, 1) + timedelta(days=rng.randint(0, 500))
        stub_mode = StubConvention.SHORT_FRONT
        if not is_zero and idx % 3 == 1:
            # Odd first period (short front stub)
            mat = date(issue.year + rng.randint(2, 15), issue.month, min(issue.day, 28)) + timedelta(days=23)
            odd_front_count += 1
        elif not is_zero and idx % 3 == 2:
            # Odd last period (short back stub via Forward generation)
            mat = date(issue.year + rng.randint(2, 15), issue.month, min(issue.day, 28)) + timedelta(days=23)
            stub_mode = StubConvention.SHORT_BACK
            odd_back_count += 1
        else:
            mat = date(issue.year + rng.randint(2, 15), issue.month, min(issue.day, 28))

        val = issue + timedelta(days=rng.randint(15, 500))
        while not cal.is_business_day(val):
            val += timedelta(days=1)

        cpn = 0.0 if is_zero else round(rng.uniform(0.005, 0.09), 4)
        yld = round(rng.uniform(-0.03, 0.14), 5)

        b = _bond(
            id=f"QL-{idx}",
            coupon_type=CouponType.ZERO if is_zero else CouponType.FIXED,
            issue_date=issue,
            maturity_date=mat,
            coupon_rate=cpn,
            frequency=freq,
            day_count=dc,
            business_day_convention=bdc,
            calendar="weekend_only",
            settlement_days=1,
            end_of_month=True,
            stub_convention=stub_mode,
        )
        res = price_bond(b, yld, val, calendar=cal)
        solved = solve_yield(b, res.clean_price, val, calendar=cal)

        settle = res.settlement_date
        ql_settle = ql.Date(settle.day, settle.month, settle.year)
        ql.Settings.instance().evaluationDate = ql_settle
        ql_dc = ql_dc_map[dc]
        ql_bdc = ql_bdc_map[bdc]

        if is_zero:
            ql_bond = ql.ZeroCouponBond(
                0,
                ql_cal,
                100.0,
                ql.Date(mat.day, mat.month, mat.year),
                ql_bdc,
                100.0,
                ql.Date(issue.day, issue.month, issue.year),
            )
        else:
            ql_gen = (
                ql.DateGeneration.Forward
                if stub_mode == StubConvention.SHORT_BACK
                else ql.DateGeneration.Backward
            )
            ql_sched = ql.Schedule(
                ql.Date(issue.day, issue.month, issue.year),
                ql.Date(mat.day, mat.month, mat.year),
                ql.Period(ql_freq_map[freq]),
                ql_cal,
                ql.Unadjusted,
                ql.Unadjusted,
                ql_gen,
                True,
            )
            ql_bond = ql.FixedRateBond(0, 100.0, ql_sched, [cpn], ql_dc, ql_bdc)

        ql_dirty = ql_bond.dirtyPrice(yld, ql_dc, ql.Compounded, ql_freq_map[freq], ql_settle)
        ql_clean = ql_bond.cleanPrice(yld, ql_dc, ql.Compounded, ql_freq_map[freq], ql_settle)
        ql_accrued = ql_bond.accruedAmount(ql_settle)
        ql_ytm = ql_bond.bondYield(
            ql.BondPrice(ql_clean, ql.BondPrice.Clean),
            ql_dc,
            ql.Compounded,
            ql_freq_map[freq],
            ql_settle,
        )

        solved_from_ql_price = solve_yield(b, ql_clean, val, calendar=cal)

        desc = (
            f"{b.id} ({dc.value}, {bdc.value}, f={freq}, stub={stub_mode.value}, "
            f"zero={is_zero}, issue={issue}, mat={mat}, settle={settle}, yld={yld})"
        )
        clean_diff = abs(float(res.clean_price) - ql_clean)
        dirty_diff = abs(float(res.dirty_price) - ql_dirty)
        accrued_diff = abs(float(res.accrued_interest) - ql_accrued)
        ytm_rt_diff = abs(float(solved.ytm) - ql_ytm)
        ytm_sp_diff = abs(float(solved_from_ql_price.ytm) - ql_ytm)

        if clean_diff > max_clean[0]:
            max_clean = (clean_diff, desc)
        if dirty_diff > max_dirty[0]:
            max_dirty = (dirty_diff, desc)
        if accrued_diff > max_accrued[0]:
            max_accrued = (accrued_diff, desc)
        if ytm_rt_diff > max_ytm_roundtrip[0]:
            max_ytm_roundtrip = (ytm_rt_diff, desc)
        if ytm_sp_diff > max_ytm_same_price[0]:
            max_ytm_same_price = (ytm_sp_diff, desc)
        if dc != DayCountConvention.ACT_360:
            if clean_diff > max_non_act360_clean[0]:
                max_non_act360_clean = (clean_diff, desc)
            if ytm_sp_diff > max_non_act360_ytm[0]:
                max_non_act360_ytm = (ytm_sp_diff, desc)

    assert odd_front_count > 0 and odd_back_count > 0
    print(
        f"\n[QuantLib 200-bond cross-check] odd_front={odd_front_count}, odd_back={odd_back_count}\n"
        f"  max_accrued_diff      = {max_accrued[0]:.3e} | {max_accrued[1]}\n"
        f"  max_clean_diff        = {max_clean[0]:.3e} | {max_clean[1]}\n"
        f"  max_dirty_diff        = {max_dirty[0]:.3e} | {max_dirty[1]}\n"
        f"  max_ytm_same_price    = {max_ytm_same_price[0]:.3e} | {max_ytm_same_price[1]}\n"
        f"  max_ytm_roundtrip     = {max_ytm_roundtrip[0]:.3e} | {max_ytm_roundtrip[1]}\n"
        f"  excl_ACT360_clean     = {max_non_act360_clean[0]:.3e} | {max_non_act360_clean[1]}\n"
        f"  excl_ACT360_ytm       = {max_non_act360_ytm[0]:.3e} | {max_non_act360_ytm[1]}"
    )
    assert max_accrued[0] < 1e-10
    assert max_non_act360_clean[0] < 0.25
    assert max_non_act360_ytm[0] < 1e-3
    assert max_clean[0] < 2.0
    assert max_dirty[0] < 2.0
    assert max_ytm_roundtrip[0] < 1e-10
    assert max_ytm_same_price[0] < 3e-3
