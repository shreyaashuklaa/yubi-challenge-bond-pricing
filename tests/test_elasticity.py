"""Tests for Phase 6 demand elasticity modeling and issuer trade-off analysis."""

from datetime import date
import math
import numpy as np
import pytest

from bondengine.calendar import BusinessDayConvention
from bondengine.daycount import DayCountConvention
from bondengine.elasticity import (
    arc_elasticity,
    fit_constant_elasticity,
    fit_demand_model,
    fit_linear_demand,
    issuer_tradeoff_curve,
    optimal_proceeds_price,
    point_elasticity,
    t_critical_95,
)
from bondengine.models import BondTermSheet, CouponType
from bondengine.pricing import price_bond


def _sample_bond() -> BondTermSheet:
    return BondTermSheet(
        id="ELAST-BOND",
        issuer="Issuer Co",
        currency="USD",
        face_value=1000.0,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2031, 1, 15),
        coupon_type=CouponType.FIXED,
        coupon_rate=0.05,
        frequency=2,
        day_count=DayCountConvention.US_30_360,
        business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
        calendar="US",
        settlement_days=1,
    )


def test_t_critical_values():
    assert t_critical_95(1) == pytest.approx(12.706204736432095, abs=1e-9)
    assert t_critical_95(2) == pytest.approx(4.302652729696142, abs=1e-9)
    assert t_critical_95(10) == pytest.approx(2.2281388519649385, abs=1e-9)
    assert t_critical_95(1000) == pytest.approx(1.9623390808264074, abs=1e-9)


def test_exact_noiseless_recovery():
    prices = [95.0, 98.0, 100.0, 102.0, 105.0, 108.0]
    true_e = 2.35
    q0 = 500.0
    p0 = 100.0
    vols_ce = [q0 * ((p / p0) ** (-true_e)) for p in prices]

    ce = fit_constant_elasticity(prices, vols_ce, p0=p0)
    assert ce.elasticity == pytest.approx(true_e, abs=1e-9)
    assert ce.q0 == pytest.approx(q0, abs=1e-9)
    assert ce.r_squared == pytest.approx(1.0, abs=1e-12)
    assert ce.std_error < 1e-12

    true_a = 1200.0
    true_b = 8.5
    vols_lin = [true_a - true_b * p for p in prices]
    lin = fit_linear_demand(prices, vols_lin)
    assert lin.a == pytest.approx(true_a, abs=1e-9)
    assert lin.b == pytest.approx(true_b, abs=1e-9)
    assert lin.r_squared == pytest.approx(1.0, abs=1e-12)

    # Selectable by name
    ce2 = fit_demand_model(prices, vols_ce, model="constant_elasticity", p0=p0)
    lin2 = fit_demand_model(prices, vols_lin, model="linear")
    assert ce2 == ce
    assert lin2 == lin


def test_synthetic_noisy_fit_and_500_dataset_ci_coverage():
    rng = np.random.default_rng(42)
    true_e = 1.85
    p0 = 100.0
    q0 = 250.0
    prices = np.linspace(92.0, 108.0, 18)

    # Single seeded dataset check
    log_q = np.log(q0) - true_e * np.log(prices / p0) + rng.normal(0.0, 0.04, size=len(prices))
    fit = fit_constant_elasticity(prices.tolist(), np.exp(log_q).tolist(), p0=p0)
    assert fit.ci_lower <= true_e <= fit.ci_upper

    # 500 seeded synthetic datasets coverage test (must fall in 92%-98%)
    covered = 0
    trials = 500
    for seed in range(trials):
        trial_rng = np.random.default_rng(1000 + seed)
        lq = np.log(q0) - true_e * np.log(prices / p0) + trial_rng.normal(0.0, 0.05, size=len(prices))
        m = fit_constant_elasticity(prices.tolist(), np.exp(lq).tolist(), p0=p0)
        if m.ci_lower <= true_e <= m.ci_upper:
            covered += 1

    coverage = covered / trials
    print(f"\n[Elasticity 95% CI coverage over {trials} datasets]: {coverage*100:.2f}% ({covered}/{trials})")
    assert 0.92 <= coverage <= 0.98


def test_optimal_proceeds_linear_and_constant_elasticity():
    # Linear model: a = 1500, b = 7.5 -> P* = 1500 / (2 * 7.5) = 100.0
    prices = [90.0, 95.0, 100.0, 105.0, 110.0]
    vols = [1500.0 - 7.5 * p for p in prices]
    lin = fit_linear_demand(prices, vols)
    opt_lin = optimal_proceeds_price(lin, price_range=(80.0, 120.0))
    assert opt_lin.is_interior is True
    assert opt_lin.optimal_price == pytest.approx(100.0, abs=1e-9)
    for delta in (-2.0, -0.5, 0.5, 2.0):
        nearby = opt_lin.optimal_price + delta
        assert lin.predict(nearby) * nearby / 100.0 < opt_lin.max_proceeds_per_100

    # Constant elasticity e < 1 -> upper boundary p_max
    vols_inelastic = [500.0 * ((p / 100.0) ** (-0.6)) for p in prices]
    ce_inel = fit_constant_elasticity(prices, vols_inelastic, p0=100.0)
    opt_inel = optimal_proceeds_price(ce_inel, price_range=(90.0, 110.0))
    assert opt_inel.is_interior is False
    assert opt_inel.optimal_price == pytest.approx(110.0, abs=1e-9)

    # Constant elasticity e > 1 -> lower boundary p_min
    vols_elastic = [500.0 * ((p / 100.0) ** (-2.2)) for p in prices]
    ce_el = fit_constant_elasticity(prices, vols_elastic, p0=100.0)
    opt_el = optimal_proceeds_price(ce_el, price_range=(90.0, 110.0))
    assert opt_el.is_interior is False
    assert opt_el.optimal_price == pytest.approx(90.0, abs=1e-9)

    # Constant elasticity e == 1 -> flat proceeds case
    vols_unit = [500.0 * ((p / 100.0) ** (-1.0)) for p in prices]
    ce_unit = fit_constant_elasticity(prices, vols_unit, p0=100.0)
    opt_unit = optimal_proceeds_price(ce_unit, price_range=(90.0, 110.0))
    assert opt_unit.is_flat is True


def test_arc_elasticity_approaches_point_elasticity():
    prices = [90.0, 95.0, 100.0, 105.0, 110.0]
    lin = fit_linear_demand(prices, [1500.0 - 7.5 * p for p in prices])
    pt = point_elasticity(lin, 100.0)
    assert pt == pytest.approx(1.0, abs=1e-9)
    arc = arc_elasticity(lin, 100.0, 100.0001)
    assert arc == pytest.approx(pt, abs=1e-5)

    ce = fit_constant_elasticity(prices, [500.0 * ((p / 100.0) ** (-1.75)) for p in prices])
    assert point_elasticity(ce, 95.0) == pytest.approx(1.75, abs=1e-9)
    assert arc_elasticity(ce, 99.999, 100.001) == pytest.approx(1.75, abs=1e-6)


def test_degenerate_inputs_rejected_with_specific_messages():
    with pytest.raises(ValueError, match="Mismatched"):
        fit_constant_elasticity([98.0, 100.0, 102.0], [100.0, 90.0])

    with pytest.raises(ValueError, match="At least 3"):
        fit_constant_elasticity([98.0, 100.0], [100.0, 90.0])

    with pytest.raises(ValueError, match="identical"):
        fit_constant_elasticity([100.0, 100.0, 100.0], [100.0, 95.0, 90.0])

    with pytest.raises(ValueError, match="strictly positive"):
        fit_constant_elasticity([0.0, 100.0, 102.0], [100.0, 90.0, 80.0])

    with pytest.raises(ValueError, match="strictly positive"):
        fit_linear_demand([98.0, 100.0, 102.0], [100.0, 0.0, 80.0])

    with pytest.raises(ValueError, match="finite"):
        fit_constant_elasticity([98.0, float("nan"), 102.0], [100.0, 90.0, 80.0])

    with pytest.raises(ValueError, match="finite"):
        fit_linear_demand([98.0, 100.0, 102.0], [100.0, float("inf"), 80.0])


def test_issuer_tradeoff_curve_monotonic_roundtrips_and_unreachable_safe():
    bond = _sample_bond()
    val_date = date(2026, 12, 5)
    prices = [92.0, 96.0, 100.0, 104.0, 108.0]
    # e = 2.0 > 1 -> proceeds(P) = Q0 * (P/100)^(-2) * P/100 * 1000 = Q0 * 1000 * 100 * P^(-1)
    vols = [200.0 * ((p / 100.0) ** (-2.0)) for p in prices]
    ce = fit_constant_elasticity(prices, vols, p0=100.0)

    # Achievable range on [80, 120] is [166,666.67, 250,000.00]; include unreachable 400,000
    targets = [180_000.0, 200_000.0, 220_000.0, 400_000.0]
    curve = issuer_tradeoff_curve(ce, bond, val_date, targets, price_range=(80.0, 120.0))

    assert len(curve) == 4
    reachable = curve[:3]
    assert all(pt.reachable for pt in reachable)
    assert curve[3].reachable is False
    assert "unreachable" in curve[3].message.lower()

    # Monotonic: higher target raise -> lower price -> higher yield (since e > 1)
    assert reachable[0].price > reachable[1].price > reachable[2].price  # type: ignore[operator]
    assert reachable[0].ytm < reachable[1].ytm < reachable[2].ytm  # type: ignore[operator]

    # Yield round-trips through scalar pricer
    for pt in reachable:
        assert pt.price is not None and pt.ytm is not None
        repriced = price_bond(bond, pt.ytm, val_date)
        assert abs(float(repriced.clean_price) - pt.price) < 1e-8

    # Determinism
    curve2 = issuer_tradeoff_curve(ce, bond, val_date, targets, price_range=(80.0, 120.0))
    assert curve == curve2
