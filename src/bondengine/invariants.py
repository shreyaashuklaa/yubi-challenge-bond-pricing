"""Core mathematical and determinism invariant suite fed into CLI and GET /invariants."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from bondengine.batch import price_batch, solve_yield_batch
from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention
from bondengine.models import BondTermSheet, CouponType
from bondengine.pricing import price_bond, solve_yield


def _generate_random_bonds(
    seed: int,
    count: int,
    valuation_date: date,
) -> tuple[list[BondTermSheet], list[float]]:
    rng = random.Random(seed)
    dcs = list(DayCountConvention)
    bdcs = [
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.FOLLOWING,
        BusinessDayConvention.PRECEDING,
        BusinessDayConvention.UNADJUSTED,
    ]
    bonds: list[BondTermSheet] = []
    yields: list[float] = []
    for idx in range(count):
        is_zero = idx % 8 == 0
        issue = valuation_date - timedelta(days=rng.randint(30, 720))
        years = rng.randint(2, 20)
        mat = date(valuation_date.year + years, issue.month, min(issue.day, 28))
        freq = rng.choice([1, 2, 4])
        cpn = 0.0 if is_zero else round(rng.uniform(0.01, 0.09), 4)
        yld = round(rng.uniform(-0.025, 0.14), 5)
        bonds.append(
            BondTermSheet(
                id=f"INV-{seed}-{idx}",
                issuer="Invariant Synthetic",
                currency="USD",
                face_value=1000.0,
                issue_date=issue,
                maturity_date=mat,
                coupon_type=CouponType.ZERO if is_zero else CouponType.FIXED,
                coupon_rate=cpn,
                frequency=freq,
                day_count=dcs[idx % len(dcs)],
                business_day_convention=bdcs[idx % len(bdcs)],
                calendar="US",
                settlement_days=1,
            )
        )
        yields.append(yld)
    return bonds, yields


def run_invariants(
    seed: int = 42,
    valuation_date: date = date(2026, 12, 5),
) -> list[tuple[str, bool, str]]:
    """Run core pricing invariants on seeded synthetic bonds and return (name, passed, detail)."""
    results: list[tuple[str, bool, str]] = []
    bonds, yields = _generate_random_bonds(seed, 100, valuation_date)
    us_cal = load_calendar("US")

    # 1. Price -> Yield -> Price round trip within 1e-10
    max_rt_err = Decimal("0")
    for bond, yld in zip(bonds[:50], yields[:50]):
        p1 = price_bond(bond, yld, valuation_date, calendar=us_cal)
        s = solve_yield(bond, p1.clean_price, valuation_date, calendar=us_cal)
        p2 = price_bond(bond, s.ytm, valuation_date, calendar=us_cal)
        err = abs(p2.clean_price - p1.clean_price)
        if err > max_rt_err:
            max_rt_err = err
    results.append(
        (
            "price_yield_round_trip",
            max_rt_err < Decimal("1e-10"),
            f"max_clean_diff={max_rt_err:.3e} across 50 seeded bonds (limit 1e-10)",
        )
    )

    # 2. Yield equal to coupon rate on coupon date gives par = 100
    max_par_err = Decimal("0")
    for dc in (DayCountConvention.US_30_360, DayCountConvention.E_30_360, DayCountConvention.ACT_ACT_ICMA):
        for freq in (1, 2, 4):
            b_par = BondTermSheet(
                id=f"PAR-{dc.value}-{freq}",
                issuer="Par Check",
                currency="USD",
                face_value=1000.0,
                issue_date=date(valuation_date.year - 1, 1, 15),
                maturity_date=date(valuation_date.year + 5, 1, 15),
                coupon_type=CouponType.FIXED,
                coupon_rate=0.055,
                frequency=freq,
                day_count=dc,
                business_day_convention=BusinessDayConvention.UNADJUSTED,
                calendar="weekend_only",
                settlement_days=0,
            )
            res_par = price_bond(b_par, 0.055, date(valuation_date.year, 1, 15))
            err = abs(res_par.clean_price - Decimal("100"))
            if err > max_par_err:
                max_par_err = err
    results.append(
        (
            "par_at_coupon_rate",
            max_par_err < Decimal("1e-11"),
            f"max_par_error={max_par_err:.3e} across 9 daycount/freq combinations",
        )
    )

    # 3. Price strictly decreases as yield rises
    mono_ok = True
    grid = [-0.03, -0.005, 0.0, 0.02, 0.06, 0.12, 0.25]
    for bond in bonds[:20]:
        prices = [price_bond(bond, y, valuation_date, calendar=us_cal).dirty_price for y in grid]
        if not all(a > b for a, b in zip(prices, prices[1:])):
            mono_ok = False
            break
    results.append(
        (
            "monotonic_price_in_yield",
            mono_ok,
            f"strictly decreasing across {len(grid)} yields [-3%, +25%] on 20 bonds",
        )
    )

    # 4. Dirty = Clean + Accrued and 0 <= Accrued <= one coupon
    accrued_ok = True
    for bond, yld in zip(bonds[:50], yields[:50]):
        res = price_bond(bond, yld, valuation_date, calendar=us_cal)
        if res.dirty_price != res.clean_price + res.accrued_interest:
            accrued_ok = False
            break
        one_cpn = (
            Decimal("0")
            if bond.coupon_type == CouponType.ZERO
            else Decimal("100") * Decimal(str(bond.coupon_rate)) / Decimal(bond.frequency)
        )
        if not (Decimal("0") <= res.accrued_interest <= one_cpn + Decimal("0.5")):
            accrued_ok = False
            break
    results.append(
        (
            "dirty_equals_clean_plus_accrued",
            accrued_ok,
            "exact dirty == clean + accrued and bounded accrued on 50 bonds",
        )
    )

    # 5. Determinism & shuffle invariance
    b_run1 = price_batch(bonds, yields, valuation_date, chunk_size=32)
    b_run2 = price_batch(bonds, yields, valuation_date, chunk_size=32)
    shuf_rng = random.Random(seed + 1)
    perm = list(range(len(bonds)))
    shuf_rng.shuffle(perm)
    b_shuf = price_batch([bonds[i] for i in perm], [yields[i] for i in perm], valuation_date, chunk_size=32)
    det_ok = all(
        r1.clean_price == r2.clean_price and r1.dirty_price == r2.dirty_price and r1.dv01 == r2.dv01
        for r1, r2 in zip(b_run1, b_run2)
    ) and all(
        b_shuf[pos].clean_price == b_run1[orig].clean_price
        and b_shuf[pos].dirty_price == b_run1[orig].dirty_price
        for pos, orig in enumerate(perm)
    )
    results.append(
        (
            "determinism_and_shuffle_invariance",
            det_ok,
            "identical output across repeat run and random permutation of 100 bonds",
        )
    )

    # 6. Vectorized NumPy equals Decimal scalar reference
    max_vec_price_diff = 0.0
    max_vec_ytm_diff = 0.0
    vec_prices = price_batch(bonds, yields, valuation_date, chunk_size=32)
    vec_yields = solve_yield_batch(
        bonds, [r.clean_price for r in vec_prices if r.clean_price is not None], valuation_date, chunk_size=32
    )
    for bond, yld, vp, vy in zip(bonds, yields, vec_prices, vec_yields):
        sp = price_bond(bond, yld, valuation_date, calendar=us_cal)
        sy = solve_yield(bond, sp.clean_price, valuation_date, calendar=us_cal)
        assert vp.clean_price is not None and vy.ytm is not None
        max_vec_price_diff = max(max_vec_price_diff, abs(vp.clean_price - float(sp.clean_price)))
        max_vec_ytm_diff = max(max_vec_ytm_diff, abs(vy.ytm - float(sy.ytm)))

    vec_ok = max_vec_price_diff < 1e-10 and max_vec_ytm_diff < 1e-10
    results.append(
        (
            "vectorized_equals_scalar",
            vec_ok,
            f"max_clean_diff={max_vec_price_diff:.3e}, max_ytm_diff={max_vec_ytm_diff:.3e} on 100 bonds",
        )
    )

    return results
