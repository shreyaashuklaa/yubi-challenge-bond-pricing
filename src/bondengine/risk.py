"""Phase 4 risk analytics: effective duration/convexity, key-rate durations, and Z-spread.

Conventions documented in this module:
1. Effective duration & effective convexity: computed via central bump-and-reprice
   with parallel yield shifts +/- `bump_bps` (default 10 bps = 0.0010), re-evaluating
   price-to-worst on each shift so callable workout-date switches are captured.
2. Key-rate durations (KRDs): piecewise-linear tent bumps centered at `key_tenors`
   (default 0.5y, 1y, 2y, 3y, 5y, 7y, 10y, 20y, 30y), forming a partition of unity
   (flat left of first tenor, flat right of last tenor) so the sum of KRDs equals
   parallel effective duration. Supports flat-yield street mode (`rate_curve=None`)
   or zero-curve + Z-spread mode (`rate_curve` supplied).
3. Z-spread: constant parallel spread `s` over a continuously compounded `RateCurve`
   `z(t)` matching the target dirty price. Defaults to `compounding="continuous"`
   (`exp(-(z(t) + s) * t)` matching `RateCurve.discount_factor` and QuantLib
   `ql.Continuous`), with `compounding="periodic"` (`(1 + (z(t) + s)/f)^(-f*t)`)
   available optionally. For callable bonds, returns Z-spread-to-worst across
   maturity and future call dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from typing import Literal

from bondengine.calendar import HolidayCalendar, load_calendar
from bondengine.models import BondTermSheet, CashFlow, RateCurve
from bondengine.pricing import (
    _BP,
    _HUNDRED,
    _ONE,
    _WORK_PREC,
    _ZERO,
    _ScheduleTerm,
    _build_discount_terms,
    _compounding_frequency,
    _compute_accrued_decimal,
    _q,
    _validate_and_settle,
    price_bond,
    solve_decreasing_root,
)
from bondengine.schedule import generate_schedule, truncate_schedule_to_call

DEFAULT_KEY_RATE_TENORS: tuple[Decimal, ...] = (
    Decimal("0.5"),
    Decimal("1"),
    Decimal("2"),
    Decimal("3"),
    Decimal("5"),
    Decimal("7"),
    Decimal("10"),
    Decimal("20"),
    Decimal("30"),
)


@dataclass(frozen=True)
class EffectiveRiskResult:
    """Effective duration, effective convexity, and effective DV01 by bump-and-reprice."""

    valuation_date: date
    settlement_date: date
    bump_bps: Decimal
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    effective_duration: Decimal
    effective_convexity: Decimal
    effective_dv01: Decimal
    workout_date_base: date
    workout_date_up: date
    workout_date_down: date
    is_called_base: bool


@dataclass(frozen=True)
class KeyRateDurationEntry:
    """Single key-rate duration bucket."""

    tenor_years: Decimal
    duration: Decimal
    dv01: Decimal


@dataclass(frozen=True)
class KeyRateDurationResult:
    """Full key-rate duration profile and sum check."""

    valuation_date: date
    settlement_date: date
    bump_bps: Decimal
    base_dirty_price: Decimal
    entries: tuple[KeyRateDurationEntry, ...]
    total_duration: Decimal


@dataclass(frozen=True)
class ZSpreadPriceResult:
    """Bond price under a benchmark zero curve plus parallel Z-spread."""

    valuation_date: date
    settlement_date: date
    z_spread: Decimal
    compounding: Literal["continuous", "periodic"]
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    workout_date: date
    is_called: bool


@dataclass(frozen=True)
class ZSpreadResult:
    """Solved Z-spread (to worst for callable bonds) and solver diagnostics."""

    z_spread: Decimal
    z_spread_bps: Decimal
    compounding: Literal["continuous", "periodic"]
    iterations: int
    residual: Decimal
    method: str
    workout_date: date
    is_called: bool
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal


def _zero_rate_decimal(curve: RateCurve, tenor_years: Decimal) -> Decimal:
    """Exact Decimal piecewise-linear interpolation on RateCurve with flat extrapolation."""
    pts = curve.points
    t0 = Decimal(str(pts[0].tenor_years))
    if tenor_years <= t0:
        return Decimal(str(pts[0].rate))
    t_last = Decimal(str(pts[-1].tenor_years))
    if tenor_years >= t_last:
        return Decimal(str(pts[-1].rate))

    for idx in range(len(pts) - 1):
        p0_t = Decimal(str(pts[idx].tenor_years))
        p1_t = Decimal(str(pts[idx + 1].tenor_years))
        if p0_t <= tenor_years <= p1_t:
            p0_r = Decimal(str(pts[idx].rate))
            p1_r = Decimal(str(pts[idx + 1].rate))
            weight = (tenor_years - p0_t) / (p1_t - p0_t)
            return p0_r + weight * (p1_r - p0_r)
    return Decimal(str(pts[-1].rate))


def _tent_weight(tenor: Decimal, key_tenors: tuple[Decimal, ...], index: int) -> Decimal:
    """Piecewise-linear key-rate tent weight forming a partition of unity."""
    n = len(key_tenors)
    tk = key_tenors[index]
    if n == 1:
        return _ONE
    if index == 0:
        t_next = key_tenors[1]
        if tenor <= tk:
            return _ONE
        if tenor >= t_next:
            return _ZERO
        return (t_next - tenor) / (t_next - tk)
    if index == n - 1:
        t_prev = key_tenors[n - 2]
        if tenor <= t_prev:
            return _ZERO
        if tenor >= tk:
            return _ONE
        return (tenor - t_prev) / (tk - t_prev)

    t_prev = key_tenors[index - 1]
    t_next = key_tenors[index + 1]
    if tenor <= t_prev or tenor >= t_next:
        return _ZERO
    if tenor <= tk:
        return (tenor - t_prev) / (tk - t_prev)
    return (t_next - tenor) / (t_next - tk)


def _evaluate_terms_on_curve(
    terms: list[_ScheduleTerm],
    base_rates: list[Decimal],
    spread: Decimal,
    freq: int,
    compounding: Literal["continuous", "periodic"],
) -> tuple[Decimal, Decimal]:
    """Return (dirty_price, dP/d_spread) under zero curve + spread."""
    dirty = _ZERO
    dp_ds = _ZERO
    freq_dec = Decimal(freq)

    for term, z_t in zip(terms, base_rates):
        r = z_t + spread
        tau = term.time_years
        if compounding == "continuous":
            df = (-r * tau).exp()
            pv = term.cash_flow_per_100 * df
            dirty += pv
            dp_ds -= tau * pv
        else:
            base = _ONE + r / freq_dec
            if base <= _ZERO:
                raise ValueError(
                    f"Rate + spread ({r}) violates 1 + r/f > 0 for frequency={freq}"
                )
            df = base ** (-term.period_exponent)
            pv = term.cash_flow_per_100 * df
            dirty += pv
            dp_ds -= (tau / base) * pv

    return dirty, dp_ds


def _price_candidate_schedules_with_shifts(
    bond: BondTermSheet,
    candidates: list[tuple[date, bool, list[CashFlow]]],
    settle: date,
    freq: int,
    scale_to_100: Decimal,
    accrued_raw: Decimal,
    rate_curve: RateCurve | None,
    ytm_dec: Decimal | None,
    z_spread_dec: Decimal,
    compounding: Literal["continuous", "periodic"],
    shift_fn,
) -> Decimal:
    """Compute worst dirty price across maturity and future call dates for a custom shift_fn(tau)."""
    worst_clean: Decimal | None = None
    worst_dirty: Decimal = _ZERO
    freq_dec = Decimal(freq)

    for _, _, sched in candidates:
        terms = _build_discount_terms(bond, sched, settle, freq, scale_to_100)
        dirty = _ZERO
        for term in terms:
            tau = term.time_years
            shift = shift_fn(tau)
            if rate_curve is None:
                assert ytm_dec is not None
                r = ytm_dec + shift
                base = _ONE + r / freq_dec
                if base <= _ZERO:
                    raise ValueError(
                        f"Shifted yield ({r}) violates 1 + y/f > 0 for frequency={freq}"
                    )
                pv = term.cash_flow_per_100 * (base ** (-term.period_exponent))
            else:
                r = _zero_rate_decimal(rate_curve, tau) + z_spread_dec + shift
                if compounding == "continuous":
                    pv = term.cash_flow_per_100 * ((-r * tau).exp())
                else:
                    base = _ONE + r / freq_dec
                    if base <= _ZERO:
                        raise ValueError(
                            f"Shifted curve rate ({r}) violates 1 + r/f > 0 for frequency={freq}"
                        )
                    pv = term.cash_flow_per_100 * (base ** (-term.period_exponent))
            dirty += pv

        clean = dirty - accrued_raw
        if worst_clean is None or clean < worst_clean:
            worst_clean = clean
            worst_dirty = dirty

    return worst_dirty


def effective_risk(
    bond: BondTermSheet,
    ytm: float | Decimal,
    valuation_date: date,
    *,
    bump_bps: float | Decimal = Decimal("10"),
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> EffectiveRiskResult:
    """Compute effective duration, convexity, and DV01 via central bump-and-reprice."""
    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)

    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN

        bump_dec = bump_bps if isinstance(bump_bps, Decimal) else Decimal(str(bump_bps))
        if not bump_dec.is_finite() or bump_dec <= _ZERO:
            raise ValueError(f"bump_bps must be finite and > 0, got {bump_bps}")
        ytm_dec = ytm if isinstance(ytm, Decimal) else Decimal(str(ytm))
        dy = bump_dec * _BP

        base_res = price_bond(bond, ytm_dec, valuation_date, rate_curve=rate_curve, calendar=cal)
        if settle == bond.maturity_date:
            return EffectiveRiskResult(
                valuation_date=valuation_date,
                settlement_date=settle,
                bump_bps=_q(bump_dec),
                clean_price=base_res.clean_price,
                dirty_price=base_res.dirty_price,
                accrued_interest=base_res.accrued_interest,
                effective_duration=_ZERO,
                effective_convexity=_ZERO,
                effective_dv01=_ZERO,
                workout_date_base=base_res.workout_date,
                workout_date_up=base_res.workout_date,
                workout_date_down=base_res.workout_date,
                is_called_base=base_res.is_called,
            )

        up_res = price_bond(
            bond, ytm_dec + dy, valuation_date, rate_curve=rate_curve, calendar=cal
        )
        dn_res = price_bond(
            bond, ytm_dec - dy, valuation_date, rate_curve=rate_curve, calendar=cal
        )

        p0 = base_res.dirty_price
        p_up = up_res.dirty_price
        p_dn = dn_res.dirty_price

        eff_dur = (p_dn - p_up) / (Decimal("2") * p0 * dy)
        eff_conv = (p_dn + p_up - Decimal("2") * p0) / (p0 * dy * dy)
        eff_dv01 = eff_dur * p0 * _BP

        return EffectiveRiskResult(
            valuation_date=valuation_date,
            settlement_date=settle,
            bump_bps=_q(bump_dec),
            clean_price=base_res.clean_price,
            dirty_price=base_res.dirty_price,
            accrued_interest=base_res.accrued_interest,
            effective_duration=_q(eff_dur),
            effective_convexity=_q(eff_conv),
            effective_dv01=_q(eff_dv01),
            workout_date_base=base_res.workout_date,
            workout_date_up=up_res.workout_date,
            workout_date_down=dn_res.workout_date,
            is_called_base=base_res.is_called,
        )


def key_rate_durations(
    bond: BondTermSheet,
    valuation_date: date,
    *,
    ytm: float | Decimal | None = None,
    rate_curve: RateCurve | None = None,
    z_spread: float | Decimal = Decimal("0"),
    key_tenors: tuple[float | Decimal, ...] | list[float | Decimal] = DEFAULT_KEY_RATE_TENORS,
    bump_bps: float | Decimal = Decimal("10"),
    compounding: Literal["continuous", "periodic"] = "continuous",
    calendar: HolidayCalendar | None = None,
) -> KeyRateDurationResult:
    """Compute tent-bumped key-rate durations in flat-yield or zero-curve mode."""
    if rate_curve is None and ytm is None:
        raise ValueError("key_rate_durations requires either ytm or rate_curve")
    if compounding not in ("continuous", "periodic"):
        raise ValueError(f"compounding must be 'continuous' or 'periodic', got {compounding!r}")

    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    schedule = generate_schedule(
        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
    )
    freq = _compounding_frequency(bond)

    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN

        tenors_dec = tuple(
            t if isinstance(t, Decimal) else Decimal(str(t)) for t in key_tenors
        )
        if len(tenors_dec) == 0:
            raise ValueError("key_tenors must not be empty")
        for i, t in enumerate(tenors_dec):
            if not t.is_finite() or t <= _ZERO:
                raise ValueError(f"key_tenors values must be finite and > 0, got {t}")
            if i > 0 and t <= tenors_dec[i - 1]:
                raise ValueError("key_tenors must be strictly increasing")

        bump_dec = bump_bps if isinstance(bump_bps, Decimal) else Decimal(str(bump_bps))
        if not bump_dec.is_finite() or bump_dec <= _ZERO:
            raise ValueError(f"bump_bps must be finite and > 0, got {bump_bps}")
        dy = bump_dec * _BP

        if settle == bond.maturity_date:
            entries = tuple(
                KeyRateDurationEntry(tenor_years=t, duration=_ZERO, dv01=_ZERO)
                for t in tenors_dec
            )
            return KeyRateDurationResult(
                valuation_date=valuation_date,
                settlement_date=settle,
                bump_bps=_q(bump_dec),
                base_dirty_price=_q(_HUNDRED),
                entries=entries,
                total_duration=_ZERO,
            )

        ytm_dec = (
            None
            if ytm is None
            else (ytm if isinstance(ytm, Decimal) else Decimal(str(ytm)))
        )
        z_dec = z_spread if isinstance(z_spread, Decimal) else Decimal(str(z_spread))
        scale = _HUNDRED / Decimal(str(bond.face_value))
        accrued_raw = _compute_accrued_decimal(bond, schedule, settle, scale)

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

        p0 = _price_candidate_schedules_with_shifts(
            bond, candidates, settle, freq, scale, accrued_raw,
            rate_curve, ytm_dec, z_dec, compounding, lambda _tau: _ZERO
        )

        entries_list: list[KeyRateDurationEntry] = []
        total_dur = _ZERO
        for idx, t_key in enumerate(tenors_dec):
            p_up = _price_candidate_schedules_with_shifts(
                bond, candidates, settle, freq, scale, accrued_raw,
                rate_curve, ytm_dec, z_dec, compounding,
                lambda tau, j=idx: dy * _tent_weight(tau, tenors_dec, j),
            )
            p_dn = _price_candidate_schedules_with_shifts(
                bond, candidates, settle, freq, scale, accrued_raw,
                rate_curve, ytm_dec, z_dec, compounding,
                lambda tau, j=idx: -dy * _tent_weight(tau, tenors_dec, j),
            )
            krd = (p_dn - p_up) / (Decimal("2") * p0 * dy)
            krd_dv01 = krd * p0 * _BP
            total_dur += krd
            entries_list.append(
                KeyRateDurationEntry(
                    tenor_years=t_key,
                    duration=_q(krd),
                    dv01=_q(krd_dv01),
                )
            )

        return KeyRateDurationResult(
            valuation_date=valuation_date,
            settlement_date=settle,
            bump_bps=_q(bump_dec),
            base_dirty_price=_q(p0),
            entries=tuple(entries_list),
            total_duration=_q(total_dur),
        )


def price_from_z_spread(
    bond: BondTermSheet,
    z_spread: float | Decimal,
    valuation_date: date,
    rate_curve: RateCurve,
    *,
    compounding: Literal["continuous", "periodic"] = "continuous",
    calendar: HolidayCalendar | None = None,
) -> ZSpreadPriceResult:
    """Price a bond (to worst for callables) from a RateCurve plus parallel Z-spread."""
    if compounding not in ("continuous", "periodic"):
        raise ValueError(f"compounding must be 'continuous' or 'periodic', got {compounding!r}")

    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    schedule = generate_schedule(
        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
    )
    freq = _compounding_frequency(bond)

    with localcontext() as ctx:
        ctx.prec = _WORK_PREC
        ctx.rounding = ROUND_HALF_EVEN

        s_dec = z_spread if isinstance(z_spread, Decimal) else Decimal(str(z_spread))
        if not s_dec.is_finite():
            raise ValueError(f"z_spread must be finite, got {z_spread}")
        scale = _HUNDRED / Decimal(str(bond.face_value))

        if settle == bond.maturity_date:
            redemption_100 = _q(Decimal(str(schedule[-1].principal_amount)) * scale)
            return ZSpreadPriceResult(
                valuation_date=valuation_date,
                settlement_date=settle,
                z_spread=_q(s_dec),
                compounding=compounding,
                clean_price=redemption_100,
                dirty_price=redemption_100,
                accrued_interest=_ZERO,
                workout_date=bond.maturity_date,
                is_called=False,
            )

        accrued_raw = _compute_accrued_decimal(bond, schedule, settle, scale)
        accrued_q = _q(accrued_raw)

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

        worst: ZSpreadPriceResult | None = None
        for workout_date, is_called, cand_sched in candidates:
            terms = _build_discount_terms(bond, cand_sched, settle, freq, scale)
            base_rates = [_zero_rate_decimal(rate_curve, t.time_years) for t in terms]
            dirty_raw, _ = _evaluate_terms_on_curve(terms, base_rates, s_dec, freq, compounding)
            dirty_q = _q(dirty_raw)
            clean_q = dirty_q - accrued_q
            cand = ZSpreadPriceResult(
                valuation_date=valuation_date,
                settlement_date=settle,
                z_spread=_q(s_dec),
                compounding=compounding,
                clean_price=clean_q,
                dirty_price=dirty_q,
                accrued_interest=accrued_q,
                workout_date=workout_date,
                is_called=is_called,
            )
            if worst is None or cand.clean_price < worst.clean_price:
                worst = cand

        assert worst is not None
        return worst


def solve_z_spread(
    bond: BondTermSheet,
    price: float | Decimal,
    valuation_date: date,
    rate_curve: RateCurve,
    *,
    price_type: str = "clean",
    compounding: Literal["continuous", "periodic"] = "continuous",
    calendar: HolidayCalendar | None = None,
    bracket: tuple[float, float] = (-0.50, 2.0),
    tol: float | Decimal = Decimal("1e-12"),
    max_iter: int = 100,
) -> ZSpreadResult:
    """Solve Z-spread (to worst for callables) over a RateCurve from clean or dirty price."""
    if price_type not in ("clean", "dirty"):
        raise ValueError(f"price_type must be 'clean' or 'dirty', got {price_type!r}")
    if compounding not in ("continuous", "periodic"):
        raise ValueError(f"compounding must be 'continuous' or 'periodic', got {compounding!r}")

    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    settle = _validate_and_settle(bond, valuation_date, cal)
    if settle == bond.maturity_date:
        raise ValueError(
            f"Cannot solve Z-spread for bond '{bond.id}' when settlement_date ({settle}) "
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
            raise ValueError(f"Invalid Z-spread bracket [{lo}, {hi}]: lower must be < upper")

        tol_dec = tol if isinstance(tol, Decimal) else Decimal(str(tol))
        scale = _HUNDRED / Decimal(str(bond.face_value))
        accrued_raw = _compute_accrued_decimal(bond, schedule, settle, scale)
        target_dirty = price_dec + accrued_raw if price_type == "clean" else price_dec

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

        best_res: ZSpreadResult | None = None
        for workout_date, is_called, cand_sched in candidates:
            terms = _build_discount_terms(bond, cand_sched, settle, freq, scale)
            base_rates = [_zero_rate_decimal(rate_curve, t.time_years) for t in terms]

            def eval_fn(s: Decimal) -> tuple[Decimal, Decimal]:
                return _evaluate_terms_on_curve(terms, base_rates, s, freq, compounding)

            try:
                s_raw, iters, resid, method = solve_decreasing_root(
                    eval_fn=eval_fn,
                    target=target_dirty,
                    initial_guess=Decimal("0.01"),
                    lo=lo,
                    hi=hi,
                    tol=tol_dec,
                    max_iter=max_iter,
                    label="z-spread",
                )
            except ValueError:
                if is_called and best_res is not None:
                    p_hi, _ = eval_fn(hi)
                    if target_dirty < p_hi:
                        continue
                raise

            s_q = _q(s_raw)
            dirty_q = _q(target_dirty)
            accrued_q = _q(accrued_raw)
            clean_q = dirty_q - accrued_q
            cand_res = ZSpreadResult(
                z_spread=s_q,
                z_spread_bps=_q(s_raw * Decimal("10000")),
                compounding=compounding,
                iterations=iters,
                residual=resid,
                method=method,
                workout_date=workout_date,
                is_called=is_called,
                dirty_price=dirty_q,
                clean_price=clean_q,
                accrued_interest=accrued_q,
            )
            if best_res is None or cand_res.z_spread < best_res.z_spread:
                best_res = cand_res

        assert best_res is not None
        return best_res
