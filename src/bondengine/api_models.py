"""Pydantic v2 request and response schemas for the FastAPI endpoints."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from bondengine.models import BondTermSheet, RateCurve


def _require_finite(value: object, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number, got boolean")
    try:
        num = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}") from exc
    if not math.isfinite(num):
        raise ValueError(f"{name} must be a finite number, got {value}")
    return num


def _require_iso_date(value: object, name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        if len(value) == 10 and value[4] == "-" and value[7] == "-":
            try:
                return date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(f"{name} must be a valid ISO YYYY-MM-DD date, got {value!r}") from exc
        raise ValueError(f"{name} must be a strict ISO YYYY-MM-DD date, got {value!r}")
    raise ValueError(f"{name} must be an ISO YYYY-MM-DD date string, got {value!r}")


_SAMPLE_TERM_SHEET_EXAMPLE = {
    "id": "UST-2030",
    "issuer": "US Treasury",
    "currency": "USD",
    "face_value": 1000.0,
    "issue_date": "2025-01-15",
    "maturity_date": "2030-01-15",
    "coupon_type": "fixed",
    "coupon_rate": 0.045,
    "frequency": 2,
    "day_count": "ACT/ACT ICMA",
    "business_day_convention": "Modified Following",
    "calendar": "US",
    "settlement_days": 1,
}


class PriceRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "term_sheet": _SAMPLE_TERM_SHEET_EXAMPLE,
                    "valuation_date": "2026-12-05",
                    "ytm": 0.05,
                }
            ]
        },
    )

    term_sheet: BondTermSheet
    valuation_date: date
    ytm: float | None = None
    clean_price: float | None = None
    rate_curve: RateCurve | None = None

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @field_validator("ytm", "clean_price", mode="before")
    @classmethod
    def _val_floats(cls, v: object, info) -> float | None:
        if v is None:
            return None
        return _require_finite(v, info.field_name)

    @model_validator(mode="after")
    def _exactly_one_input(self) -> PriceRequest:
        if (self.ytm is None) == (self.clean_price is None):
            raise ValueError("Provide exactly one of 'ytm' or 'clean_price'")
        return self


class PriceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valuation_date: date
    settlement_date: date
    clean_price: float
    dirty_price: float
    accrued_interest: float
    ytm: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    workout_date: date
    is_called: bool
    price_to_maturity_clean: float


class BatchPriceRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "valuation_date": "2026-12-05",
                    "bonds": [_SAMPLE_TERM_SHEET_EXAMPLE],
                    "yields": [0.048],
                    "chunk_size": 10000,
                }
            ]
        },
    )

    valuation_date: date
    bonds: list[dict[str, Any]]
    yields: list[Any]
    rate_curve: RateCurve | None = None
    chunk_size: int = Field(default=10_000, ge=1, le=100_000)

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @model_validator(mode="after")
    def _match_lengths(self) -> BatchPriceRequest:
        if len(self.bonds) != len(self.yields):
            raise ValueError(
                f"bonds length ({len(self.bonds)}) must match yields length ({len(self.yields)})"
            )
        return self


class BatchBondItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    bond_id: str
    ok: bool
    error: str | None = None
    clean_price: float | None = None
    dirty_price: float | None = None
    accrued_interest: float | None = None
    ytm: float | None = None
    macaulay_duration: float | None = None
    modified_duration: float | None = None
    convexity: float | None = None
    dv01: float | None = None
    workout_date: date | None = None
    is_called: bool | None = None


class BatchPriceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valuation_date: date
    total: int
    succeeded: int
    failed: int
    elapsed_ms: float
    throughput_bonds_per_sec: float
    results: list[BatchBondItemResponse]


class YieldRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "term_sheet": _SAMPLE_TERM_SHEET_EXAMPLE,
                    "valuation_date": "2026-12-05",
                    "price": 98.5,
                    "price_type": "clean",
                }
            ]
        },
    )

    term_sheet: BondTermSheet
    valuation_date: date
    price: float
    price_type: Literal["clean", "dirty"] = "clean"
    rate_curve: RateCurve | None = None
    bracket: tuple[float, float] = (-0.90, 5.0)

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @field_validator("price", mode="before")
    @classmethod
    def _val_price(cls, v: object) -> float:
        return _require_finite(v, "price")

    @field_validator("bracket")
    @classmethod
    def _val_bracket(cls, v: tuple[float, float]) -> tuple[float, float]:
        lo = _require_finite(v[0], "bracket[0]")
        hi = _require_finite(v[1], "bracket[1]")
        if lo >= hi:
            raise ValueError("bracket[0] must be < bracket[1]")
        return (lo, hi)


class YieldResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ytm: float
    iterations: int
    residual: float
    converged: bool
    method: str
    workout_date: date
    is_called: bool
    dirty_price: float
    clean_price: float
    accrued_interest: float


class ScheduleRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "term_sheet": _SAMPLE_TERM_SHEET_EXAMPLE,
                    "valuation_date": "2026-12-05",
                    "ytm": 0.05,
                }
            ]
        },
    )

    term_sheet: BondTermSheet
    valuation_date: date
    ytm: float | None = None
    rate_curve: RateCurve | None = None

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @field_validator("ytm", mode="before")
    @classmethod
    def _val_ytm(cls, v: object) -> float | None:
        if v is None:
            return None
        return _require_finite(v, "ytm")


class ScheduleRowResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_index: int
    accrual_start: date
    unadjusted_date: date
    adjusted_date: date
    year_fraction: float
    coupon_rate: float
    coupon_amount: float
    principal_amount: float
    amount: float
    discount_factor: float | None
    pv: float | None
    is_future: bool
    is_stub: bool
    kind: str


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bond_id: str
    valuation_date: date
    settlement_date: date
    ytm_used: float
    dirty_price: float | None
    rows: list[ScheduleRowResponse]


class RiskRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "term_sheet": _SAMPLE_TERM_SHEET_EXAMPLE,
                    "valuation_date": "2026-12-05",
                    "ytm": 0.05,
                    "shift_bps": 0.0,
                    "y_min": -0.02,
                    "y_max": 0.14,
                    "curve_points": 25,
                }
            ]
        },
    )

    term_sheet: BondTermSheet
    valuation_date: date
    ytm: float
    shift_bps: float = 0.0
    bump_bps: float = Field(default=10.0, gt=0.0, le=500.0)
    y_min: float = -0.02
    y_max: float = 0.15
    curve_points: int = Field(default=33, ge=2, le=201)
    key_tenors: list[float] | None = None
    rate_curve: RateCurve | None = None

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @field_validator("ytm", "shift_bps", "bump_bps", "y_min", "y_max", mode="before")
    @classmethod
    def _val_floats(cls, v: object, info) -> float:
        return _require_finite(v, info.field_name)

    @model_validator(mode="after")
    def _check_range(self) -> RiskRequest:
        if self.y_min >= self.y_max:
            raise ValueError("y_min must be strictly less than y_max")
        return self


class KeyRateDurationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenor_years: float
    duration: float
    dv01: float


class PriceYieldPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ytm: float
    clean_price: float
    dirty_price: float


class RiskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valuation_date: date
    settlement_date: date
    effective_ytm: float
    clean_price: float
    dirty_price: float
    accrued_interest: float
    effective_duration: float
    effective_convexity: float
    effective_dv01: float
    workout_date_base: date
    workout_date_up: date
    workout_date_down: date
    is_called_base: bool
    key_rate_durations: list[KeyRateDurationItem]
    total_krd: float
    price_yield_curve: list[PriceYieldPoint]


class ElasticityFitRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "prices": [95.0, 98.0, 100.0, 102.0, 105.0],
                    "volumes": [552.0, 520.0, 500.0, 480.0, 453.0],
                    "model": "constant_elasticity",
                    "price_range": [90.0, 110.0],
                }
            ]
        },
    )

    prices: list[float]
    volumes: list[float]
    model: Literal["constant_elasticity", "linear"] = "constant_elasticity"
    p0: float | None = None
    price_range: tuple[float, float] | None = None

    @field_validator("prices", "volumes", mode="before")
    @classmethod
    def _check_lists(cls, v: object, info) -> list[float]:
        if not isinstance(v, list):
            raise ValueError(f"{info.field_name} must be a list of numbers")
        return [_require_finite(x, f"{info.field_name}[]") for x in v]

    @field_validator("p0", mode="before")
    @classmethod
    def _val_p0(cls, v: object) -> float | None:
        if v is None:
            return None
        return _require_finite(v, "p0")

    @field_validator("price_range")
    @classmethod
    def _val_range(cls, v: tuple[float, float] | None) -> tuple[float, float] | None:
        if v is None:
            return None
        lo = _require_finite(v[0], "price_range[0]")
        hi = _require_finite(v[1], "price_range[1]")
        if lo <= 0.0 or lo >= hi:
            raise ValueError("price_range must satisfy 0 < price_range[0] < price_range[1]")
        return (lo, hi)


class FittedDemandSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    model_type: Literal["constant_elasticity", "linear"]
    q0: float | None = None
    p0: float | None = None
    elasticity: float | None = None
    std_error: float | None = None
    ci_lower: float | None = None
    ci_upper: float | None = None
    a: float | None = None
    b: float | None = None
    se_a: float | None = None
    se_b: float | None = None
    r_squared: float
    n: int


class OptimalProceedsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_type: str
    optimal_price: float
    expected_volume: float
    max_proceeds_per_100: float
    is_interior: bool
    is_flat: bool
    note: str


class ElasticityCurvePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: float
    predicted_volume: float
    ci_lower_volume: float | None = None
    ci_upper_volume: float | None = None


class ElasticityFitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fit: FittedDemandSpec
    point_elasticity_at_mean: float
    arc_elasticity_bounds: float
    optimal_proceeds: OptimalProceedsResponse
    fitted_curve: list[ElasticityCurvePoint]


class ElasticityCurveRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "demand": {
                        "model_type": "constant_elasticity",
                        "q0": 500.0,
                        "p0": 100.0,
                        "elasticity": 2.0,
                        "r_squared": 0.99,
                        "n": 5,
                    },
                    "term_sheet": _SAMPLE_TERM_SHEET_EXAMPLE,
                    "valuation_date": "2026-12-05",
                    "target_raises": [400000.0, 500000.0, 600000.0],
                    "price_range": [80.0, 120.0],
                }
            ]
        },
    )

    demand: FittedDemandSpec
    term_sheet: BondTermSheet
    valuation_date: date
    target_raises: list[float] = Field(..., min_length=1)
    price_range: tuple[float, float] = (20.0, 200.0)
    rate_curve: RateCurve | None = None

    @field_validator("valuation_date", mode="before")
    @classmethod
    def _val_date(cls, v: object) -> date:
        return _require_iso_date(v, "valuation_date")

    @field_validator("target_raises", mode="before")
    @classmethod
    def _val_targets(cls, v: object) -> list[float]:
        if not isinstance(v, list):
            raise ValueError("target_raises must be a list of numbers")
        return [_require_finite(x, "target_raises[]") for x in v]


class TradeoffPointResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_raise: float
    reachable: bool
    price: float | None = None
    expected_volume: float | None = None
    ytm: float | None = None
    message: str


class ElasticityCurveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bond_id: str
    valuation_date: date
    points: list[TradeoffPointResponse]
    unreachable_targets: list[float]
