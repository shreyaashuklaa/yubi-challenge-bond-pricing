"""CLI entry point for `python -m bondengine`."""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from bondengine.batch import price_batch, solve_yield_batch
from bondengine.calendar import BusinessDayConvention, load_calendar
from bondengine.daycount import DayCountConvention
from bondengine.models import BondTermSheet, CouponType
from bondengine.pricing import price_bond, solve_yield
from bondengine.samples import format_samples_report, price_sample_bonds


def _make_benchmark_bonds(
    seed: int, count: int, valuation_date: date
) -> tuple[list[BondTermSheet], list[float]]:
    rng = random.Random(seed)
    dcs = list(DayCountConvention)
    bdcs = [
        BusinessDayConvention.MODIFIED_FOLLOWING,
        BusinessDayConvention.FOLLOWING,
        BusinessDayConvention.PRECEDING,
    ]
    bonds: list[BondTermSheet] = []
    yields: list[float] = []
    for idx in range(count):
        is_zero = idx % 10 == 0
        issue = date(2022, 1, 15) + timedelta(days=rng.randint(0, 360))
        mat = date(valuation_date.year + rng.randint(2, 20), issue.month, min(issue.day, 28))
        bonds.append(
            BondTermSheet(
                id=f"BENCH-{idx}",
                issuer="Benchmark Issuer",
                currency="USD",
                face_value=1000.0,
                issue_date=issue,
                maturity_date=mat,
                coupon_type=CouponType.ZERO if is_zero else CouponType.FIXED,
                coupon_rate=0.0 if is_zero else round(rng.uniform(0.01, 0.08), 4),
                frequency=rng.choice([1, 2, 4]),
                day_count=dcs[idx % len(dcs)],
                business_day_convention=bdcs[idx % len(bdcs)],
                calendar="US",
                settlement_days=1,
            )
        )
        yields.append(round(rng.uniform(-0.02, 0.12), 5))
    return bonds, yields


def run_benchmark(
    seed: int = 42,
    valuation_date: date = date(2026, 12, 5),
    output_path: Path = Path("benchmarks/results.json"),
) -> dict:
    """Run deterministic latency, 1k/10k/100k throughput, and speedup benchmarks."""
    t_total_start = time.perf_counter()
    us_cal = load_calendar("US")

    # 1. Single-bond scalar Decimal latency (500 bonds, also used for scalar vs vectorized)
    single_bonds, single_yields = _make_benchmark_bonds(seed, 500, valuation_date)
    price_lat_ms: list[float] = []
    solve_lat_ms: list[float] = []
    scalar_price_sec = 0.0
    scalar_yield_sec = 0.0
    for b, y in zip(single_bonds, single_yields):
        t0 = time.perf_counter()
        p_res = price_bond(b, y, valuation_date, calendar=us_cal)
        t1 = time.perf_counter()
        solve_yield(b, p_res.clean_price, valuation_date, calendar=us_cal)
        t2 = time.perf_counter()
        dp = t1 - t0
        dy = t2 - t1
        scalar_price_sec += dp
        scalar_yield_sec += dy
        price_lat_ms.append(dp * 1000.0)
        solve_lat_ms.append(dy * 1000.0)

    def _pcts(vals: list[float]) -> dict[str, float]:
        arr = np.array(vals, dtype=np.float64)
        return {
            "p50_ms": round(float(np.percentile(arr, 50)), 4),
            "p95_ms": round(float(np.percentile(arr, 95)), 4),
            "p99_ms": round(float(np.percentile(arr, 99)), 4),
        }

    # 2. Generate 100k pool once and benchmark 1k / 10k / 100k vectorized throughput
    bonds_100k, yields_100k = _make_benchmark_bonds(seed, 100_000, valuation_date)
    cal_map = {"US": us_cal}

    # Vectorized timing on the exact same 500 bonds for apples-to-apples scalar speedup
    tv0 = time.perf_counter()
    vec500_p = price_batch(single_bonds, single_yields, valuation_date, chunk_size=10_000, calendars=cal_map)
    tv1 = time.perf_counter()
    vec500_targets = [r.clean_price for r in vec500_p if r.clean_price is not None]
    tv2 = time.perf_counter()
    solve_yield_batch(single_bonds, vec500_targets, valuation_date, chunk_size=10_000, calendars=cal_map)
    tv3 = time.perf_counter()
    vec_price_500_sec = tv1 - tv0
    vec_yield_500_sec = tv3 - tv2

    throughput: dict[str, dict[str, float]] = {}
    iter_counts: list[int] = []
    converged_count = 0

    for size in (1_000, 10_000, 100_000):
        sub_b = bonds_100k[:size]
        sub_y = yields_100k[:size]

        t0 = time.perf_counter()
        p_out = price_batch(sub_b, sub_y, valuation_date, chunk_size=10_000, calendars=cal_map)
        t1 = time.perf_counter()

        clean_targets = [r.clean_price for r in p_out if r.clean_price is not None]
        t2 = time.perf_counter()
        y_out = solve_yield_batch(
            sub_b, clean_targets, valuation_date, chunk_size=10_000, calendars=cal_map
        )
        t3 = time.perf_counter()

        p_sec = t1 - t0
        y_sec = t3 - t2
        throughput[str(size)] = {
            "price_elapsed_sec": round(p_sec, 4),
            "price_bonds_per_sec": round(size / p_sec, 1),
            "yield_elapsed_sec": round(y_sec, 4),
            "yield_bonds_per_sec": round(size / y_sec, 1),
        }
        if size == 100_000:
            iter_counts = [r.iterations for r in y_out if r.iterations is not None]
            converged_count = sum(1 for r in y_out if r.converged)

    iter_arr = np.array(iter_counts, dtype=np.int64)
    total_elapsed = time.perf_counter() - t_total_start

    payload = {
        "seed": seed,
        "valuation_date": valuation_date.isoformat(),
        "total_benchmark_sec": round(total_elapsed, 3),
        "machine_info": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "python_version": sys.version.split()[0],
            "numpy_version": np.__version__,
        },
        "single_bond_latency": {
            "sample_size": len(single_bonds),
            "price_decimal": _pcts(price_lat_ms),
            "yield_decimal": _pcts(solve_lat_ms),
        },
        "throughput": throughput,
        "scalar_vs_vectorized_500": {
            "sample_size": len(single_bonds),
            "scalar_price_sec": round(scalar_price_sec, 4),
            "vectorized_price_sec": round(vec_price_500_sec, 4),
            "price_speedup_x": round(scalar_price_sec / vec_price_500_sec, 2),
            "scalar_yield_sec": round(scalar_yield_sec, 4),
            "vectorized_yield_sec": round(vec_yield_500_sec, 4),
            "yield_speedup_x": round(scalar_yield_sec / vec_yield_500_sec, 2),
        },
        "solver_iterations_100k": {
            "converged": converged_count,
            "total": len(iter_counts),
            "min": int(iter_arr.min()),
            "p50": float(np.percentile(iter_arr, 50)),
            "p95": float(np.percentile(iter_arr, 95)),
            "max": int(iter_arr.max()),
            "mean": round(float(iter_arr.mean()), 3),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bondengine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_samples = sub.add_parser("run-samples", help="Price bundled 30 sample bonds and run invariants.")
    p_samples.add_argument(
        "--valuation-date",
        required=True,
        help="Valuation date in YYYY-MM-DD format.",
    )
    p_samples.add_argument(
        "--output",
        default="results.json",
        help="Output JSON file path (default: results.json).",
    )
    p_samples.add_argument("--seed", type=int, default=42)

    p_bench = sub.add_parser("bench", help="Run latency and 1k/10k/100k throughput benchmarks.")
    p_bench.add_argument("--valuation-date", default="2026-12-05")
    p_bench.add_argument("--output", default="benchmarks/results.json")
    p_bench.add_argument("--seed", type=int, default=42)

    args = parser.parse_args(argv)
    if args.command == "run-samples":
        val_date = date.fromisoformat(args.valuation_date)
        report = price_sample_bonds(valuation_date=val_date, seed=args.seed)
        print(format_samples_report(report))
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if not report["invariants_passed"]:
            return 1
        return 0

    if args.command == "bench":
        val_date = date.fromisoformat(args.valuation_date)
        res = run_benchmark(
            seed=args.seed,
            valuation_date=val_date,
            output_path=Path(args.output),
        )
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
