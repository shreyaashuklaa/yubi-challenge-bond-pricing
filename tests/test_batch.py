"""Tests for Phase 5 vectorized batch engine, 30 samples, invariants, and CLI."""

import json
import random
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from bondengine.batch import price_batch, solve_yield_batch
from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention
from bondengine.invariants import run_invariants
from bondengine.models import BondTermSheet, CallScheduleEntry, CouponType, RateCurve, RateCurvePoint
from bondengine.pricing import price_bond, solve_yield
from bondengine.samples import load_sample_bonds, price_sample_bonds


def _generate_mixed_bonds(seed: int, count: int, val_date: date) -> tuple[list[BondTermSheet], list[float]]:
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
        is_zero = idx % 10 == 0
        is_callable = (not is_zero) and (idx % 25 == 0)
        issue = date(2022, 1, 1) + timedelta(days=rng.randint(0, 500))
        years = rng.randint(2, 15)
        mat = date(val_date.year + years, issue.month, min(issue.day, 28))
        freq = rng.choice([1, 2, 4, 12]) if not is_zero else rng.choice([1, 2])
        cpn = 0.0 if is_zero else round(rng.uniform(0.01, 0.09), 4)
        yld = round(rng.uniform(-0.03, 0.14), 5)
        calls = (
            [CallScheduleEntry(call_date=date(val_date.year + 1, issue.month, min(issue.day, 28)), call_price=101.0)]
            if is_callable
            else None
        )
        bonds.append(
            BondTermSheet(
                id=f"VEC-{idx}",
                issuer="Batch Test",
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
                call_schedule=calls,
            )
        )
        yields.append(yld)
    return bonds, yields


def test_vectorized_equals_decimal_scalar_10000_bonds():
    val_date = date(2026, 12, 5)
    bonds, yields = _generate_mixed_bonds(seed=123, count=10_000, val_date=val_date)
    us_cal = load_calendar("US")

    vec_p = price_batch(bonds, yields, val_date, chunk_size=2_500, calendars={"US": us_cal})
    clean_targets = [r.clean_price for r in vec_p if r.clean_price is not None]
    vec_y = solve_yield_batch(bonds, clean_targets, val_date, chunk_size=2_500, calendars={"US": us_cal})

    max_clean_diff = 0.0
    max_dirty_diff = 0.0
    max_accrued_diff = 0.0
    max_ytm_diff = 0.0
    max_dur_diff = 0.0
    max_conv_diff = 0.0
    max_dv01_diff = 0.0

    for b, y, vp, vy in zip(bonds, yields, vec_p, vec_y):
        assert vp.ok and vy.ok
        sp = price_bond(b, y, val_date, calendar=us_cal)
        sy = solve_yield(b, sp.clean_price, val_date, calendar=us_cal)

        max_clean_diff = max(max_clean_diff, abs(vp.clean_price - float(sp.clean_price)))  # type: ignore[operator]
        max_dirty_diff = max(max_dirty_diff, abs(vp.dirty_price - float(sp.dirty_price)))  # type: ignore[operator]
        max_accrued_diff = max(max_accrued_diff, abs(vp.accrued_interest - float(sp.accrued_interest)))  # type: ignore[operator]
        max_ytm_diff = max(max_ytm_diff, abs(vy.ytm - float(sy.ytm)))  # type: ignore[operator]
        max_dur_diff = max(max_dur_diff, abs(vp.modified_duration - float(sp.modified_duration)))  # type: ignore[operator]
        max_conv_diff = max(max_conv_diff, abs(vp.convexity - float(sp.convexity)))  # type: ignore[operator]
        max_dv01_diff = max(max_dv01_diff, abs(vp.dv01 - float(sp.dv01)))  # type: ignore[operator]

    print(
        f"\n[Batch 10,000-bond scalar vs vectorized]\n"
        f"  max_clean_diff={max_clean_diff:.3e}, max_dirty_diff={max_dirty_diff:.3e}, "
        f"max_accrued_diff={max_accrued_diff:.3e}, max_ytm_diff={max_ytm_diff:.3e}, "
        f"max_mod_dur_diff={max_dur_diff:.3e}, max_conv_diff={max_conv_diff:.3e}, "
        f"max_dv01_diff={max_dv01_diff:.3e}"
    )
    tol = 1e-10
    assert max_clean_diff < tol
    assert max_dirty_diff < tol
    assert max_accrued_diff < tol
    assert max_ytm_diff < tol
    assert max_dur_diff < tol
    assert max_conv_diff < tol
    assert max_dv01_diff < 1e-11


def test_batch_determinism_and_shuffle_invariance():
    val_date = date(2026, 12, 5)
    bonds, yields = _generate_mixed_bonds(seed=7, count=200, val_date=val_date)

    run1 = price_batch(bonds, yields, val_date, chunk_size=37)
    run2 = price_batch(bonds, yields, val_date, chunk_size=37)
    for r1, r2 in zip(run1, run2):
        assert r1 == r2

    rng = random.Random(99)
    perm = list(range(len(bonds)))
    rng.shuffle(perm)
    shuf = price_batch([bonds[i] for i in perm], [yields[i] for i in perm], val_date, chunk_size=37)
    for pos, orig in enumerate(perm):
        assert shuf[pos].clean_price == run1[orig].clean_price
        assert shuf[pos].dirty_price == run1[orig].dirty_price
        assert shuf[pos].accrued_interest == run1[orig].accrued_interest
        assert shuf[pos].dv01 == run1[orig].dv01


def test_one_bad_bond_in_thousand_isolated():
    val_date = date(2026, 12, 5)
    bonds, yields = _generate_mixed_bonds(seed=11, count=999, val_date=val_date)
    raw_bonds: list[BondTermSheet | dict] = list(bonds)
    raw_yields = list(yields)

    # Insert 1 matured bond dict at position 400
    bad_dict = bonds[0].model_dump()
    bad_dict["id"] = "BAD-MATURED"
    bad_dict["issue_date"] = "2010-01-15"
    bad_dict["maturity_date"] = "2020-01-15"
    raw_bonds.insert(400, bad_dict)
    raw_yields.insert(400, 0.05)

    out = price_batch(raw_bonds, raw_yields, val_date, chunk_size=250)
    assert len(out) == 1000
    assert sum(1 for r in out if r.ok) == 999
    assert sum(1 for r in out if not r.ok) == 1
    assert out[400].index == 400
    assert out[400].bond_id == "BAD-MATURED"
    assert out[400].ok is False
    assert "matured" in (out[400].error or "").lower()


def test_empty_and_single_batch_edge_cases():
    val_date = date(2026, 12, 5)
    assert price_batch([], [], val_date) == []
    assert solve_yield_batch([], [], val_date) == []

    bonds, yields = _generate_mixed_bonds(seed=5, count=1, val_date=val_date)
    p_single = price_batch(bonds, yields, val_date)
    assert len(p_single) == 1 and p_single[0].ok
    y_single = solve_yield_batch(bonds, [p_single[0].clean_price], val_date)  # type: ignore[list-item]
    assert len(y_single) == 1 and y_single[0].ok
    assert abs((y_single[0].ytm or 0.0) - yields[0]) < 1e-10


def test_30_sample_bonds_load_and_price():
    bonds, default_val_date, rate_curve, yields_map = load_sample_bonds()
    assert len(bonds) == 30
    assert len({b.id for b in bonds}) == 30

    report = price_sample_bonds(valuation_date=default_val_date)
    assert report["sample_count"] == 30
    assert report["invariants_passed"] is True
    assert len(report["samples"]) == 30

    # Ensure zero expected prices are stored in data/samples/*.json
    samples_dir = Path(__file__).resolve().parents[1] / "data" / "samples"
    for p in samples_dir.glob("*.json"):
        raw = json.loads(p.read_text(encoding="utf-8"))
        assert "clean_price" not in raw and "dirty_price" not in raw and "expected" not in raw


def test_invariants_module():
    results = run_invariants(seed=42, valuation_date=date(2026, 12, 5))
    assert len(results) == 6
    for name, passed, detail in results:
        assert passed, f"Invariant {name} failed: {detail}"


def test_cli_run_samples(tmp_path: Path):
    out_file = tmp_path / "results.json"
    root = Path(__file__).resolve().parents[1]
    env = {"PYTHONPATH": str(root / "src")}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "bondengine",
            "run-samples",
            "--valuation-date",
            "2026-12-05",
            "--output",
            str(out_file),
        ],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Bond Pricing Engine" in proc.stdout
    assert "[PASS] vectorized_equals_scalar" in proc.stdout
    written = json.loads(out_file.read_text(encoding="utf-8"))
    assert written["sample_count"] == 30
    assert written["invariants_passed"] is True
