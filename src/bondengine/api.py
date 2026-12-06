"""FastAPI HTTP service exposing the bond pricing, risk, batch, and elasticity engine."""

from __future__ import annotations

import json
import logging
import math
import time
import uuid
from decimal import Decimal
from typing import Any

import anyio
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from bondengine.api_models import (
    BatchBondItemResponse,
    BatchPriceRequest,
    BatchPriceResponse,
    ElasticityCurvePoint,
    ElasticityCurveRequest,
    ElasticityCurveResponse,
    ElasticityFitRequest,
    ElasticityFitResponse,
    FittedDemandSpec,
    KeyRateDurationItem,
    OptimalProceedsResponse,
    PriceRequest,
    PriceResponse,
    PriceYieldPoint,
    RiskRequest,
    RiskResponse,
    ScheduleRequest,
    ScheduleResponse,
    ScheduleRowResponse,
    TradeoffPointResponse,
    YieldRequest,
    YieldResponse,
)
from bondengine.batch import price_batch
from bondengine.calendar import load_calendar
from bondengine.config import Settings, load_settings
from bondengine.elasticity import (
    ConstantElasticityModel,
    LinearDemandModel,
    arc_elasticity,
    fit_demand_model,
    issuer_tradeoff_curve,
    optimal_proceeds_price,
    point_elasticity,
)
from bondengine.invariants import run_invariants
from bondengine.pricing import (
    _WORK_PREC,
    _build_discount_terms,
    _compounding_frequency,
    _evaluate_terms_at_yield,
    _validate_and_settle,
    price_bond,
    solve_yield,
)
from bondengine.risk import DEFAULT_KEY_RATE_TENORS, effective_risk, key_rate_durations
from bondengine.samples import load_sample_bonds
from bondengine.schedule import compute_settlement_date, generate_schedule

logger = logging.getLogger("bondengine.api")


def _clean_float(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings if settings is not None else load_settings()

    app = FastAPI(
        title="High-Precision Bond Pricing Engine",
        version=cfg.version,
        description="Deterministic Decimal & vectorized NumPy bond pricing, risk, and demand elasticity API.",
    )
    app.state.settings = cfg

    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.cors_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )

    @app.middleware("http")
    async def request_guard_and_logging(request: Request, call_next):
        req_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > cfg.max_body_bytes:
                    dur_ms = (time.perf_counter() - start) * 1000.0
                    logger.info(
                        json.dumps(
                            {
                                "request_id": req_id,
                                "method": request.method,
                                "path": request.url.path,
                                "status": 413,
                                "duration_ms": round(dur_ms, 2),
                            }
                        )
                    )
                    return JSONResponse(
                        status_code=413,
                        content={
                            "detail": f"Request body exceeds limit of {cfg.max_body_bytes} bytes"
                        },
                    )
            except ValueError:
                pass

        body = await request.body()
        if len(body) > cfg.max_body_bytes:
            dur_ms = (time.perf_counter() - start) * 1000.0
            logger.info(
                json.dumps(
                    {
                        "request_id": req_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": 413,
                        "duration_ms": round(dur_ms, 2),
                    }
                )
            )
            return JSONResponse(
                status_code=413,
                content={
                    "detail": f"Request body exceeds limit of {cfg.max_body_bytes} bytes"
                },
            )

        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error request_id=%s path=%s", req_id, request.url.path)
            dur_ms = (time.perf_counter() - start) * 1000.0
            logger.info(
                json.dumps(
                    {
                        "request_id": req_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": 500,
                        "duration_ms": round(dur_ms, 2),
                    }
                )
            )
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "request_id": req_id},
            )

        dur_ms = (time.perf_counter() - start) * 1000.0
        logger.info(
            json.dumps(
                {
                    "request_id": req_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(dur_ms, 2),
                }
            )
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            errors.append({"field": loc, "message": err.get("msg", "Invalid value")})
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.exception_handler(ValueError)
    async def domain_value_error_handler(_request: Request, exc: ValueError):
        msg = str(exc)
        return JSONResponse(
            status_code=422,
            content={"detail": [{"field": "engine", "message": msg}], "message": msg},
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": cfg.version}

    @app.get("/samples")
    def get_samples() -> dict[str, Any]:
        bonds, default_val_date, rate_curve, yields_map = load_sample_bonds(cfg.samples_dir)
        return {
            "valuation_date": default_val_date.isoformat(),
            "rate_curve": rate_curve.model_dump(mode="json"),
            "yields": yields_map,
            "samples": [b.model_dump(mode="json") for b in bonds],
        }

    @app.get("/samples/{bond_id}")
    def get_sample_by_id(bond_id: str) -> dict[str, Any]:
        bonds, default_val_date, rate_curve, yields_map = load_sample_bonds(cfg.samples_dir)
        for b in bonds:
            if b.id == bond_id:
                return {
                    "valuation_date": default_val_date.isoformat(),
                    "market_yield": yields_map.get(b.id),
                    "rate_curve": rate_curve.model_dump(mode="json")
                    if b.coupon_type.value == "floating"
                    else None,
                    "term_sheet": b.model_dump(mode="json"),
                }
        raise HTTPException(status_code=404, detail=f"Sample bond '{bond_id}' not found")

    @app.get("/benchmark")
    def get_benchmark() -> dict[str, Any]:
        if not cfg.benchmark_path.exists():
            raise HTTPException(status_code=404, detail="Run make bench first")
        return json.loads(cfg.benchmark_path.read_text(encoding="utf-8"))

    @app.get("/invariants")
    def get_invariants(valuation_date: str | None = None) -> dict[str, Any]:
        from datetime import date

        _, default_val_date, _, _ = load_sample_bonds(cfg.samples_dir)
        val_date = date.fromisoformat(valuation_date) if valuation_date else default_val_date
        checks = run_invariants(seed=cfg.invariant_seed, valuation_date=val_date)
        return {
            "seed": cfg.invariant_seed,
            "valuation_date": val_date.isoformat(),
            "all_passed": all(passed for _, passed, _ in checks),
            "checks": [
                {"name": name, "passed": passed, "detail": detail}
                for name, passed, detail in checks
            ],
        }

    @app.post("/price", response_model=PriceResponse)
    def post_price(req: PriceRequest) -> PriceResponse:
        if req.ytm is not None:
            ytm_used = req.ytm
        else:
            assert req.clean_price is not None
            solved = solve_yield(
                req.term_sheet,
                req.clean_price,
                req.valuation_date,
                price_type="clean",
                rate_curve=req.rate_curve,
            )
            ytm_used = float(solved.ytm)

        res = price_bond(
            req.term_sheet,
            ytm_used,
            req.valuation_date,
            rate_curve=req.rate_curve,
        )
        return PriceResponse(
            valuation_date=res.valuation_date,
            settlement_date=res.settlement_date,
            clean_price=float(res.clean_price),
            dirty_price=float(res.dirty_price),
            accrued_interest=float(res.accrued_interest),
            ytm=float(res.ytm),
            macaulay_duration=float(res.macaulay_duration),
            modified_duration=float(res.modified_duration),
            convexity=float(res.convexity),
            dv01=float(res.dv01),
            workout_date=res.workout_date,
            is_called=res.is_called,
            price_to_maturity_clean=float(res.price_to_maturity_clean),
        )

    @app.post("/price/batch", response_model=BatchPriceResponse)
    async def post_price_batch(req: BatchPriceRequest) -> BatchPriceResponse:
        if len(req.bonds) > cfg.max_batch_size:
            raise HTTPException(
                status_code=413,
                detail=f"Batch size {len(req.bonds)} exceeds maximum limit of {cfg.max_batch_size}",
            )

        t0 = time.perf_counter()
        raw_results = await anyio.to_thread.run_sync(
            lambda: price_batch(
                req.bonds,
                req.yields,
                req.valuation_date,
                chunk_size=req.chunk_size,
                rate_curve=req.rate_curve,
            )
        )
        elapsed_sec = time.perf_counter() - t0
        elapsed_ms = elapsed_sec * 1000.0
        total = len(raw_results)
        succeeded = sum(1 for r in raw_results if r.ok)
        failed = total - succeeded

        items: list[BatchBondItemResponse] = []
        for r in raw_results:
            if not r.ok:
                items.append(
                    BatchBondItemResponse(
                        index=r.index,
                        bond_id=r.bond_id,
                        ok=False,
                        error=r.error,
                    )
                )
                continue

            vals = (
                r.clean_price,
                r.dirty_price,
                r.accrued_interest,
                r.ytm,
                r.macaulay_duration,
                r.modified_duration,
                r.convexity,
                r.dv01,
            )
            if any(v is not None and not math.isfinite(v) for v in vals):
                items.append(
                    BatchBondItemResponse(
                        index=r.index,
                        bond_id=r.bond_id,
                        ok=False,
                        error="Non-finite numerical result",
                    )
                )
            else:
                items.append(
                    BatchBondItemResponse(
                        index=r.index,
                        bond_id=r.bond_id,
                        ok=True,
                        clean_price=_clean_float(r.clean_price),
                        dirty_price=_clean_float(r.dirty_price),
                        accrued_interest=_clean_float(r.accrued_interest),
                        ytm=_clean_float(r.ytm),
                        macaulay_duration=_clean_float(r.macaulay_duration),
                        modified_duration=_clean_float(r.modified_duration),
                        convexity=_clean_float(r.convexity),
                        dv01=_clean_float(r.dv01),
                        workout_date=r.workout_date,
                        is_called=r.is_called,
                    )
                )

        return BatchPriceResponse(
            valuation_date=req.valuation_date,
            total=total,
            succeeded=succeeded,
            failed=failed,
            elapsed_ms=round(elapsed_ms, 3),
            throughput_bonds_per_sec=round(total / elapsed_sec, 1) if elapsed_sec > 0 else 0.0,
            results=items,
        )

    @app.post("/yield", response_model=YieldResponse)
    def post_yield(req: YieldRequest) -> YieldResponse:
        res = solve_yield(
            req.term_sheet,
            req.price,
            req.valuation_date,
            price_type=req.price_type,
            rate_curve=req.rate_curve,
            bracket=req.bracket,
        )
        return YieldResponse(
            ytm=float(res.ytm),
            iterations=res.iterations,
            residual=float(res.residual),
            converged=True,
            method=res.method,
            workout_date=res.workout_date,
            is_called=res.is_called,
            dirty_price=float(res.dirty_price),
            clean_price=float(res.clean_price),
            accrued_interest=float(res.accrued_interest),
        )

    @app.post("/schedule", response_model=ScheduleResponse)
    def post_schedule(req: ScheduleRequest) -> ScheduleResponse:
        cal = load_calendar(req.term_sheet.calendar)
        settle = compute_settlement_date(req.valuation_date, req.term_sheet, cal)
        sched = generate_schedule(
            req.term_sheet,
            valuation_date=req.valuation_date,
            rate_curve=req.rate_curve,
            calendar=cal,
        )
        ytm_used = req.ytm if req.ytm is not None else req.term_sheet.coupon_rate
        scale = 100.0 / req.term_sheet.face_value

        pv_by_end: dict[tuple[Any, Any], tuple[float, float]] = {}
        dirty_price_val: float | None = None
        if req.valuation_date <= req.term_sheet.maturity_date and settle <= req.term_sheet.maturity_date:
            if settle < req.term_sheet.maturity_date:
                from decimal import ROUND_HALF_EVEN, localcontext

                with localcontext() as ctx:
                    ctx.prec = _WORK_PREC
                    ctx.rounding = ROUND_HALF_EVEN
                    freq = _compounding_frequency(req.term_sheet)
                    terms = _build_discount_terms(
                        req.term_sheet,
                        sched,
                        settle,
                        freq,
                        Decimal("100") / Decimal(str(req.term_sheet.face_value)),
                    )
                    dirty_dec, _, _, _, dcfs = _evaluate_terms_at_yield(
                        terms, Decimal(str(ytm_used)), freq
                    )
                    dirty_price_val = float(dirty_dec)
                    for d in dcfs:
                        df = float(d.present_value_per_100 / d.cash_flow_per_100) if d.cash_flow_per_100 != 0 else 0.0
                        pv_by_end[(d.accrual_start, d.accrual_end)] = (df, float(d.present_value_per_100))
            else:
                dirty_price_val = 100.0

        rows: list[ScheduleRowResponse] = []
        for cf in sched:
            is_future = cf.accrual_end > settle
            df_val, pv_val = pv_by_end.get((cf.accrual_start, cf.accrual_end), (None, None))
            rows.append(
                ScheduleRowResponse(
                    period_index=cf.period_index,
                    accrual_start=cf.accrual_start,
                    unadjusted_date=cf.accrual_end,
                    adjusted_date=cf.payment_date,
                    year_fraction=cf.year_fraction,
                    coupon_rate=cf.coupon_rate,
                    coupon_amount=cf.coupon_amount * scale,
                    principal_amount=cf.principal_amount * scale,
                    amount=cf.total_amount * scale,
                    discount_factor=df_val,
                    pv=pv_val,
                    is_future=is_future,
                    is_stub=cf.is_stub,
                    kind=cf.kind,
                )
            )

        return ScheduleResponse(
            bond_id=req.term_sheet.id,
            valuation_date=req.valuation_date,
            settlement_date=settle,
            ytm_used=ytm_used,
            dirty_price=dirty_price_val,
            rows=rows,
        )

    @app.post("/risk", response_model=RiskResponse)
    def post_risk(req: RiskRequest) -> RiskResponse:
        cal = load_calendar(req.term_sheet.calendar)
        _validate_and_settle(req.term_sheet, req.valuation_date, cal)
        eff_ytm = Decimal(str(req.ytm)) + Decimal(str(req.shift_bps)) / Decimal("10000")
        eff = effective_risk(
            req.term_sheet,
            eff_ytm,
            req.valuation_date,
            bump_bps=Decimal(str(req.bump_bps)),
            rate_curve=req.rate_curve,
            calendar=cal,
        )
        tenors = (
            tuple(Decimal(str(t)) for t in req.key_tenors)
            if req.key_tenors is not None
            else DEFAULT_KEY_RATE_TENORS
        )
        krd = key_rate_durations(
            req.term_sheet,
            req.valuation_date,
            ytm=eff_ytm,
            key_tenors=tenors,
            bump_bps=Decimal(str(req.bump_bps)),
            calendar=cal,
        )
        grid = np.linspace(req.y_min, req.y_max, req.curve_points)
        curve_pts: list[PriceYieldPoint] = []
        for y_pt in grid:
            pr = price_bond(
                req.term_sheet,
                float(y_pt),
                req.valuation_date,
                rate_curve=req.rate_curve,
                calendar=cal,
            )
            curve_pts.append(
                PriceYieldPoint(
                    ytm=round(float(y_pt), 8),
                    clean_price=float(pr.clean_price),
                    dirty_price=float(pr.dirty_price),
                )
            )

        return RiskResponse(
            valuation_date=eff.valuation_date,
            settlement_date=eff.settlement_date,
            effective_ytm=float(eff_ytm),
            clean_price=float(eff.clean_price),
            dirty_price=float(eff.dirty_price),
            accrued_interest=float(eff.accrued_interest),
            effective_duration=float(eff.effective_duration),
            effective_convexity=float(eff.effective_convexity),
            effective_dv01=float(eff.effective_dv01),
            workout_date_base=eff.workout_date_base,
            workout_date_up=eff.workout_date_up,
            workout_date_down=eff.workout_date_down,
            is_called_base=eff.is_called_base,
            key_rate_durations=[
                KeyRateDurationItem(
                    tenor_years=float(e.tenor_years),
                    duration=float(e.duration),
                    dv01=float(e.dv01),
                )
                for e in krd.entries
            ],
            total_krd=float(krd.total_duration),
            price_yield_curve=curve_pts,
        )

    @app.post("/elasticity/fit", response_model=ElasticityFitResponse)
    def post_elasticity_fit(req: ElasticityFitRequest) -> ElasticityFitResponse:
        if len(req.prices) > cfg.max_elasticity_points or len(req.volumes) > cfg.max_elasticity_points:
            raise HTTPException(
                status_code=413,
                detail=f"Elasticity input exceeds maximum of {cfg.max_elasticity_points} points",
            )

        fitted = fit_demand_model(req.prices, req.volumes, model=req.model, p0=req.p0)
        p_lo = min(req.prices)
        p_hi = max(req.prices)
        pr_range = req.price_range if req.price_range is not None else (p_lo, p_hi)
        opt = optimal_proceeds_price(fitted, price_range=pr_range)

        mean_p = float(np.mean(req.prices))
        pt_el = point_elasticity(fitted, mean_p)
        arc_el = arc_elasticity(fitted, p_lo, p_hi)

        if isinstance(fitted, ConstantElasticityModel):
            spec = FittedDemandSpec(
                model_type="constant_elasticity",
                q0=fitted.q0,
                p0=fitted.p0,
                elasticity=fitted.elasticity,
                std_error=fitted.std_error,
                ci_lower=fitted.ci_lower,
                ci_upper=fitted.ci_upper,
                r_squared=fitted.r_squared,
                n=fitted.n,
            )
        else:
            spec = FittedDemandSpec(
                model_type="linear",
                a=fitted.a,
                b=fitted.b,
                se_a=fitted.se_a,
                se_b=fitted.se_b,
                r_squared=fitted.r_squared,
                n=fitted.n,
            )

        curve_prices = np.linspace(pr_range[0], pr_range[1], 25)
        curve_pts: list[ElasticityCurvePoint] = []
        for p_val in curve_prices:
            pf = float(p_val)
            pred = fitted.predict(pf)
            if isinstance(fitted, ConstantElasticityModel):
                v_lo = fitted.q0 * ((pf / fitted.p0) ** (-fitted.ci_upper))
                v_hi = fitted.q0 * ((pf / fitted.p0) ** (-fitted.ci_lower))
                curve_pts.append(
                    ElasticityCurvePoint(
                        price=round(pf, 6),
                        predicted_volume=pred,
                        ci_lower_volume=min(v_lo, v_hi),
                        ci_upper_volume=max(v_lo, v_hi),
                    )
                )
            else:
                curve_pts.append(
                    ElasticityCurvePoint(
                        price=round(pf, 6),
                        predicted_volume=pred,
                    )
                )

        return ElasticityFitResponse(
            fit=spec,
            point_elasticity_at_mean=pt_el,
            arc_elasticity_bounds=arc_el,
            optimal_proceeds=OptimalProceedsResponse(
                model_type=opt.model_type,
                optimal_price=opt.optimal_price,
                expected_volume=opt.expected_volume,
                max_proceeds_per_100=opt.max_proceeds_per_100,
                is_interior=opt.is_interior,
                is_flat=opt.is_flat,
                note=opt.note,
            ),
            fitted_curve=curve_pts,
        )

    @app.post("/elasticity/curve", response_model=ElasticityCurveResponse)
    def post_elasticity_curve(req: ElasticityCurveRequest) -> ElasticityCurveResponse:
        if len(req.target_raises) > cfg.max_elasticity_points:
            raise HTTPException(
                status_code=413,
                detail=f"target_raises exceeds maximum of {cfg.max_elasticity_points} points",
            )

        d = req.demand
        if d.model_type == "constant_elasticity":
            if d.q0 is None or d.p0 is None or d.elasticity is None:
                raise ValueError("constant_elasticity demand requires q0, p0, and elasticity")
            model_obj: ConstantElasticityModel | LinearDemandModel = ConstantElasticityModel(
                model_type="constant_elasticity",
                q0=d.q0,
                p0=d.p0,
                elasticity=d.elasticity,
                std_error=d.std_error or 0.0,
                ci_lower=d.ci_lower or d.elasticity,
                ci_upper=d.ci_upper or d.elasticity,
                r_squared=d.r_squared,
                n=d.n,
            )
        else:
            if d.a is None or d.b is None:
                raise ValueError("linear demand requires a and b")
            model_obj = LinearDemandModel(
                model_type="linear",
                a=d.a,
                b=d.b,
                se_a=d.se_a or 0.0,
                se_b=d.se_b or 0.0,
                r_squared=d.r_squared,
                n=d.n,
            )

        pts = issuer_tradeoff_curve(
            model_obj,
            req.term_sheet,
            req.valuation_date,
            req.target_raises,
            price_range=req.price_range,
            rate_curve=req.rate_curve,
        )
        return ElasticityCurveResponse(
            bond_id=req.term_sheet.id,
            valuation_date=req.valuation_date,
            points=[
                TradeoffPointResponse(
                    target_raise=p.target_raise,
                    reachable=p.reachable,
                    price=p.price,
                    expected_volume=p.expected_volume,
                    ytm=p.ytm,
                    message=p.message,
                )
                for p in pts
            ],
            unreachable_targets=[p.target_raise for p in pts if not p.reachable],
        )

    # Mount static frontend LAST so all API routes take precedence.
    if cfg.frontend_dist.exists() and cfg.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(cfg.frontend_dist), html=True), name="frontend")
    else:

        @app.get("/")
        def root_hint() -> dict[str, str]:
            return {
                "message": "Frontend bundle not found. Build frontend/dist or visit /docs.",
                "docs": "/docs",
            }

    return app


app = create_app()
