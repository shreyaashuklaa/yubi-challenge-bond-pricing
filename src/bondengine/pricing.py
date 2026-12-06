"""Deterministic Decimal bond pricing, yield solver, and analytic risk measures.

Conventions documented in this module:
1. Yield convention: street convention, annualized yield compounded at the term-sheet
   coupon frequency `f` (for zero-coupon bonds, uses `bond.frequency` if > 0 else 1).
2. Price quoting: clean price, dirty price, accrued interest, and DV01 are all
   quoted per 100 of face value. Accrued interest is computed to `settlement_date`
   (`valuation_date` advanced by `settlement_days` business days).
3. Odd first/last periods: uses the standard fractional-period formula. The first
   period exponent is `w = dcf(settle, acc_end) / dcf(ref_start, ref_end)` (remaining
   fraction of the notional coupon period), and each subsequent period adds
   `dcf(acc_start, acc_end) / dcf(ref_start, ref_end)` (exactly 1 for regular periods).
   QuantLib's FixedRateBond differs by discounting to business-day-adjusted payment
   dates and using `f * yearFraction(settle, cf_date)` directly on ACT/365, ACT/360,
   and ACT/ACT ISDA schedules.
4. Yield solver: safeguarded Newton-Raphson with bisection fallback when the Newton
   step exits the bracket or stalls. Default bracket is `(-0.90, 5.0)` (-90% to
   +500%), tolerance is 1e-12 on yield, and max iterations is 100, supporting negative
   yields, near-zero yields, and deep discounts.
5. Risk measures: Macaulay duration (years), Modified duration = Macaulay / (1 + y/f),
   convexity (years^2), and analytic DV01 (price sensitivity per 1 bp = 0.0001 per 100 face).
6. Callable bonds: price-to-worst across maturity and all future call dates
   (`call_date > settlement_date`), returning the workout date that yields the lowest price
   (or lowest yield when solving from price).
7. Decimal precision & rounding rule: all internal pricing, discounting, and solver
   arithmetic executes in a 34-digit Decimal context (`ROUND_HALF_EVEN`). Reported
   values are rounded to 12 decimal places (`1e-12`, `ROUND_HALF_EVEN`), with
   `clean_price = dirty_price - accrued_interest` so `dirty == clean + accrued` exactly.
8. Matured / settling-on-maturity bonds: raises ValueError if `valuation_date` or
   `settlement_date` is after `maturity_date`. When `settlement_date == maturity_date`,
   returns par redemption with zero accrued, duration, convexity, and DV01 without
   division by zero (solving yield at maturity raises ValueError as price is yield-invariant).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN, localcontext

from bondengine.calendar import HolidayCalendar, load_calendar
from bondengine.daycount import year_fraction_decimal
from bondengine.models import BondTermSheet, CashFlow, CouponType, RateCurve
from bondengine.schedule import (
    compute_settlement_date,
    generate_schedule,
    truncate_schedule_to_call,
)

_WORK_PREC = 34
_QUANT = Decimal("1e-12")
_ONE = Decimal("1")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_BP = Decimal("0.0001")


def _q(val: Decimal) -> Decimal:
    return val.quantize(_QUANT, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True)
class DiscountedCashFlow:
    """Single future cash flow with its fractional-period exponent and PV per 100 face."""

    accrual_start: date
    accrual_end: date
    payment_date: date
    period_exponent: Decimal
    time_years: Decimal
    cash_flow_per_100: Decimal
    present_value_per_100: Decimal


@dataclass(frozen=True)
class BondPriceResult:
    """Full Decimal pricing and risk output per 100 of face value."""

    valuation_date: date
    settlement_date: date
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    ytm: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    workout_date: date
    is_called: bool
    price_to_maturity_clean: Decimal
    discounted_cash_flows: tuple[DiscountedCashFlow, ...]


@dataclass(frozen=True)
class YieldSolveResult:
    """Result from solving yield to maturity (or yield to worst for callable bonds)."""

    ytm: Decimal
    iterations: int
    residual: Decimal
    method: str
    workout_date: date
    is_called: bool
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal


@dataclass(frozen=True)
class _ScheduleTerm:
    accrual_start: date
    accrual_end: date
    payment_date: date
    period_exponent: Decimal
    time_years: Decimal
    cash_flow_per_100: Decimal


def _compounding_frequency(bond: BondTermSheet) -> int:
    if bond.coupon_type == CouponType.ZERO:
        return bond.frequency if bond.frequency > 0 else 1
    return bond.frequency


def _validate_and_settle(
    bond: BondTermSheet,
    valuation_date: date,
    calendar: HolidayCalendar,
) -> date:
    if valuation_date > bond.maturity_date:
        raise ValueError(
            f"Bond '{bond.id}' already matured on {bond.maturity_date.isoformat()} "
            f"(valuation_date={valuation_date.isoformat()})"
        )
    settle = compute_settlement_date(valuation_date, bond, calendar)
    if settle > bond.maturity_date:
        raise ValueError(
            f"Bond '{bond.id}' matures on {bond.maturity_date.isoformat()}, "
            f"before settlement_date {settle.isoformat()}"
        )
    return settle


def _exact_cash_flow_per_100(
    cf: CashFlow,
    bond: BondTermSheet,
    scale_to_100: Decimal,
) -> Decimal:
    """Compute exact Decimal cash flow per 100 face using Decimal day-count fraction."""
    notional_100 = Decimal(str(cf.notional)) * scale_to_100
    principal_100 = Decimal(str(cf.principal_amount)) * scale_to_100
    if bond.coupon_type == CouponType.ZERO or cf.coupon_rate == 0.0:
        return principal_100
    dcf = year_fraction_decimal(
        cf.accrual_start,
        cf.accrual_end,
        bond.day_count,
        ref_start=cf.ref_start,
        ref_end=cf.ref_end,
        frequency=bond.frequency,
    )
    coupon_100 = notional_100 * Decimal(str(cf.coupon_rate)) * dcf
    return coupon_100 + principal_100


def _compute_accrued_decimal(
    bond: BondTermSheet,
    schedule: list[CashFlow],
    settle: date,
    scale_to_100: Decimal,
) -> Decimal:
    """Compute accrued interest per 100 face up to settlement_date."""
    if bond.coupon_type == CouponType.ZERO:
        return _ZERO
    if settle <= bond.issue_date or settle >= bond.maturity_date:
        return _ZERO

    for cf in schedule:
        if cf.accrual_start <= settle < cf.accrual_end:
            if settle == cf.accrual_start:
                return _ZERO
            dcf = year_fraction_decimal(
                cf.accrual_start,
                settle,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            notional_100 = Decimal(str(cf.notional)) * scale_to_100
            return notional_100 * Decimal(str(cf.coupon_rate)) * dcf
    return _ZERO


def _build_discount_terms(
    bond: BondTermSheet,
    schedule: list[CashFlow],
    settle: date,
    freq: int,
    scale_to_100: Decimal,
) -> list[_ScheduleTerm]:
    """Build fractional-period exponents and Decimal cash flows for cf.accrual_end > settle."""
    future = [cf for cf in schedule if cf.accrual_end > settle]
    if not future:
        return []

    freq_dec = Decimal(freq)
    terms: list[_ScheduleTerm] = []

    if bond.coupon_type == CouponType.ZERO and len(future) == 1:
        cf = future[0]
        dcf_to_end = year_fraction_decimal(settle, cf.accrual_end, bond.day_count)
        exp = freq_dec * dcf_to_end
        amt = _exact_cash_flow_per_100(cf, bond, scale_to_100)
        terms.append(
            _ScheduleTerm(
                accrual_start=cf.accrual_start,
                accrual_end=cf.accrual_end,
                payment_date=cf.payment_date,
                period_exponent=exp,
                time_years=dcf_to_end,
                cash_flow_per_100=amt,
            )
        )
        return terms

    cf0 = future[0]
    rem_dcf = year_fraction_decimal(
        settle,
        cf0.accrual_end,
        bond.day_count,
        ref_start=cf0.ref_start,
        ref_end=cf0.ref_end,
        frequency=bond.frequency,
    )
    ref_dcf = year_fraction_decimal(
        cf0.ref_start,
        cf0.ref_end,
        bond.day_count,
        ref_start=cf0.ref_start,
        ref_end=cf0.ref_end,
        frequency=bond.frequency,
    )
    w = rem_dcf / ref_dcf

    running_exp = w
    terms.append(
        _ScheduleTerm(
            accrual_start=cf0.accrual_start,
            accrual_end=cf0.accrual_end,
            payment_date=cf0.payment_date,
            period_exponent=running_exp,
            time_years=running_exp / freq_dec,
            cash_flow_per_100=_exact_cash_flow_per_100(cf0, bond, scale_to_100),
        )
    )

    for cf in future[1:]:
        if cf.accrual_start == cf.ref_start and cf.accrual_end == cf.ref_end:
            delta = _ONE
        else:
            period_dcf = year_fraction_decimal(
                cf.accrual_start,
                cf.accrual_end,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            ref_dcf = year_fraction_decimal(
                cf.ref_start,
                cf.ref_end,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            delta = period_dcf / ref_dcf
        running_exp += delta
        terms.append(
            _ScheduleTerm(
                accrual_start=cf.accrual_start,
                accrual_end=cf.accrual_end,
                payment_date=cf.payment_date,
                period_exponent=running_exp,
                time_years=running_exp / freq_dec,
                cash_flow_per_100=_exact_cash_flow_per_100(cf, bond, scale_to_100),
            )
        )

    return terms


def _evaluate_terms_at_yield(
    terms: list[_ScheduleTerm],
    ytm: Decimal,
    freq: int,
) -> tuple[Decimal, Decimal, Decimal, Decimal, tuple[DiscountedCashFlow, ...]]:
    """Return (dirty_price, dP/dy, mac_num, conv_num, discounted_cfs) inside active Decimal context."""
    freq_dec = Decimal(freq)
    base = _ONE + ytm / freq_dec
    if base <= _ZERO:
        raise ValueError(
            f"Yield {ytm} is outside valid domain (1 + y/f = {base} <= 0 for frequency={freq})"
        )

    dirty = _ZERO
    dp_dy = _ZERO
    mac_num = _ZERO
    conv_num = _ZERO
    dcfs: list[DiscountedCashFlow] = []

    for term in terms:
        exp = term.period_exponent
        df = base ** (-exp)
        pv = term.cash_flow_per_100 * df
        dirty += pv
        mac_num += term.time_years * pv
        dp_dy -= (term.time_years / base) * pv
        conv_num += term.time_years * (term.time_years + _ONE / freq_dec) * pv
        dcfs.append(
            DiscountedCashFlow(
                accrual_start=term.accrual_start,
                accrual_end=term.accrual_end,
                payment_date=term.payment_date,
                period_exponent=exp,
                time_years=term.time_years,
                cash_flow_per_100=term.cash_flow_per_100,
                present_value_per_100=pv,
            )
        )

    return dirty, dp_dy, mac_num, conv_num, tuple(dcfs)


def _price_single_schedule(
    bond: BondTermSheet,
    schedule: list[CashFlow],
    ytm: Decimal,
    valuation_date: date,
    settle: date,
    workout_date: date,
    is_called: bool,
    accrued_raw: Decimal,
    scale_to_100: Decimal,
    price_to_maturity_clean: Decimal | None = None,
) -> BondPriceResult:
    freq = _compounding_frequency(bond)
    if settle == workout_date:
        # Settling directly on maturity/redemption date: zero remaining time, no div-by-zero.
        redemption_100 = Decimal(str(schedule[-1].principal_amount)) * scale_to_100
        dirty_q = _q(redemption_100)
        accrued_q = _ZERO
        clean_q = dirty_q
        return BondPriceResult(
            valuation_date=valuation_date,
            settlement_date=settle,
            clean_price=clean_q,
            dirty_price=dirty_q,
            accrued_interest=accrued_q,
            ytm=_q(ytm),
            macaulay_duration=_ZERO,
            modified_duration=_ZERO,
            convexity=_ZERO,
            dv01=_ZERO,
            workout_date=workout_date,
            is_called=is_called,
            price_to_maturity_clean=price_to_maturity_clean if price_to_maturity_clean is not None else clean_q,
            discounted_cash_flows=(),
        )

    terms = _build_discount_terms(bond, schedule, settle, freq, scale_to_100)
    dirty_raw, dp_dy_raw, mac_num, conv_num, dcfs = _evaluate_terms_at_yield(terms, ytm, freq)

    freq_dec = Decimal(freq)
    base = _ONE + ytm / freq_dec

    if dirty_raw == _ZERO:
        mac_dur = _ZERO
        mod_dur = _ZERO
        conv = _ZERO
    else:
        mac_dur = mac_num / dirty_raw
        mod_dur = mac_dur / base
        conv = conv_num / (dirty_raw * base * base)

    dv01 = -dp_dy_raw * _BP

    dirty_q = _q(dirty_raw)
    accrued_q = _q(accrued_raw)
    clean_q = dirty_q - accrued_q

    rounded_dcfs = tuple(
        DiscountedCashFlow(
            accrual_start=d.accrual_start,
            accrual_end=d.accrual_end,
            payment_date=d.payment_date,
            period_exponent=_q(d.period_exponent),
            time_years=_q(d.time_years),
            cash_flow_per_100=_q(d.cash_flow_per_100),
            present_value_per_100=_q(d.present_value_per_100),
        )
        for d in dcfs
    )

    return BondPriceResult(
        valuation_date=valuation_date,
        settlement_date=settle,
        clean_price=clean_q,
        dirty_price=dirty_q,
        accrued_interest=accrued_q,
        ytm=_q(ytm),
        macaulay_duration=_q(mac_dur),
        modified_duration=_q(mod_dur),
        convexity=_q(conv),
        dv01=_q(dv01),
        workout_date=workout_date,
        is_called=is_called,
        price_to_maturity_clean=price_to_maturity_clean if price_to_maturity_clean is not None else clean_q,
        discounted_cash_flows=rounded_dcfs,
    )


def accrued_interest(
    bond: BondTermSheet,
    valuation_date: date,
    *,
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> Decimal:
    """Compute accrued interest per 100 face value up to settlement_date."""
    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    schedule = generate_schedule(
        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
    )
    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN
        scale = _HUNDRED / Decimal(str(bond.face_value))
        return _q(_compute_accrued_decimal(bond, schedule, settle, scale))


def price_bond(
    bond: BondTermSheet,
    ytm: float | Decimal,
    valuation_date: date,
    *,
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> BondPriceResult:
    """Price a bond (to worst for callable bonds) and compute risk measures in Decimal."""
    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    schedule = generate_schedule(
        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
    )

    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN
        ytm_dec = ytm if isinstance(ytm, Decimal) else Decimal(str(ytm))
        scale = _HUNDRED / Decimal(str(bond.face_value))
        accrued_raw = _compute_accrued_decimal(bond, schedule, settle, scale)

        mat_res = _price_single_schedule(
            bond=bond,
            schedule=schedule,
            ytm=ytm_dec,
            valuation_date=valuation_date,
            settle=settle,
            workout_date=bond.maturity_date,
            is_called=False,
            accrued_raw=accrued_raw,
            scale_to_100=scale,
        )

        if not bond.call_schedule or settle == bond.maturity_date:
            return mat_res

        worst = mat_res
        for call_entry in bond.call_schedule:
            if call_entry.call_date <= settle:
                continue
            call_sched = truncate_schedule_to_call(
                schedule, bond, call_entry.call_date, call_entry.call_price, calendar=cal
            )
            call_res = _price_single_schedule(
                bond=bond,
                schedule=call_sched,
                ytm=ytm_dec,
                valuation_date=valuation_date,
                settle=settle,
                workout_date=call_entry.call_date,
                is_called=True,
                accrued_raw=accrued_raw,
                scale_to_100=scale,
                price_to_maturity_clean=mat_res.clean_price,
            )
            if call_res.clean_price < worst.clean_price:
                worst = call_res

        return worst


def compute_risk(
    bond: BondTermSheet,
    ytm: float | Decimal,
    valuation_date: date,
    *,
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> BondPriceResult:
    """Compute price and analytic risk measures (duration, convexity, DV01)."""
    return price_bond(bond, ytm, valuation_date, rate_curve=rate_curve, calendar=calendar)


def solve_decreasing_root(
    eval_fn: object,
    target: Decimal,
    initial_guess: Decimal,
    lo: Decimal,
    hi: Decimal,
    tol: Decimal,
    max_iter: int,
    label: str = "yield",
) -> tuple[Decimal, int, Decimal, str]:
    """Safeguarded Newton-Raphson with bisection fallback for a strictly decreasing f(x)."""
    p_lo, _ = eval_fn(lo)  # type: ignore[operator]
    p_hi, _ = eval_fn(hi)  # type: ignore[operator]
    g_lo = p_lo - target
    g_hi = p_hi - target

    if g_lo == _ZERO:
        return lo, 0, _ZERO, "bracket_endpoint"
    if g_hi == _ZERO:
        return hi, 0, _ZERO, "bracket_endpoint"

    if g_lo * g_hi > _ZERO:
        raise ValueError(
            f"No {label} solution in bracket [{lo}, {hi}]: target dirty price "
            f"{float(target):.6f} lies outside [{float(p_hi):.6f}, {float(p_lo):.6f}]"
        )

    a, b = lo, hi
    margin = (b - a) * Decimal("0.01")
    x = initial_guess
    if not (a < x < b) or x <= a + margin or x >= b - margin:
        x = (a + b) / Decimal("2")

    used_bisection = False
    old_step = b - a

    for iteration in range(1, max_iter + 1):
        val, deriv = eval_fn(x)  # type: ignore[operator]
        diff = val - target

        if diff > _ZERO:
            a = x
        elif diff < _ZERO:
            b = x
        else:
            return x, iteration, _ZERO, ("hybrid_bisection" if used_bisection else "newton_raphson")

        use_nr = False
        x_nr = x
        if deriv != _ZERO:
            step = diff / deriv
            x_nr = x - step
            if a < x_nr < b and abs(Decimal("2") * diff) <= abs(old_step * deriv):
                use_nr = True

        if use_nr:
            step_size = abs(x_nr - x)
            old_step = step_size
            x = x_nr
            if step_size <= tol:
                final_val, _ = eval_fn(x)  # type: ignore[operator]
                method = "hybrid_bisection" if used_bisection else "newton_raphson"
                return x, iteration, final_val - target, method
        else:
            used_bisection = True
            mid = (a + b) / Decimal("2")
            old_step = b - a
            x = mid
            if (b - a) / Decimal("2") <= tol:
                final_val, _ = eval_fn(x)  # type: ignore[operator]
                return x, iteration, final_val - target, "hybrid_bisection"

    raise ValueError(
        f"{label.capitalize()} solver failed to converge within {max_iter} iterations "
        f"(last bracket=[{a}, {b}])"
    )


def _solve_yield_on_terms(
    terms: list[_ScheduleTerm],
    target_dirty: Decimal,
    freq: int,
    coupon_rate: Decimal,
    is_zero: bool,
    lo: Decimal,
    hi: Decimal,
    tol: Decimal,
    max_iter: int,
) -> tuple[Decimal, int, Decimal, str]:
    """Safeguarded Newton-Raphson with bisection fallback on a strictly decreasing price(y)."""
    freq_dec = Decimal(freq)
    if _ONE + lo / freq_dec <= _ZERO:
        raise ValueError(
            f"Lower bracket {lo} violates 1 + y/f > 0 for frequency={freq}"
        )

    t_total = terms[-1].time_years
    if is_zero and len(terms) == 1 and target_dirty > _ZERO and t_total > _ZERO:
        cf_amt = terms[0].cash_flow_per_100
        ratio = cf_amt / target_dirty
        guess = freq_dec * ((ratio ** (_ONE / (freq_dec * t_total))) - _ONE)
    else:
        approx_years = max(t_total, Decimal("0.25"))
        avg_price = (_HUNDRED + target_dirty) / Decimal("2")
        if avg_price > _ZERO:
            guess = (coupon_rate * _HUNDRED + (_HUNDRED - target_dirty) / approx_years) / avg_price
        else:
            guess = (lo + hi) / Decimal("2")

    def eval_fn(y: Decimal) -> tuple[Decimal, Decimal]:
        val, deriv, _, _, _ = _evaluate_terms_at_yield(terms, y, freq)
        return val, deriv

    return solve_decreasing_root(
        eval_fn=eval_fn,
        target=target_dirty,
        initial_guess=guess,
        lo=lo,
        hi=hi,
        tol=tol,
        max_iter=max_iter,
        label="yield",
    )


def solve_yield(
    bond: BondTermSheet,
    price: float | Decimal,
    valuation_date: date,
    *,
    price_type: str = "clean",
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
    bracket: tuple[float, float] = (-0.90, 5.0),
    tol: float | Decimal = Decimal("1e-12"),
    max_iter: int = 100,
) -> YieldSolveResult:
    """Solve yield to maturity (or yield to worst for callable bonds) from clean or dirty price.

    Uses safeguarded Newton-Raphson with bisection fallback inside `bracket`
    (default `(-0.90, 5.0)`, i.e. -90% to +500% annualized yield). For callable
    bonds, dominated call dates whose call yield exceeds the upper bracket are
    skipped when maturity has a valid solution; raises ValueError if no solution
    exists inside the bracket or if settlement_date equals maturity_date.
    """
    if price_type not in ("clean", "dirty"):
        raise ValueError(f"price_type must be 'clean' or 'dirty', got {price_type!r}")

    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    if settle == bond.maturity_date:
        raise ValueError(
            f"Cannot solve yield for bond '{bond.id}' when settlement_date ({settle}) "
            f"equals maturity_date ({bond.maturity_date})"
        )

    schedule = generate_schedule(
        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
    )
    freq = _compounding_frequency(bond)

    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN

        price_dec = price if isinstance(price, Decimal) else Decimal(str(price))
        if not price_dec.is_finite():
            raise ValueError(f"price must be finite, got {price}")

        lo = Decimal(str(bracket[0]))
        hi = Decimal(str(bracket[1]))
        if lo >= hi:
            raise ValueError(f"Invalid yield bracket [{lo}, {hi}]: lower must be < upper")

        tol_dec = tol if isinstance(tol, Decimal) else Decimal(str(tol))
        scale = _HUNDRED / Decimal(str(bond.face_value))
        accrued_raw = _compute_accrued_decimal(bond, schedule, settle, scale)
        target_dirty = price_dec + accrued_raw if price_type == "clean" else price_dec
        coupon_dec = Decimal(str(bond.coupon_rate))
        is_zero = bond.coupon_type == CouponType.ZERO

        candidates: list[tuple[date, bool, list[CashFlow]]] = [
            (bond.maturity_date, False, schedule)
        ]
        if bond.call_schedule:
            for call_entry in bond.call_schedule:
                if call_entry.call_date > settle:
                    call_sched = truncate_schedule_to_call(
                        schedule, bond, call_entry.call_date, call_entry.call_price, calendar=cal
                    )
                    candidates.append((call_entry.call_date, True, call_sched))

        best_res: YieldSolveResult | None = None
        for workout_date, is_called, cand_sched in candidates:
            terms = _build_discount_terms(bond, cand_sched, settle, freq, scale)
            try:
                ytm_raw, iters, resid, method = _solve_yield_on_terms(
                    terms=terms,
                    target_dirty=target_dirty,
                    freq=freq,
                    coupon_rate=coupon_dec,
                    is_zero=is_zero,
                    lo=lo,
                    hi=hi,
                    tol=tol_dec,
                    max_iter=max_iter,
                )
            except ValueError:
                # For a call date whose yield exceeds the upper bracket (deeply out-of-the-money call),
                # skip it only if maturity itself is solvable.
                if is_called and best_res is not None:
                    p_hi, _, _, _, _ = _evaluate_terms_at_yield(terms, hi, freq)
                    if target_dirty < p_hi:
                        continue
                raise
            dirty_q = _q(target_dirty)
            accrued_q = _q(accrued_raw)
            clean_q = dirty_q - accrued_q
            cand_res = YieldSolveResult(
                ytm=_q(ytm_raw),
                iterations=iters,
                residual=resid,
                method=method,
                workout_date=workout_date,
                is_called=is_called,
                dirty_price=dirty_q,
                clean_price=clean_q,
                accrued_interest=accrued_q,
            )
            if best_res is None or cand_res.ytm < best_res.ytm:
                best_res = cand_res

        assert best_res is not None
        return best_res
