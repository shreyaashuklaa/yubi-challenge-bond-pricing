"""Bundled 30-bond sample loader, pricing runner, and summary report formatter."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from bondengine.invariants import run_invariants
from bondengine.models import BondTermSheet, RateCurve
from bondengine.pricing import price_bond

DEFAULT_SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"


def load_sample_bonds(
    samples_dir: Path | None = None,
) -> tuple[list[BondTermSheet], date, RateCurve, dict[str, float]]:
    """Load and validate the 30 sample bond term sheets and market inputs."""
    base = samples_dir if samples_dir is not None else DEFAULT_SAMPLES_DIR
    market = json.loads((base / "market_inputs.json").read_text(encoding="utf-8"))
    default_val_date = date.fromisoformat(market["valuation_date"])
    rate_curve = RateCurve.model_validate(market["rate_curve"])
    yields_map: dict[str, float] = {k: float(v) for k, v in market["yields"].items()}

    bonds: list[BondTermSheet] = []
    for path in sorted(base.glob("*.json")):
        if path.name == "market_inputs.json":
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        bonds.append(BondTermSheet.model_validate(payload))

    return bonds, default_val_date, rate_curve, yields_map


def price_sample_bonds(
    valuation_date: date | None = None,
    samples_dir: Path | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Price all bundled samples and run invariant checks for CLI / API reporting."""
    bonds, default_val_date, rate_curve, yields_map = load_sample_bonds(samples_dir)
    val_date = valuation_date if valuation_date is not None else default_val_date

    priced_rows: list[dict[str, Any]] = []
    for bond in bonds:
        ytm = yields_map.get(bond.id, 0.05)
        res = price_bond(bond, ytm, val_date, rate_curve=rate_curve)
        priced_rows.append(
            {
                "id": bond.id,
                "issuer": bond.issuer,
                "currency": bond.currency,
                "coupon_type": bond.coupon_type.value,
                "day_count": bond.day_count.value,
                "maturity_date": bond.maturity_date.isoformat(),
                "settlement_date": res.settlement_date.isoformat(),
                "input_ytm": ytm,
                "clean_price": float(res.clean_price),
                "dirty_price": float(res.dirty_price),
                "accrued_interest": float(res.accrued_interest),
                "macaulay_duration": float(res.macaulay_duration),
                "modified_duration": float(res.modified_duration),
                "convexity": float(res.convexity),
                "dv01": float(res.dv01),
                "workout_date": res.workout_date.isoformat(),
                "is_called": res.is_called,
            }
        )

    inv_raw = run_invariants(seed=seed, valuation_date=val_date)
    invariants = [
        {"name": name, "passed": passed, "detail": detail}
        for name, passed, detail in inv_raw
    ]
    return {
        "valuation_date": val_date.isoformat(),
        "sample_count": len(priced_rows),
        "samples": priced_rows,
        "invariants_passed": all(item["passed"] for item in invariants),
        "invariants": invariants,
    }


def format_samples_report(report: dict[str, Any]) -> str:
    """Format a compact ASCII summary table for stdout."""
    lines = [
        f"Bond Pricing Engine - Sample Run (valuation_date={report['valuation_date']}, "
        f"count={report['sample_count']})",
        "-" * 102,
        f"{'ID':<20} {'CCY':<4} {'TYPE':<11} {'YTM':>8} {'CLEAN':>10} {'DIRTY':>10} {'ACCR':>8} {'MODDUR':>8} {'DV01':>8}",
        "-" * 102,
    ]
    for row in report["samples"]:
        lines.append(
            f"{row['id']:<20} {row['currency']:<4} {row['coupon_type']:<11} "
            f"{row['input_ytm']*100:>7.3f}% {row['clean_price']:>10.4f} "
            f"{row['dirty_price']:>10.4f} {row['accrued_interest']:>8.4f} "
            f"{row['modified_duration']:>8.4f} {row['dv01']:>8.4f}"
        )
    lines.append("-" * 102)
    lines.append("Invariant Checks:")
    for inv in report["invariants"]:
        status = "PASS" if inv["passed"] else "FAIL"
        lines.append(f"  [{status}] {inv['name']}: {inv['detail']}")
    return "\n".join(lines)
