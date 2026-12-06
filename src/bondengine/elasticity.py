"""Price elasticity of demand modeling and issuer raise-vs-yield trade-off analysis.

Model assumptions (applies to both demand specifications):
1. Stationarity & exogeneity: observed (price, volume) pairs come from a stable
   demand regime with prices exogenous to unobserved demand shocks (no simultaneity
   bias).
2. Homogeneous instrument: all volume observations apply to the same bond structure
   and face value (`bond.face_value`).
3. Parametric form & error distribution:
   - Constant-elasticity model (`Q(P) = Q0 * (P / P0)^(-e)`): log-linear regression
     `log(Q) = log(Q0) - e * log(P / P0) + eps` assumes i.i.d. normal log-errors
     `eps ~ N(0, sigma^2)` so OLS slope inference follows a Student-t distribution
     with `n - 2` degrees of freedom.
   - Linear model (`Q(P) = a - b * P`): OLS assumes i.i.d. homoscedastic normal errors
     `eps ~ N(0, sigma^2)` with `n - 2` degrees of freedom.
4. Positive domain: prices and observed volumes are strictly positive (`P > 0, Q > 0`),
   consistent with log-transform validity and economic bond demand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal, Sequence

import numpy as np

from bondengine.calendar import HolidayCalendar
from bondengine.models import BondTermSheet, RateCurve
from bondengine.pricing import price_bond, solve_yield


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction evaluation for regularized incomplete beta I_x(a, b)."""
    max_iter = 200
    eps = 3.0e-15
    fpmin = 1.0e-300

    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d

    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) for 0 <= x <= 1."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_critical_95(df: int) -> float:
    """Two-sided 95% Student-t critical value t_{0.975, df} for df >= 1."""
    if df < 1:
        raise ValueError(f"Degrees of freedom must be >= 1, got {df}")
    if df == 1:
        return math.tan(math.pi * 0.475)
    if df == 2:
        return math.sqrt(2.0 * (0.95 ** 2) / (1.0 - 0.95 ** 2))

    # Solve P(T <= t) = 0.975 <=> I_{df/(df + t^2)}(df/2, 0.5) = 0.05 via bisection.
    lo, hi = 1.5, 20.0
    a = 0.5 * df
    b = 0.5
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        x = df / (df + mid * mid)
        two_tail_p = _betainc(a, b, x)
        if two_tail_p > 0.05:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-13:
            break
    return 0.5 * (lo + hi)


def _validate_observations(
    prices: Sequence[float],
    volumes: Sequence[float],
) -> tuple[np.ndarray, np.ndarray]:
    if len(prices) != len(volumes):
        raise ValueError(
            f"Mismatched input lengths: prices has {len(prices)} items, "
            f"volumes has {len(volumes)} items"
        )
    if len(prices) < 3:
        raise ValueError(
            f"At least 3 (price, volume) observations are required for regression with "
            f"confidence intervals, got {len(prices)}"
        )

    p_arr = np.asarray(prices, dtype=np.float64)
    q_arr = np.asarray(volumes, dtype=np.float64)

    if not np.all(np.isfinite(p_arr)) or not np.all(np.isfinite(q_arr)):
        raise ValueError("prices and volumes must contain only finite numbers (no NaN or inf)")
    if np.any(p_arr <= 0.0):
        raise ValueError("All prices must be strictly positive (> 0)")
    if np.any(q_arr <= 0.0):
        raise ValueError("All volumes must be strictly positive (> 0)")
    if np.ptp(p_arr) == 0.0:
        raise ValueError("All prices are identical; demand slope cannot be identified")

    return p_arr, q_arr


@dataclass(frozen=True)
class ConstantElasticityModel:
    """Fitted constant-elasticity demand model Q(P) = Q0 * (P / P0)^(-e)."""

    model_type: Literal["constant_elasticity"]
    q0: float
    p0: float
    elasticity: float
    std_error: float
    ci_lower: float
    ci_upper: float
    r_squared: float
    n: int

    def predict(self, price: float) -> float:
        """Predict demand volume Q(P) at price > 0."""
        if not math.isfinite(price) or price <= 0.0:
            raise ValueError(f"price must be finite and > 0, got {price}")
        return self.q0 * ((price / self.p0) ** (-self.elasticity))


@dataclass(frozen=True)
class LinearDemandModel:
    """Fitted linear demand model Q(P) = a - b * P."""

    model_type: Literal["linear"]
    a: float
    b: float
    se_a: float
    se_b: float
    r_squared: float
    n: int

    def predict(self, price: float) -> float:
        """Predict demand volume Q(P) = a - b * P."""
        if not math.isfinite(price) or price <= 0.0:
            raise ValueError(f"price must be finite and > 0, got {price}")
        return self.a - self.b * price


DemandModel = ConstantElasticityModel | LinearDemandModel


@dataclass(frozen=True)
class ProceedsOptimumResult:
    """Result of proceeds maximization over a demand model."""

    model_type: str
    optimal_price: float
    expected_volume: float
    max_proceeds_per_100: float
    is_interior: bool
    is_flat: bool
    note: str


@dataclass(frozen=True)
class TradeoffPoint:
    """Single point on the issuer (target_raise -> price -> yield) trade-off curve."""

    target_raise: float
    reachable: bool
    price: float | None
    expected_volume: float | None
    ytm: float | None
    message: str


def fit_constant_elasticity(
    prices: Sequence[float],
    volumes: Sequence[float],
    *,
    p0: float | None = None,
) -> ConstantElasticityModel:
    """Fit Q(P) = Q0 * (P / P0)^(-e) via OLS on log(Q) = log(Q0) - e * log(P / P0)."""
    p_arr, q_arr = _validate_observations(prices, volumes)
    if p0 is None:
        ref_p0 = float(np.exp(np.mean(np.log(p_arr))))
    else:
        if not math.isfinite(p0) or p0 <= 0.0:
            raise ValueError(f"Reference price p0 must be finite and > 0, got {p0}")
        ref_p0 = float(p0)

    x = np.log(p_arr / ref_p0)
    y = np.log(q_arr)

    x_mean = float(np.mean(x))
    y_mean = float(np.mean(y))
    dx = x - x_mean
    dy = y - y_mean
    sxx = float(np.dot(dx, dx))
    if sxx <= 0.0:
        raise ValueError("All log prices are identical; elasticity cannot be identified")

    slope = float(np.dot(dx, dy)) / sxx
    intercept = y_mean - slope * x_mean
    e_hat = -slope
    q0_hat = math.exp(intercept)

    resid = y - (intercept + slope * x)
    ssr = float(np.dot(resid, resid))
    sst = float(np.dot(dy, dy))
    n = len(p_arr)
    s2 = ssr / (n - 2)
    se_e = math.sqrt(max(0.0, s2 / sxx))
    t_crit = t_critical_95(n - 2)
    ci_lo = e_hat - t_crit * se_e
    ci_hi = e_hat + t_crit * se_e
    r2 = 1.0 if sst == 0.0 else 1.0 - ssr / sst

    return ConstantElasticityModel(
        model_type="constant_elasticity",
        q0=q0_hat,
        p0=ref_p0,
        elasticity=e_hat,
        std_error=se_e,
        ci_lower=ci_lo,
        ci_upper=ci_hi,
        r_squared=r2,
        n=n,
    )


def fit_linear_demand(
    prices: Sequence[float],
    volumes: Sequence[float],
) -> LinearDemandModel:
    """Fit Q(P) = a - b * P via OLS of Q on P."""
    p_arr, q_arr = _validate_observations(prices, volumes)
    p_mean = float(np.mean(p_arr))
    q_mean = float(np.mean(q_arr))
    dp = p_arr - p_mean
    dq = q_arr - q_mean
    sxx = float(np.dot(dp, dp))
    if sxx <= 0.0:
        raise ValueError("All prices are identical; linear slope cannot be identified")

    slope = float(np.dot(dp, dq)) / sxx
    a_hat = q_mean - slope * p_mean
    b_hat = -slope

    resid = q_arr - (a_hat + slope * p_arr)
    ssr = float(np.dot(resid, resid))
    sst = float(np.dot(dq, dq))
    n = len(p_arr)
    s2 = ssr / (n - 2)
    se_b = math.sqrt(max(0.0, s2 / sxx))
    se_a = math.sqrt(max(0.0, s2 * (1.0 / n + (p_mean * p_mean) / sxx)))
    r2 = 1.0 if sst == 0.0 else 1.0 - ssr / sst

    return LinearDemandModel(
        model_type="linear",
        a=a_hat,
        b=b_hat,
        se_a=se_a,
        se_b=se_b,
        r_squared=r2,
        n=n,
    )


def fit_demand_model(
    prices: Sequence[float],
    volumes: Sequence[float],
    *,
    model: Literal["constant_elasticity", "linear"] = "constant_elasticity",
    p0: float | None = None,
) -> DemandModel:
    """Fit a demand model selectable by name."""
    if model == "constant_elasticity":
        return fit_constant_elasticity(prices, volumes, p0=p0)
    if model == "linear":
        return fit_linear_demand(prices, volumes)
    raise ValueError(
        f"Unsupported demand model '{model}'. Valid: 'constant_elasticity', 'linear'"
    )


def point_elasticity(model: DemandModel, price: float) -> float:
    """Compute positive price elasticity magnitude -(dQ/dP)*(P/Q) at price."""
    if not math.isfinite(price) or price <= 0.0:
        raise ValueError(f"price must be finite and > 0, got {price}")
    if isinstance(model, ConstantElasticityModel):
        return model.elasticity
    q = model.predict(price)
    if q <= 0.0:
        raise ValueError(
            f"Linear model predicted non-positive volume ({q:.6f}) at price {price}"
        )
    return model.b * price / q


def arc_elasticity(model: DemandModel, p1: float, p2: float) -> float:
    """Compute midpoint arc elasticity magnitude between p1 and p2."""
    if not math.isfinite(p1) or not math.isfinite(p2) or p1 <= 0.0 or p2 <= 0.0:
        raise ValueError(f"p1 and p2 must be finite and > 0, got ({p1}, {p2})")
    if p1 == p2:
        raise ValueError("p1 and p2 must be distinct for arc elasticity")
    q1 = model.predict(p1)
    q2 = model.predict(p2)
    if q1 <= 0.0 or q2 <= 0.0:
        raise ValueError(f"Predicted volumes must be > 0 for arc elasticity, got ({q1}, {q2})")
    return -((q2 - q1) / (p2 - p1)) * ((p1 + p2) / (q1 + q2))


def optimal_proceeds_price(
    model: DemandModel,
    *,
    price_range: tuple[float, float] | None = None,
) -> ProceedsOptimumResult:
    """Find the price maximizing issuer proceeds Q(P) * P / 100."""
    if price_range is not None:
        p_min, p_max = float(price_range[0]), float(price_range[1])
        if not (math.isfinite(p_min) and math.isfinite(p_max)) or p_min <= 0.0 or p_min >= p_max:
            raise ValueError(f"Invalid price_range {price_range}: need 0 < p_min < p_max")
    else:
        p_min, p_max = 0.0, 0.0

    if isinstance(model, ConstantElasticityModel):
        if price_range is None:
            raise ValueError(
                "Constant-elasticity proceeds P * Q(P) are monotonic in P with no interior "
                "optimum; price_range=(p_min, p_max) is required"
            )
        e = model.elasticity
        if abs(e - 1.0) <= 1e-12:
            p_opt = 0.5 * (p_min + p_max)
            q_opt = model.predict(p_opt)
            return ProceedsOptimumResult(
                model_type=model.model_type,
                optimal_price=p_opt,
                expected_volume=q_opt,
                max_proceeds_per_100=q_opt * p_opt / 100.0,
                is_interior=False,
                is_flat=True,
                note="Unit elasticity (e == 1): proceeds P * Q(P) are constant across the price range.",
            )
        if e < 1.0:
            p_opt = p_max
            note = (
                f"Inelastic demand (e={e:.4f} < 1): proceeds strictly increase with price, "
                f"so optimum lies at upper boundary p_max={p_max:.4f}."
            )
        else:
            p_opt = p_min
            note = (
                f"Elastic demand (e={e:.4f} > 1): proceeds strictly decrease with price, "
                f"so optimum lies at lower boundary p_min={p_min:.4f}."
            )
        q_opt = model.predict(p_opt)
        return ProceedsOptimumResult(
            model_type=model.model_type,
            optimal_price=p_opt,
            expected_volume=q_opt,
            max_proceeds_per_100=q_opt * p_opt / 100.0,
            is_interior=False,
            is_flat=False,
            note=note,
        )

    # Linear model: Q(P) = a - b * P -> proceeds (aP - bP^2)/100
    if model.b <= 0.0 or model.a <= 0.0:
        if price_range is None:
            raise ValueError(
                f"Linear model (a={model.a:.4f}, b={model.b:.4f}) has no positive interior optimum"
            )
        cand = [p_min, p_max]
        best_p = max(cand, key=lambda p: model.predict(p) * p)
        best_q = model.predict(best_p)
        return ProceedsOptimumResult(
            model_type=model.model_type,
            optimal_price=best_p,
            expected_volume=best_q,
            max_proceeds_per_100=best_q * best_p / 100.0,
            is_interior=False,
            is_flat=False,
            note="Non-downward-sloping linear fit; optimum lies on boundary.",
        )

    p_star = model.a / (2.0 * model.b)
    if price_range is None:
        q_star = model.predict(p_star)
        return ProceedsOptimumResult(
            model_type=model.model_type,
            optimal_price=p_star,
            expected_volume=q_star,
            max_proceeds_per_100=q_star * p_star / 100.0,
            is_interior=True,
            is_flat=False,
            note="Analytic interior optimum P* = a / (2b).",
        )

    if p_min <= p_star <= p_max:
        q_star = model.predict(p_star)
        return ProceedsOptimumResult(
            model_type=model.model_type,
            optimal_price=p_star,
            expected_volume=q_star,
            max_proceeds_per_100=q_star * p_star / 100.0,
            is_interior=True,
            is_flat=False,
            note="Analytic interior optimum P* = a / (2b) lies inside price_range.",
        )

    best_p = p_min if p_star < p_min else p_max
    best_q = model.predict(best_p)
    return ProceedsOptimumResult(
        model_type=model.model_type,
        optimal_price=best_p,
        expected_volume=best_q,
        max_proceeds_per_100=best_q * best_p / 100.0,
        is_interior=False,
        is_flat=False,
        note=(
            f"Unconstrained optimum P*={p_star:.4f} falls outside [{p_min:.4f}, {p_max:.4f}]; "
            f"clamped to boundary {best_p:.4f}."
        ),
    )


def _solve_monotone_proceeds_price(
    model: DemandModel,
    face_value: float,
    target_raise: float,
    lo: float,
    hi: float,
    tol: float = 1e-9,
    max_iter: int = 100,
) -> float:
    """Safeguarded Newton-Raphson + bisection for Proceeds(P) = target_raise on [lo, hi]."""
    scale = face_value / 100.0

    def eval_fn(p: float) -> tuple[float, float]:
        q = model.predict(p)
        proceeds = q * p * scale
        if isinstance(model, ConstantElasticityModel):
            # d/dP [Q0 * P0^e * P^(1-e)] * scale = (1 - e) * Q(P) * scale
            deriv = (1.0 - model.elasticity) * q * scale
        else:
            # d/dP [(aP - bP^2) * scale] = (a - 2bP) * scale
            deriv = (model.a - 2.0 * model.b * p) * scale
        return proceeds, deriv

    f_lo, _ = eval_fn(lo)
    f_hi, _ = eval_fn(hi)
    g_lo = f_lo - target_raise
    g_hi = f_hi - target_raise

    if abs(g_lo) <= tol:
        return lo
    if abs(g_hi) <= tol:
        return hi
    if g_lo * g_hi > 0.0:
        raise ValueError("Target outside monotonic bracket")

    increasing = f_hi > f_lo
    a, b = lo, hi
    p = 0.5 * (a + b)
    old_step = b - a

    for _ in range(max_iter):
        val, deriv = eval_fn(p)
        diff = val - target_raise
        if abs(diff) <= tol:
            return p

        if (diff < 0.0 and increasing) or (diff > 0.0 and not increasing):
            a = p
        else:
            b = p

        use_nr = False
        p_nr = p
        if deriv != 0.0:
            p_nr = p - diff / deriv
            if a < p_nr < b and abs(2.0 * diff) <= abs(old_step * deriv):
                use_nr = True

        if use_nr:
            step = abs(p_nr - p)
            old_step = step
            p = p_nr
            if step <= tol:
                return p
        else:
            old_step = b - a
            p = 0.5 * (a + b)
            if 0.5 * (b - a) <= tol:
                return p

    return p


def issuer_tradeoff_curve(
    model: DemandModel,
    bond: BondTermSheet,
    valuation_date: date,
    target_raises: Sequence[float],
    *,
    price_range: tuple[float, float] = (20.0, 200.0),
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> list[TradeoffPoint]:
    """Compute (target_raise, price, ytm) over target_raises without raising on unreachable targets."""
    p_min, p_max = float(price_range[0]), float(price_range[1])
    if not (math.isfinite(p_min) and math.isfinite(p_max)) or p_min <= 0.0 or p_min >= p_max:
        raise ValueError(f"Invalid price_range {price_range}: need 0 < p_min < p_max")

    # Select monotonic branch on [search_lo, search_hi] where Proceeds(P) is monotonic
    # and higher price corresponds to lower borrowing yield.
    search_lo, search_hi = p_min, p_max
    if isinstance(model, LinearDemandModel) and model.b > 0.0:
        p_zero_q = model.a / model.b
        search_hi = min(p_max, p_zero_q * (1.0 - 1e-12))
        p_star = model.a / (2.0 * model.b)
        if p_min <= p_star < search_hi:
            # Prefer the higher-price (lower-yield) monotonic branch [p_star, search_hi]
            # where raising target proceeds monotonically lowers price and raises yield.
            search_lo = p_star

    scale = bond.face_value / 100.0
    if search_lo >= search_hi:
        max_raise = 0.0
        min_raise = 0.0
    else:
        p_at_lo = model.predict(search_lo) * search_lo * scale
        p_at_hi = model.predict(search_hi) * search_hi * scale
        min_raise = min(p_at_lo, p_at_hi)
        max_raise = max(p_at_lo, p_at_hi)

    points: list[TradeoffPoint] = []
    for raw_target in target_raises:
        target = float(raw_target)
        if not math.isfinite(target) or target <= 0.0:
            points.append(
                TradeoffPoint(
                    target_raise=target,
                    reachable=False,
                    price=None,
                    expected_volume=None,
                    ytm=None,
                    message=f"Target raise ({raw_target}) must be finite and > 0.",
                )
            )
            continue

        if isinstance(model, ConstantElasticityModel) and abs(model.elasticity - 1.0) <= 1e-12:
            const_raise = model.predict(search_lo) * search_lo * scale
            if abs(target - const_raise) > 1e-6:
                points.append(
                    TradeoffPoint(
                        target_raise=target,
                        reachable=False,
                        price=None,
                        expected_volume=None,
                        ytm=None,
                        message=(
                            f"Target raise {target:,.2f} is unreachable: unit-elastic demand "
                            f"(e=1) fixes proceeds at {const_raise:,.2f} across all prices."
                        ),
                    )
                )
                continue

        if search_lo >= search_hi or target < min_raise - 1e-9 or target > max_raise + 1e-9:
            points.append(
                TradeoffPoint(
                    target_raise=target,
                    reachable=False,
                    price=None,
                    expected_volume=None,
                    ytm=None,
                    message=(
                        f"Target raise {target:,.2f} is unreachable under fitted demand within "
                        f"price range [{search_lo:.2f}, {search_hi:.2f}] "
                        f"(achievable proceeds: [{min_raise:,.2f}, {max_raise:,.2f}])."
                    ),
                )
            )
            continue

        solved_p = _solve_monotone_proceeds_price(
            model, bond.face_value, target, search_lo, search_hi
        )
        vol = model.predict(solved_p)
        try:
            y_res = solve_yield(
                bond,
                solved_p,
                valuation_date,
                price_type="clean",
                rate_curve=rate_curve,
                calendar=calendar,
            )
            points.append(
                TradeoffPoint(
                    target_raise=target,
                    reachable=True,
                    price=solved_p,
                    expected_volume=vol,
                    ytm=float(y_res.ytm),
                    message="ok",
                )
            )
        except ValueError as exc:
            points.append(
                TradeoffPoint(
                    target_raise=target,
                    reachable=False,
                    price=solved_p,
                    expected_volume=vol,
                    ytm=None,
                    message=f"Price {solved_p:.4f} achieved target raise but yield solve failed: {exc}",
                )
            )

    return points
