"""Tests for Phase 7 FastAPI service (TestClient, error handling, limits, static mount)."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bondengine.api import create_app
from bondengine.config import ENGINE_VERSION, Settings
from bondengine.elasticity import fit_constant_elasticity, issuer_tradeoff_curve
from bondengine.models import BondTermSheet
from bondengine.pricing import price_bond, solve_yield
from bondengine.risk import effective_risk, key_rate_durations
from bondengine.samples import DEFAULT_SAMPLES_DIR


def _sample_sheet() -> dict:
    return {
        "id": "API-UST-1",
        "issuer": "US Treasury",
        "currency": "USD",
        "face_value": 1000.0,
        "issue_date": "2024-01-15",
        "maturity_date": "2031-01-15",
        "coupon_type": "fixed",
        "coupon_rate": 0.05,
        "frequency": 2,
        "day_count": "ACT/ACT ICMA",
        "business_day_convention": "Modified Following",
        "calendar": "US",
        "settlement_days": 1,
    }


def _client(tmp_path: Path, **setting_overrides) -> TestClient:
    repo_root = Path(__file__).resolve().parents[1]
    defaults = {
        "version": ENGINE_VERSION,
        "samples_dir": DEFAULT_SAMPLES_DIR,
        "benchmark_path": repo_root / "benchmarks" / "results.json",
        "frontend_dist": tmp_path / "nonexistent_dist",
        "max_batch_size": 100_000,
        "max_elasticity_points": 10_000,
        "max_body_bytes": 50 * 1024 * 1024,
        "cors_origins": (),
        "invariant_seed": 42,
    }
    defaults.update(setting_overrides)
    app = create_app(Settings(**defaults))
    return TestClient(app)


def test_health_and_root_hint(tmp_path: Path):
    client = _client(tmp_path)
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "version": ENGINE_VERSION}

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "docs" in r_root.json()


def test_post_price_and_yield_match_engine_exactly(tmp_path: Path):
    client = _client(tmp_path)
    sheet = _sample_sheet()
    bond = BondTermSheet.model_validate(sheet)
    val_date = date(2026, 12, 5)

    t0 = time.perf_counter()
    r = client.post("/price", json={"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.0525})
    price_ms = (time.perf_counter() - t0) * 1000.0
    assert r.status_code == 200
    body = r.json()

    direct = price_bond(bond, 0.0525, val_date)
    assert body["clean_price"] == float(direct.clean_price)
    assert body["dirty_price"] == float(direct.dirty_price)
    assert body["accrued_interest"] == float(direct.accrued_interest)
    assert body["macaulay_duration"] == float(direct.macaulay_duration)
    assert body["modified_duration"] == float(direct.modified_duration)
    assert body["convexity"] == float(direct.convexity)
    assert body["dv01"] == float(direct.dv01)

    # Price via clean_price input
    r_from_p = client.post(
        "/price",
        json={"term_sheet": sheet, "valuation_date": "2026-12-05", "clean_price": body["clean_price"]},
    )
    assert r_from_p.status_code == 200
    assert abs(r_from_p.json()["ytm"] - 0.0525) < 1e-10

    # /yield endpoint matches solve_yield
    r_y = client.post(
        "/yield",
        json={"term_sheet": sheet, "valuation_date": "2026-12-05", "price": body["clean_price"]},
    )
    assert r_y.status_code == 200
    sy = solve_yield(bond, direct.clean_price, val_date)
    assert r_y.json()["ytm"] == float(sy.ytm)
    assert r_y.json()["iterations"] == sy.iterations
    assert r_y.json()["converged"] is True
    print(f"\n[API /price latency]: {price_ms:.2f} ms")


def test_post_schedule_risk_and_elasticity_match_engine(tmp_path: Path):
    client = _client(tmp_path)
    sheet = _sample_sheet()
    bond = BondTermSheet.model_validate(sheet)
    val_date = date(2026, 12, 5)

    # /schedule
    r_sched = client.post("/schedule", json={"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05})
    assert r_sched.status_code == 200
    s_body = r_sched.json()
    future_pvs = [row["pv"] for row in s_body["rows"] if row["is_future"]]
    assert sum(future_pvs) == pytest.approx(s_body["dirty_price"], abs=1e-9)

    # /risk
    r_risk = client.post(
        "/risk",
        json={"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05, "shift_bps": 25.0},
    )
    assert r_risk.status_code == 200
    rk = r_risk.json()
    eff = effective_risk(bond, 0.0525, val_date)
    krd = key_rate_durations(bond, val_date, ytm=0.0525)
    assert rk["effective_duration"] == float(eff.effective_duration)
    assert rk["effective_convexity"] == float(eff.effective_convexity)
    assert rk["total_krd"] == float(krd.total_duration)
    assert len(rk["price_yield_curve"]) == 33

    # /elasticity/fit and /elasticity/curve
    prices = [92.0, 96.0, 100.0, 104.0, 108.0]
    vols = [200.0 * ((p / 100.0) ** (-2.0)) for p in prices]
    r_fit = client.post(
        "/elasticity/fit",
        json={"prices": prices, "volumes": vols, "model": "constant_elasticity", "price_range": [80.0, 120.0]},
    )
    assert r_fit.status_code == 200
    fit_body = r_fit.json()
    direct_fit = fit_constant_elasticity(prices, vols)
    assert fit_body["fit"]["elasticity"] == pytest.approx(direct_fit.elasticity, abs=1e-12)
    assert fit_body["optimal_proceeds"]["optimal_price"] == 80.0

    r_curve = client.post(
        "/elasticity/curve",
        json={
            "demand": fit_body["fit"],
            "term_sheet": sheet,
            "valuation_date": "2026-12-05",
            "target_raises": [180_000.0, 400_000.0],
            "price_range": [80.0, 120.0],
        },
    )
    assert r_curve.status_code == 200
    c_body = r_curve.json()
    assert c_body["points"][0]["reachable"] is True
    assert c_body["points"][1]["reachable"] is False
    assert c_body["unreachable_targets"] == [400_000.0]

    direct_curve = issuer_tradeoff_curve(direct_fit, bond, val_date, [180_000.0, 400_000.0], price_range=(80.0, 120.0))
    assert c_body["points"][0]["ytm"] == direct_curve[0].ytm


def test_validation_422_and_nan_rejection_across_all_post_endpoints(tmp_path: Path):
    client = _client(tmp_path)
    sheet = _sample_sheet()

    endpoints_and_valid = [
        ("/price", {"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05}),
        ("/price/batch", {"valuation_date": "2026-12-05", "bonds": [sheet], "yields": [0.05]}),
        ("/yield", {"term_sheet": sheet, "valuation_date": "2026-12-05", "price": 100.0}),
        ("/schedule", {"term_sheet": sheet, "valuation_date": "2026-12-05"}),
        ("/risk", {"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05}),
        ("/elasticity/fit", {"prices": [95.0, 100.0, 105.0], "volumes": [110.0, 100.0, 90.0]}),
        (
            "/elasticity/curve",
            {
                "demand": {"model_type": "linear", "a": 1000.0, "b": 5.0, "r_squared": 1.0, "n": 3},
                "term_sheet": sheet,
                "valuation_date": "2026-12-05",
                "target_raises": [40000.0],
            },
        ),
    ]

    for path, valid in endpoints_and_valid:
        # Unknown field -> 422
        r_unk = client.post(path, json={**valid, "unexpected_extra": 123})
        assert r_unk.status_code == 422, path
        assert isinstance(r_unk.json()["detail"], list)
        assert "field" in r_unk.json()["detail"][0] and "message" in r_unk.json()["detail"][0]

        # Missing required field -> 422
        first_key = next(iter(valid.keys()))
        missing_payload = {k: v for k, v in valid.items() if k != first_key}
        r_miss = client.post(path, json=missing_payload)
        assert r_miss.status_code == 422, path

        # Bad date on date-accepting endpoints -> 422
        if "valuation_date" in valid:
            r_bad_date = client.post(path, json={**valid, "valuation_date": "20261205"})
            assert r_bad_date.status_code == 422, path
            r_bad_type = client.post(path, json={**valid, "valuation_date": 12345})
            assert r_bad_type.status_code == 422, path

    # NaN / inf raw JSON rejected with 422, never returned
    r_nan = client.post(
        "/price",
        content=json.dumps({"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": "NaN"}),
        headers={"Content-Type": "application/json"},
    )
    assert r_nan.status_code == 422
    r_inf = client.post(
        "/elasticity/fit",
        content='{"prices":[95,100,105],"volumes":[100,Infinity,80]}',
        headers={"Content-Type": "application/json"},
    )
    assert r_inf.status_code == 422


def test_domain_errors_return_422_with_engine_message(tmp_path: Path):
    client = _client(tmp_path)
    sheet = _sample_sheet()

    # Matured bond -> 422
    r_mat = client.post(
        "/price",
        json={"term_sheet": sheet, "valuation_date": "2035-01-01", "ytm": 0.05},
    )
    assert r_mat.status_code == 422
    assert "matured" in r_mat.json()["message"].lower()

    # Yield solve at maturity -> 422
    at_mat = {**sheet, "issue_date": "2020-01-15", "maturity_date": "2026-12-05", "settlement_days": 0}
    r_sol_mat = client.post(
        "/yield",
        json={"term_sheet": at_mat, "valuation_date": "2026-12-05", "price": 100.0},
    )
    assert r_sol_mat.status_code == 422
    assert "maturity_date" in r_sol_mat.json()["message"]

    # No solution in bracket -> 422
    r_br = client.post(
        "/yield",
        json={"term_sheet": sheet, "valuation_date": "2026-12-05", "price": 500.0, "bracket": [-0.05, 0.5]},
    )
    assert r_br.status_code == 422
    assert "bracket" in r_br.json()["message"].lower()


def test_batch_isolation_limits_and_10k_timing(tmp_path: Path):
    client = _client(tmp_path, max_batch_size=10_000)
    sheet = _sample_sheet()

    # 1 bad bond in 100 -> 99 results and 1 error, order preserved
    bonds = [{**sheet, "id": f"B-{i}"} for i in range(99)]
    bad = {**sheet, "id": "B-BAD", "issue_date": "2010-01-15", "maturity_date": "2015-01-15"}
    bonds.insert(42, bad)
    yields = [0.05] * 100

    r = client.post(
        "/price/batch",
        json={"valuation_date": "2026-12-05", "bonds": bonds, "yields": yields},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 100
    assert body["succeeded"] == 99
    assert body["failed"] == 1
    assert body["results"][42]["index"] == 42
    assert body["results"][42]["bond_id"] == "B-BAD"
    assert body["results"][42]["ok"] is False
    assert "matured" in body["results"][42]["error"].lower()

    # Over batch count limit -> 413
    client_small = _client(tmp_path, max_batch_size=5)
    r_lim = client_small.post(
        "/price/batch",
        json={"valuation_date": "2026-12-05", "bonds": bonds[:6], "yields": [0.05] * 6},
    )
    assert r_lim.status_code == 413

    # Body size limit -> 413
    client_tiny_body = _client(tmp_path, max_body_bytes=200)
    r_body = client_tiny_body.post("/price", json={"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05})
    assert r_body.status_code == 413

    # 10,000-bond /price/batch timing
    bonds_10k = [{**sheet, "id": f"B10K-{i}"} for i in range(10_000)]
    yields_10k = [0.04 + (i % 20) * 0.001 for i in range(10_000)]
    t0 = time.perf_counter()
    r10k = client.post(
        "/price/batch",
        json={"valuation_date": "2026-12-05", "bonds": bonds_10k, "yields": yields_10k},
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert r10k.status_code == 200
    assert r10k.json()["succeeded"] == 10_000
    print(f"[API /price/batch 10k latency]: {elapsed_ms:.2f} ms")


def test_determinism_samples_benchmark_invariants_500_and_static_mount(tmp_path: Path):
    client = _client(tmp_path)
    sheet = _sample_sheet()
    payload = {"term_sheet": sheet, "valuation_date": "2026-12-05", "ytm": 0.05}
    r1 = client.post("/price", json=payload)
    r2 = client.post("/price", json=payload)
    assert r1.content == r2.content

    # Samples
    r_samples = client.get("/samples")
    assert r_samples.status_code == 200
    assert len(r_samples.json()["samples"]) == 30

    r_one = client.get("/samples/IN-GSEC-2034")
    assert r_one.status_code == 200
    assert r_one.json()["term_sheet"]["id"] == "IN-GSEC-2034"

    r_404 = client.get("/samples/DOES-NOT-EXIST")
    assert r_404.status_code == 404

    # Benchmark with and without results.json
    r_bench = client.get("/benchmark")
    assert r_bench.status_code == 200
    assert "throughput" in r_bench.json()

    client_no_bench = _client(tmp_path, benchmark_path=tmp_path / "missing.json")
    r_nob = client_no_bench.get("/benchmark")
    assert r_nob.status_code == 404
    assert r_nob.json()["detail"] == "Run make bench first"

    # Invariants (< 10 seconds)
    t0 = time.perf_counter()
    r_inv = client.get("/invariants")
    inv_ms = (time.perf_counter() - t0) * 1000.0
    assert r_inv.status_code == 200
    assert r_inv.json()["all_passed"] is True
    assert inv_ms < 10_000.0
    print(f"[API /invariants latency]: {inv_ms:.2f} ms")

    # Injected unexpected exception -> 500 with request_id, no traceback
    app_500 = create_app(
        Settings(
            version=ENGINE_VERSION,
            samples_dir=DEFAULT_SAMPLES_DIR,
            benchmark_path=tmp_path / "missing.json",
            frontend_dist=tmp_path / "missing_dist",
            max_batch_size=100,
            max_elasticity_points=100,
            max_body_bytes=1024 * 1024,
            cors_origins=(),
            invariant_seed=42,
        )
    )

    @app_500.get("/boom")
    def boom():
        raise RuntimeError("secret internal failure")

    c500 = TestClient(app_500)
    r_boom = c500.get("/boom")
    assert r_boom.status_code == 500
    assert r_boom.json()["detail"] == "Internal server error"
    assert "request_id" in r_boom.json()
    assert "Traceback" not in r_boom.text and "secret internal failure" not in r_boom.text

    # Static mount: API routes still win over / static mount
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>UI</body></html>", encoding="utf-8")
    c_static = _client(tmp_path, frontend_dist=dist_dir)
    assert c_static.get("/").status_code == 200
    assert "UI" in c_static.get("/").text
    assert c_static.get("/health").json()["status"] == "ok"
    assert c_static.get("/docs").status_code == 200
