"""Pydantic v2 domain models for bond term sheets, market data, and results."""

from __future__ import annotations

import math
from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from bondengine.calendar import BusinessDayConvention, parse_business_day_convention
from bondengine.daycount import DayCountConvention, parse_day_count


class CouponType(str, Enum):
    """Supported bond coupon structures."""

    ZERO = "zero"
    FIXED = "fixed"
    STEP_UP = "step_up"
    AMORTIZING = "amortizing"
    FLOATING = "floating"
    CALLABLE = "callable"


_COUPON_TYPE_ALIASES: dict[str, CouponType] = {
    "zero": CouponType.ZERO,
    "zero-coupon": CouponType.ZERO,
    "zero_coupon": CouponType.ZERO,
    "fixed": CouponType.FIXED,
    "step_up": CouponType.STEP_UP,
    "step-up": CouponType.STEP_UP,
    "stepup": CouponType.STEP_UP,
    "amortizing": CouponType.AMORTIZING,
    "floating": CouponType.FLOATING,
    "frn": CouponType.FLOATING,
    "callable": CouponType.CALLABLE,
}

_FREQUENCY_ALIASES: dict[str, int] = {
    "zero": 0,
    "none": 0,
    "annual": 1,
    "annually": 1,
    "semiannual": 2,
    "semi-annual": 2,
    "semi_annual": 2,
    "quarterly": 4,
    "monthly": 12,
}


class StubConvention(str, Enum):
    """Schedule stub placement conventions."""

    SHORT_FRONT = "short_front"
    LONG_FRONT = "long_front"
    SHORT_BACK = "short_back"
    LONG_BACK = "long_back"


def _check_finite(value: object, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a finite number, got boolean {value}")
    try:
        num = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a finite number, got {value!r}") from exc
    if not math.isfinite(num):
        raise ValueError(f"{field_name} must be a finite number, got {value}")
    return num


class StepUpEntry(BaseModel):
    """Coupon rate step-up effective from a given date."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    effective_date: date
    coupon_rate: float = Field(..., ge=-0.5, le=1.0)

    @field_validator("coupon_rate", mode="before")
    @classmethod
    def _finite_rate(cls, v: object) -> float:
        return _check_finite(v, "coupon_rate")


class AmortizationEntry(BaseModel):
    """Scheduled principal repayment expressed as a fraction of initial face value."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    date: date
    principal_pct: float = Field(..., gt=0.0, le=1.0)

    @field_validator("principal_pct", mode="before")
    @classmethod
    def _finite_pct(cls, v: object) -> float:
        return _check_finite(v, "principal_pct")


class CallScheduleEntry(BaseModel):
    """Optional call date and clean call price per 100 of face value."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    call_date: date
    call_price: float = Field(..., gt=0.0)

    @field_validator("call_price", mode="before")
    @classmethod
    def _finite_price(cls, v: object) -> float:
        return _check_finite(v, "call_price")


class RateCurvePoint(BaseModel):
    """Point on a continuously compounded zero-rate curve (tenor in years, rate in decimal)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    tenor_years: float = Field(..., ge=0.0)
    rate: float = Field(..., ge=-0.5, le=1.0)

    @field_validator("tenor_years", "rate", mode="before")
    @classmethod
    def _finite_vals(cls, v: object, info) -> float:
        return _check_finite(v, info.field_name)


class RateCurve(BaseModel):
    """Piecewise-linear continuously compounded zero curve with flat extrapolation."""

    model_config = ConfigDict(extra="forbid")

    points: list[RateCurvePoint] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_sorted(self) -> RateCurve:
        tenors = [p.tenor_years for p in self.points]
        if len(set(tenors)) != len(tenors):
            raise ValueError("RateCurve tenors must be unique")
        self.points = sorted(self.points, key=lambda p: p.tenor_years)
        return self

    def zero_rate(self, tenor_years: float) -> float:
        """Interpolate zero rate at tenor_years with flat extrapolation."""
        _check_finite(tenor_years, "tenor_years")
        if tenor_years <= self.points[0].tenor_years:
            return self.points[0].rate
        if tenor_years >= self.points[-1].tenor_years:
            return self.points[-1].rate

        for idx in range(len(self.points) - 1):
            p0 = self.points[idx]
            p1 = self.points[idx + 1]
            if p0.tenor_years <= tenor_years <= p1.tenor_years:
                weight = (tenor_years - p0.tenor_years) / (p1.tenor_years - p0.tenor_years)
                return p0.rate + weight * (p1.rate - p0.rate)
        return self.points[-1].rate

    def discount_factor(self, tenor_years: float) -> float:
        """Compute continuously compounded discount factor exp(-z(t) * t)."""
        if tenor_years <= 0.0:
            return 1.0
        z = self.zero_rate(tenor_years)
        return math.exp(-z * tenor_years)

    def forward_rate(self, t1: float, t2: float) -> float:
        """Compute simple forward rate over [t1, t2] implied by the zero curve."""
        _check_finite(t1, "t1")
        _check_finite(t2, "t2")
        if t2 < t1:
            raise ValueError(f"t2 ({t2}) must be >= t1 ({t1})")
        if t2 == t1:
            return self.zero_rate(t1)
        df1 = self.discount_factor(t1)
        df2 = self.discount_factor(t2)
        return (df1 / df2 - 1.0) / (t2 - t1)


class BondTermSheet(BaseModel):
    """Canonical JSON term sheet describing a fixed-income instrument."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1)
    issuer: str = Field(..., min_length=1)
    currency: str = Field(..., min_length=1, max_length=10)
    face_value: float = Field(..., gt=0.0)
    issue_date: date
    maturity_date: date
    coupon_type: CouponType
    coupon_rate: float = Field(default=0.0, ge=-0.5, le=1.0)
    frequency: int = Field(default=2)
    day_count: DayCountConvention
    business_day_convention: BusinessDayConvention = BusinessDayConvention.MODIFIED_FOLLOWING
    calendar: str = Field(default="US", min_length=1)
    settlement_days: int = Field(default=1, ge=0, le=30)
    end_of_month: bool = True
    stub_convention: StubConvention = StubConvention.SHORT_FRONT
    first_coupon_date: date | None = None
    penultimate_coupon_date: date | None = None
    spread: float = Field(default=0.0, ge=-0.5, le=1.0)
    step_up_schedule: list[StepUpEntry] | None = None
    amortization_schedule: list[AmortizationEntry] | None = None
    call_schedule: list[CallScheduleEntry] | None = None

    @field_validator("face_value", "coupon_rate", "spread", mode="before")
    @classmethod
    def _check_finite_floats(cls, v: object, info) -> float:
        return _check_finite(v, info.field_name)

    @field_validator("coupon_type", mode="before")
    @classmethod
    def _parse_coupon_type(cls, v: object) -> CouponType:
        if isinstance(v, CouponType):
            return v
        if isinstance(v, str):
            key = v.strip().lower()
            if key in _COUPON_TYPE_ALIASES:
                return _COUPON_TYPE_ALIASES[key]
        valid = ", ".join(c.value for c in CouponType)
        raise ValueError(f"Unsupported coupon_type '{v}'. Valid: {valid}")

    @field_validator("frequency", mode="before")
    @classmethod
    def _parse_frequency(cls, v: object) -> int:
        if isinstance(v, str):
            key = v.strip().lower()
            if key in _FREQUENCY_ALIASES:
                return _FREQUENCY_ALIASES[key]
        if isinstance(v, bool):
            raise ValueError("frequency cannot be a boolean")
        val = int(v)
        if val not in (0, 1, 2, 4, 12):
            raise ValueError(f"frequency must be one of 0, 1, 2, 4, 12; got {val}")
        return val

    @field_validator("day_count", mode="before")
    @classmethod
    def _parse_day_count(cls, v: object) -> DayCountConvention:
        if isinstance(v, (str, DayCountConvention)):
            return parse_day_count(v)
        raise ValueError(f"Invalid day_count: {v}")

    @field_validator("business_day_convention", mode="before")
    @classmethod
    def _parse_bdc(cls, v: object) -> BusinessDayConvention:
        if isinstance(v, (str, BusinessDayConvention)):
            return parse_business_day_convention(v)
        raise ValueError(f"Invalid business_day_convention: {v}")

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> BondTermSheet:
        if self.maturity_date <= self.issue_date:
            raise ValueError(
                f"maturity_date ({self.maturity_date}) must be strictly after issue_date ({self.issue_date})"
            )

        if self.coupon_type == CouponType.ZERO:
            if self.coupon_rate != 0.0:
                raise ValueError("Zero-coupon bond must have coupon_rate == 0.0")
        else:
            if self.frequency not in (1, 2, 4, 12):
                raise ValueError(
                    f"Coupon-bearing bond ({self.coupon_type.value}) requires frequency in {{1, 2, 4, 12}}, got {self.frequency}"
                )

        if self.first_coupon_date is not None:
            if not (self.issue_date < self.first_coupon_date <= self.maturity_date):
                raise ValueError("first_coupon_date must lie in (issue_date, maturity_date]")

        if self.penultimate_coupon_date is not None:
            if not (self.issue_date <= self.penultimate_coupon_date < self.maturity_date):
                raise ValueError("penultimate_coupon_date must lie in [issue_date, maturity_date)")

        if self.first_coupon_date and self.penultimate_coupon_date:
            if self.first_coupon_date > self.penultimate_coupon_date:
                raise ValueError("first_coupon_date cannot be after penultimate_coupon_date")

        if self.step_up_schedule is not None:
            self.step_up_schedule = sorted(self.step_up_schedule, key=lambda x: x.effective_date)
        elif self.coupon_type == CouponType.STEP_UP:
            raise ValueError("step_up bond requires a non-empty step_up_schedule")

        if self.amortization_schedule is not None:
            self.amortization_schedule = sorted(self.amortization_schedule, key=lambda x: x.date)
            total_pct = sum(item.principal_pct for item in self.amortization_schedule)
            if total_pct > 1.0 + 1e-9:
                raise ValueError(
                    f"Total amortization principal_pct ({total_pct:.6f}) cannot exceed 1.0"
                )
            for item in self.amortization_schedule:
                if not (self.issue_date < item.date <= self.maturity_date):
                    raise ValueError(
                        f"Amortization date {item.date} must be in (issue_date, maturity_date]"
                    )

        if self.call_schedule is not None:
            if len(self.call_schedule) == 0:
                self.call_schedule = None
            else:
                self.call_schedule = sorted(self.call_schedule, key=lambda x: x.call_date)
                for item in self.call_schedule:
                    if not (self.issue_date < item.call_date <= self.maturity_date):
                        raise ValueError(
                            f"Call date {item.call_date} must be in (issue_date, maturity_date]"
                        )

        if self.coupon_type == CouponType.CALLABLE and not self.call_schedule:
            raise ValueError("callable bond requires a non-empty call_schedule")

        return self


class CashFlow(BaseModel):
    """Single scheduled cash-flow period."""

    model_config = ConfigDict(extra="forbid")

    period_index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    ref_start: date
    ref_end: date
    year_fraction: float
    notional: float
    coupon_rate: float
    coupon_amount: float
    principal_amount: float
    total_amount: float
    is_stub: bool = False
    kind: Literal["coupon", "principal", "coupon_and_principal", "zero_redemption", "call"] = (
        "coupon"
    )
