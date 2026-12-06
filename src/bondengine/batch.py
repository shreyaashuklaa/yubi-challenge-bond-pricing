"""Vectorized NumPy batch pricing and yield solving with per-bond error isolation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence

import numpy as np

from bondengine.calendar import HolidayCalendar, add_months, is_end_of_month, load_calendar
from bondengine.daycount import DayCountConvention, year_fraction
from bondengine.models import BondTermSheet, CashFlow, CouponType, RateCurve, StubConvention
from bondengine.schedule import (
    _generate_unadjusted_dates,
    _reference_period_for_segment,
    compute_settlement_date,
    generate_schedule,
    truncate_schedule_to_call,
)


@dataclass(frozen=True)
class BatchBondResult:
    """Per-bond output (or isolated error) returned in input order."""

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
    iterations: int | None = None
    converged: bool | None = None
    residual: float | None = None
    workout_date: date | None = None
    is_called: bool | None = None


@dataclass
class _CandidateJob:
    result_slot: int
    bond_id: str
    workout_date: date
    is_called: bool
    freq: int
    coupon_rate: float
    is_zero: bool
    accrued_100: float
    target_val: float  # ytm for pricing, or target_dirty for yield solve
    cf_100: np.ndarray
    exponents: np.ndarray
    times: np.ndarray


def _comp_freq(bond: BondTermSheet) -> int:
    if bond.coupon_type == CouponType.ZERO:
        return bond.frequency if bond.frequency > 0 else 1
    return bond.frequency


def _extract_terms_float(
    bond: BondTermSheet,
    schedule: list[CashFlow],
    settle: date,
    freq: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract float64 (cf_per_100, period_exponents, time_years) for future cash flows."""
    future = [cf for cf in schedule if cf.accrual_end > settle]
    scale = 100.0 / bond.face_value
    m = len(future)
    cf_arr = np.empty(m, dtype=np.float64)
    exp_arr = np.empty(m, dtype=np.float64)
    time_arr = np.empty(m, dtype=np.float64)

    if bond.coupon_type == CouponType.ZERO and m == 1:
        cf = future[0]
        dcf_end = year_fraction(settle, cf.accrual_end, bond.day_count)
        cf_arr[0] = cf.total_amount * scale
        exp_arr[0] = freq * dcf_end
        time_arr[0] = dcf_end
        return cf_arr, exp_arr, time_arr

    cf0 = future[0]
    rem_dcf = year_fraction(
        settle,
        cf0.accrual_end,
        bond.day_count,
        ref_start=cf0.ref_start,
        ref_end=cf0.ref_end,
        frequency=bond.frequency,
    )
    ref_dcf0 = year_fraction(
        cf0.ref_start,
        cf0.ref_end,
        bond.day_count,
        ref_start=cf0.ref_start,
        ref_end=cf0.ref_end,
        frequency=bond.frequency,
    )
    running_exp = rem_dcf / ref_dcf0

    cf_arr[0] = cf0.total_amount * scale
    exp_arr[0] = running_exp
    time_arr[0] = running_exp / freq

    for idx in range(1, m):
        cf = future[idx]
        if cf.accrual_start == cf.ref_start and cf.accrual_end == cf.ref_end:
            delta = 1.0
        else:
            p_dcf = year_fraction(
                cf.accrual_start,
                cf.accrual_end,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            r_dcf = year_fraction(
                cf.ref_start,
                cf.ref_end,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            delta = p_dcf / r_dcf
        running_exp += delta
        cf_arr[idx] = cf.total_amount * scale
        exp_arr[idx] = running_exp
        time_arr[idx] = running_exp / freq

    return cf_arr, exp_arr, time_arr


def _extract_fast_fixed_or_zero(
    bond: BondTermSheet,
    settle: date,
    freq: int,
) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
    """Fast path for fixed/zero bonds without allocating Pydantic CashFlow models."""
    if bond.coupon_type == CouponType.ZERO:
        dcf_end = year_fraction(settle, bond.maturity_date, bond.day_count)
        return (
            0.0,
            np.array([100.0], dtype=np.float64),
            np.array([freq * dcf_end], dtype=np.float64),
            np.array([dcf_end], dtype=np.float64),
        )

    dates, has_front_stub, has_back_stub = _generate_unadjusted_dates(bond)
    num_periods = len(dates) - 1
    step_months = 12 // bond.frequency
    anchor_eom = bond.end_of_month and is_end_of_month(
        bond.first_coupon_date or bond.issue_date
        if bond.stub_convention in (StubConvention.SHORT_BACK, StubConvention.LONG_BACK)
        else bond.penultimate_coupon_date or bond.maturity_date
    )

    # Locate first period with accrual_end > settle.
    first_idx = 0
    while first_idx < num_periods and dates[first_idx + 1] <= settle:
        first_idx += 1

    m = num_periods - first_idx
    cf_arr = np.empty(m, dtype=np.float64)
    exp_arr = np.empty(m, dtype=np.float64)
    time_arr = np.empty(m, dtype=np.float64)

    acc_start0 = dates[first_idx]
    acc_end0 = dates[first_idx + 1]
    ref_s0, ref_e0 = _reference_period_for_segment(
        acc_start0, acc_end0, first_idx, num_periods,
        has_front_stub, has_back_stub, step_months, anchor_eom,
    )

    if settle <= bond.issue_date or settle >= bond.maturity_date or settle == acc_start0:
        accrued = 0.0
    else:
        acc_dcf = year_fraction(
            acc_start0, settle, bond.day_count,
            ref_start=ref_s0, ref_end=ref_e0, frequency=bond.frequency,
        )
        accrued = 100.0 * bond.coupon_rate * acc_dcf

    rem_dcf = year_fraction(
        settle, acc_end0, bond.day_count,
        ref_start=ref_s0, ref_end=ref_e0, frequency=bond.frequency,
    )
    if acc_start0 == ref_s0 and acc_end0 == ref_e0 and bond.day_count == DayCountConvention.ACT_ACT_ICMA:
        ref_dcf0 = 1.0 / bond.frequency
    else:
        ref_dcf0 = year_fraction(
            ref_s0, ref_e0, bond.day_count,
            ref_start=ref_s0, ref_end=ref_e0, frequency=bond.frequency,
        )
    running_exp = rem_dcf / ref_dcf0

    dcf0 = year_fraction(
        acc_start0, acc_end0, bond.day_count,
        ref_start=ref_s0, ref_end=ref_e0, frequency=bond.frequency,
    )
    cf_arr[0] = 100.0 * bond.coupon_rate * dcf0 + (100.0 if first_idx == num_periods - 1 else 0.0)
    exp_arr[0] = running_exp
    time_arr[0] = running_exp / freq

    dc = bond.day_count
    cpn_rate = bond.coupon_rate
    b_freq = bond.frequency
    is_icma = dc == DayCountConvention.ACT_ACT_ICMA
    is_act360 = dc == DayCountConvention.ACT_360
    is_act365 = dc == DayCountConvention.ACT_365
    is_30_fast = (
        (
            dc == DayCountConvention.E_30_360
            and dates[0].day <= 30
            and dates[-1].day <= 30
            and not anchor_eom
        )
        or (
            dc == DayCountConvention.US_30_360
            and dates[0].day <= 27
            and dates[-1].day <= 27
            and not anchor_eom
        )
    )
    regular_fixed_dcf: float | None = None
    if is_icma or is_30_fast:
        regular_fixed_dcf = 1.0 / b_freq

    for k in range(1, m):
        p_idx = first_idx + k
        acc_start = dates[p_idx]
        acc_end = dates[p_idx + 1]
        is_back = has_back_stub and p_idx == num_periods - 1
        if not is_back:
            delta = 1.0
            if regular_fixed_dcf is not None:
                dcf = regular_fixed_dcf
            elif is_act360:
                dcf = (acc_end.toordinal() - acc_start.toordinal()) / 360.0
            elif is_act365:
                dcf = (acc_end.toordinal() - acc_start.toordinal()) / 365.0
            else:
                dcf = year_fraction(
                    acc_start, acc_end, dc,
                    ref_start=acc_start, ref_end=acc_end, frequency=b_freq,
                )
        else:
            ref_s, ref_e = _reference_period_for_segment(
                acc_start, acc_end, p_idx, num_periods,
                has_front_stub, has_back_stub, step_months, anchor_eom,
            )
            dcf = year_fraction(
                acc_start, acc_end, dc,
                ref_start=ref_s, ref_end=ref_e, frequency=b_freq,
            )
            ref_dcf = year_fraction(
                ref_s, ref_e, dc,
                ref_start=ref_s, ref_end=ref_e, frequency=b_freq,
            )
            delta = dcf / ref_dcf

        running_exp += delta
        cf_arr[k] = 100.0 * cpn_rate * dcf + (100.0 if p_idx == num_periods - 1 else 0.0)
        exp_arr[k] = running_exp
        time_arr[k] = running_exp / freq

    return accrued, cf_arr, exp_arr, time_arr


def _compute_accrued_float(
    bond: BondTermSheet,
    schedule: list[CashFlow],
    settle: date,
) -> float:
    if bond.coupon_type == CouponType.ZERO:
        return 0.0
    if settle <= bond.issue_date or settle >= bond.maturity_date:
        return 0.0
    scale = 100.0 / bond.face_value
    for cf in schedule:
        if cf.accrual_start <= settle < cf.accrual_end:
            if settle == cf.accrual_start:
                return 0.0
            dcf = year_fraction(
                cf.accrual_start,
                settle,
                bond.day_count,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                frequency=bond.frequency,
            )
            return cf.notional * scale * cf.coupon_rate * dcf
    return 0.0


def _bucket_width(length: int) -> int:
    """Round cash-flow count up to a power-of-two bucket to bound padding overhead."""
    if length <= 1:
        return 1
    width = 2
    while width < length:
        width *= 2
    return width


def _pad_chunk(jobs: list[_CandidateJob], width: int) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
]:
    n = len(jobs)
    cf_mat = np.zeros((n, width), dtype=np.float64)
    exp_mat = np.zeros((n, width), dtype=np.float64)
    time_mat = np.zeros((n, width), dtype=np.float64)
    mask_mat = np.zeros((n, width), dtype=bool)
    freq_vec = np.empty(n, dtype=np.float64)
    coupon_vec = np.empty(n, dtype=np.float64)
    accrued_vec = np.empty(n, dtype=np.float64)
    target_vec = np.empty(n, dtype=np.float64)

    for row, job in enumerate(jobs):
        k = len(job.cf_100)
        cf_mat[row, :k] = job.cf_100
        exp_mat[row, :k] = job.exponents
        time_mat[row, :k] = job.times
        mask_mat[row, :k] = True
        freq_vec[row] = float(job.freq)
        coupon_vec[row] = job.coupon_rate
        accrued_vec[row] = job.accrued_100
        target_vec[row] = job.target_val

    return cf_mat, exp_mat, time_mat, mask_mat, freq_vec, coupon_vec, accrued_vec, target_vec


def _eval_price_risk_matrix(
    cf_mat: np.ndarray,
    exp_mat: np.ndarray,
    time_mat: np.ndarray,
    mask_mat: np.ndarray,
    ytm_vec: np.ndarray,
    freq_vec: np.ndarray,
    accrued_vec: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate dirty, clean, mac_dur, mod_dur, convexity, dv01 over a padded chunk."""
    base = 1.0 + ytm_vec / freq_vec
    log_base = np.log(base)[:, None]
    df = np.where(mask_mat, np.exp(-exp_mat * log_base), 0.0)
    pv = cf_mat * df
    dirty = pv.sum(axis=1)
    clean = dirty - accrued_vec
    mac_num = (pv * time_mat).sum(axis=1)
    inv_f = (1.0 / freq_vec)[:, None]
    conv_num = (pv * time_mat * (time_mat + inv_f)).sum(axis=1)

    safe_dirty = np.where(dirty != 0.0, dirty, 1.0)
    mac_dur = np.where(dirty != 0.0, mac_num / safe_dirty, 0.0)
    mod_dur = mac_dur / base
    convexity = np.where(dirty != 0.0, conv_num / (safe_dirty * base * base), 0.0)
    dv01 = mod_dur * dirty * 1e-4
    return dirty, clean, mac_dur, mod_dur, convexity, dv01


def _eval_dirty_and_deriv_matrix(
    cf_mat: np.ndarray,
    exp_mat: np.ndarray,
    time_mat: np.ndarray,
    mask_mat: np.ndarray,
    y_vec: np.ndarray,
    freq_vec: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    base = 1.0 + y_vec / freq_vec
    log_base = np.log(base)[:, None]
    df = np.where(mask_mat, np.exp(-exp_mat * log_base), 0.0)
    pv = cf_mat * df
    dirty = pv.sum(axis=1)
    dp_dy = -((pv * time_mat).sum(axis=1)) / base
    return dirty, dp_dy


def _solve_yield_matrix(
    cf_mat: np.ndarray,
    exp_mat: np.ndarray,
    time_mat: np.ndarray,
    mask_mat: np.ndarray,
    target_dirty: np.ndarray,
    freq_vec: np.ndarray,
    coupon_vec: np.ndarray,
    is_zero_vec: np.ndarray,
    lo: float = -0.90,
    hi: float = 5.0,
    tol: float = 1e-12,
    max_iter: int = 100,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized Newton-Raphson with masked bisection fallback across a padded matrix."""
    n = len(target_dirty)
    lo_vec = np.full(n, lo, dtype=np.float64)
    hi_vec = np.full(n, hi, dtype=np.float64)

    p_lo, _ = _eval_dirty_and_deriv_matrix(cf_mat, exp_mat, time_mat, mask_mat, lo_vec, freq_vec)
    p_hi, _ = _eval_dirty_and_deriv_matrix(cf_mat, exp_mat, time_mat, mask_mat, hi_vec, freq_vec)
    g_lo = p_lo - target_dirty
    g_hi = p_hi - target_dirty

    y = np.empty(n, dtype=np.float64)
    iters = np.zeros(n, dtype=np.int64)
    converged = np.zeros(n, dtype=bool)
    residual = np.full(n, np.nan, dtype=np.float64)

    # Handle exact endpoint matches and out-of-bracket rows.
    eq_lo = g_lo == 0.0
    eq_hi = g_hi == 0.0
    y[eq_lo] = lo
    converged[eq_lo] = True
    residual[eq_lo] = 0.0

    y[eq_hi] = hi
    converged[eq_hi] = True
    residual[eq_hi] = 0.0

    out_of_bracket = (~eq_lo) & (~eq_hi) & ((g_lo * g_hi > 0.0) | (~np.isfinite(g_lo)) | (~np.isfinite(g_hi)))
    active = (~eq_lo) & (~eq_hi) & (~out_of_bracket)

    if not np.any(active):
        return y, iters, converged, residual

    a = lo_vec.copy()
    b = hi_vec.copy()
    t_total = time_mat.max(axis=1)
    cf_sum = cf_mat.sum(axis=1)

    # Initial guesses vectorized.
    approx_years = np.maximum(t_total, 0.25)
    avg_price = 0.5 * (100.0 + target_dirty)
    safe_avg = np.where(avg_price > 0.0, avg_price, 1.0)
    guess_cpn = np.where(
        avg_price > 0.0,
        (coupon_vec * 100.0 + (100.0 - target_dirty) / approx_years) / safe_avg,
        0.5 * (a + b),
    )

    safe_td = np.where(target_dirty > 0.0, target_dirty, 1.0)
    safe_t = np.where(t_total > 0.0, t_total, 1.0)
    zero_mask = is_zero_vec & (target_dirty > 0.0) & (t_total > 0.0)
    guess_zero = freq_vec * (np.power(cf_sum / safe_td, 1.0 / (freq_vec * safe_t)) - 1.0)
    guess = np.where(zero_mask, guess_zero, guess_cpn)

    margin = 0.01 * (b - a)
    bad_guess = (~np.isfinite(guess)) | (guess <= a + margin) | (guess >= b - margin)
    y[active] = np.where(bad_guess[active], 0.5 * (a[active] + b[active]), guess[active])
    old_step = b - a

    for it in range(1, max_iter + 1):
        idx = np.flatnonzero(active)
        if len(idx) == 0:
            break

        val, deriv = _eval_dirty_and_deriv_matrix(
            cf_mat[idx], exp_mat[idx], time_mat[idx], mask_mat[idx], y[idx], freq_vec[idx]
        )
        diff = val - target_dirty[idx]

        pos = diff > 0.0
        neg = diff < 0.0
        exact = diff == 0.0

        a[idx[pos]] = y[idx[pos]]
        b[idx[neg]] = y[idx[neg]]
        iters[idx] = it

        if np.any(exact):
            ex_idx = idx[exact]
            converged[ex_idx] = True
            residual[ex_idx] = 0.0
            active[ex_idx] = False

        rem_mask = ~exact
        if not np.any(rem_mask):
            continue

        r_idx = idx[rem_mask]
        r_diff = diff[rem_mask]
        r_deriv = deriv[rem_mask]
        r_y = y[r_idx]
        r_a = a[r_idx]
        r_b = b[r_idx]
        r_old = old_step[r_idx]

        safe_deriv = np.where(r_deriv != 0.0, r_deriv, 1.0)
        y_nr = r_y - r_diff / safe_deriv
        use_nr = (
            (r_deriv != 0.0)
            & (y_nr > r_a)
            & (y_nr < r_b)
            & (np.abs(2.0 * r_diff) <= np.abs(r_old * r_deriv))
        )

        # Masked bisection fallback for rows where Newton exits bracket or stalls.
        y_next = np.where(use_nr, y_nr, 0.5 * (r_a + r_b))
        step_size = np.where(use_nr, np.abs(y_nr - r_y), 0.5 * (r_b - r_a))
        old_step[r_idx] = np.where(use_nr, step_size, r_b - r_a)
        y[r_idx] = y_next

        done_mask = step_size <= tol
        if np.any(done_mask):
            done_idx = r_idx[done_mask]
            converged[done_idx] = True
            active[done_idx] = False

    # Compute final residual for all converged rows.
    conv_idx = np.flatnonzero(converged & np.isnan(residual))
    if len(conv_idx) > 0:
        final_val, _ = _eval_dirty_and_deriv_matrix(
            cf_mat[conv_idx],
            exp_mat[conv_idx],
            time_mat[conv_idx],
            mask_mat[conv_idx],
            y[conv_idx],
            freq_vec[conv_idx],
        )
        residual[conv_idx] = final_val - target_dirty[conv_idx]

    return y, iters, converged, residual


def _prepare_bond_and_calendar(
    raw_bond: BondTermSheet | dict[str, Any],
    valuation_date: date,
    calendar_cache: dict[str, HolidayCalendar],
) -> tuple[BondTermSheet, HolidayCalendar, date]:
    bond = raw_bond if isinstance(raw_bond, BondTermSheet) else BondTermSheet.model_validate(raw_bond)
    if bond.calendar not in calendar_cache:
        calendar_cache[bond.calendar] = load_calendar(bond.calendar)
    cal = calendar_cache[bond.calendar]
    if valuation_date > bond.maturity_date:
        raise ValueError(
            f"Bond '{bond.id}' already matured on {bond.maturity_date.isoformat()} "
            f"(valuation_date={valuation_date.isoformat()})"
        )
    settle = compute_settlement_date(valuation_date, bond, cal)
    if settle > bond.maturity_date:
        raise ValueError(
            f"Bond '{bond.id}' matures on {bond.maturity_date.isoformat()}, "
            f"before settlement_date {settle.isoformat()}"
        )
    return bond, cal, settle


def price_batch(
    bonds: Sequence[BondTermSheet | dict[str, Any]],
    yields: Sequence[float],
    valuation_date: date,
    *,
    chunk_size: int = 10_000,
    rate_curve: RateCurve | None = None,
    calendars: dict[str, HolidayCalendar] | None = None,
) -> list[BatchBondResult]:
    """Vectorized NumPy pricing (with callable price-to-worst) returning input-order results."""
    if len(bonds) != len(yields):
        raise ValueError(f"bonds length ({len(bonds)}) must match yields length ({len(yields)})")
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be > 0, got {chunk_size}")
    if len(bonds) == 0:
        return []

    cal_cache = dict(calendars) if calendars is not None else {}
    results: list[BatchBondResult | None] = [None] * len(bonds)
    buckets: dict[int, list[_CandidateJob]] = {}
    best_per_slot: dict[int, BatchBondResult] = {}

    for idx, (raw_bond, y_val) in enumerate(zip(bonds, yields)):
        bond_id = raw_bond.id if isinstance(raw_bond, BondTermSheet) else str(raw_bond.get("id", f"idx-{idx}"))
        try:
            y_float = float(y_val)
            if not math.isfinite(y_float):
                raise ValueError(f"yield must be finite, got {y_val}")

            bond, cal, settle = _prepare_bond_and_calendar(raw_bond, valuation_date, cal_cache)
            bond_id = bond.id
            freq = _comp_freq(bond)
            if 1.0 + y_float / freq <= 0.0:
                raise ValueError(
                    f"Yield {y_float} violates 1 + y/f > 0 for frequency={freq}"
                )

            if settle == bond.maturity_date:
                if bond.coupon_type == CouponType.AMORTIZING:
                    sched = generate_schedule(
                        bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
                    )
                    redemption = sched[-1].principal_amount * (100.0 / bond.face_value)
                else:
                    redemption = 100.0
                results[idx] = BatchBondResult(
                    index=idx,
                    bond_id=bond.id,
                    ok=True,
                    clean_price=redemption,
                    dirty_price=redemption,
                    accrued_interest=0.0,
                    ytm=y_float,
                    macaulay_duration=0.0,
                    modified_duration=0.0,
                    convexity=0.0,
                    dv01=0.0,
                    iterations=0,
                    converged=True,
                    residual=0.0,
                    workout_date=bond.maturity_date,
                    is_called=False,
                )
                continue

            if bond.coupon_type in (CouponType.ZERO, CouponType.FIXED) and not bond.call_schedule:
                accrued, cf_arr, exp_arr, time_arr = _extract_fast_fixed_or_zero(bond, settle, freq)
                width = _bucket_width(len(cf_arr))
                buckets.setdefault(width, []).append(
                    _CandidateJob(
                        result_slot=idx,
                        bond_id=bond.id,
                        workout_date=bond.maturity_date,
                        is_called=False,
                        freq=freq,
                        coupon_rate=bond.coupon_rate,
                        is_zero=(bond.coupon_type == CouponType.ZERO),
                        accrued_100=accrued,
                        target_val=y_float,
                        cf_100=cf_arr,
                        exponents=exp_arr,
                        times=time_arr,
                    )
                )
                continue

            sched = generate_schedule(
                bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
            )
            accrued = _compute_accrued_float(bond, sched, settle)
            cands: list[tuple[date, bool, list[CashFlow]]] = [(bond.maturity_date, False, sched)]
            if bond.call_schedule:
                for call_entry in bond.call_schedule:
                    if call_entry.call_date > settle:
                        c_sched = truncate_schedule_to_call(
                            sched, bond, call_entry.call_date, call_entry.call_price, calendar=cal
                        )
                        cands.append((call_entry.call_date, True, c_sched))

            for w_date, is_called, c_sched in cands:
                cf_arr, exp_arr, time_arr = _extract_terms_float(bond, c_sched, settle, freq)
                width = _bucket_width(len(cf_arr))
                buckets.setdefault(width, []).append(
                    _CandidateJob(
                        result_slot=idx,
                        bond_id=bond.id,
                        workout_date=w_date,
                        is_called=is_called,
                        freq=freq,
                        coupon_rate=bond.coupon_rate,
                        is_zero=(bond.coupon_type == CouponType.ZERO),
                        accrued_100=accrued,
                        target_val=y_float,
                        cf_100=cf_arr,
                        exponents=exp_arr,
                        times=time_arr,
                    )
                )
        except Exception as exc:
            results[idx] = BatchBondResult(
                index=idx,
                bond_id=bond_id,
                ok=False,
                error=str(exc),
            )

    for width, job_list in buckets.items():
        for start in range(0, len(job_list), chunk_size):
            chunk = job_list[start : start + chunk_size]
            cf_mat, exp_mat, time_mat, mask_mat, freq_vec, _, accrued_vec, y_vec = _pad_chunk(
                chunk, width
            )
            dirty, clean, mac_dur, mod_dur, conv, dv01 = _eval_price_risk_matrix(
                cf_mat, exp_mat, time_mat, mask_mat, y_vec, freq_vec, accrued_vec
            )
            for row, job in enumerate(chunk):
                cand = BatchBondResult(
                    index=job.result_slot,
                    bond_id=job.bond_id,
                    ok=True,
                    clean_price=float(clean[row]),
                    dirty_price=float(dirty[row]),
                    accrued_interest=float(job.accrued_100),
                    ytm=float(job.target_val),
                    macaulay_duration=float(mac_dur[row]),
                    modified_duration=float(mod_dur[row]),
                    convexity=float(conv[row]),
                    dv01=float(dv01[row]),
                    iterations=0,
                    converged=True,
                    residual=0.0,
                    workout_date=job.workout_date,
                    is_called=job.is_called,
                )
                prev = best_per_slot.get(job.result_slot)
                if prev is None or cand.clean_price < prev.clean_price:  # type: ignore[operator]
                    best_per_slot[job.result_slot] = cand

    for slot, res in best_per_slot.items():
        results[slot] = res

    return [r for r in results if r is not None]


def solve_yield_batch(
    bonds: Sequence[BondTermSheet | dict[str, Any]],
    prices: Sequence[float],
    valuation_date: date,
    *,
    price_type: str = "clean",
    chunk_size: int = 10_000,
    bracket: tuple[float, float] = (-0.90, 5.0),
    tol: float = 1e-12,
    max_iter: int = 100,
    rate_curve: RateCurve | None = None,
    calendars: dict[str, HolidayCalendar] | None = None,
) -> list[BatchBondResult]:
    """Vectorized yield solver (YTW for callables) with per-bond masked bisection fallback."""
    if price_type not in ("clean", "dirty"):
        raise ValueError(f"price_type must be 'clean' or 'dirty', got {price_type!r}")
    if len(bonds) != len(prices):
        raise ValueError(f"bonds length ({len(bonds)}) must match prices length ({len(prices)})")
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be > 0, got {chunk_size}")
    if bracket[0] >= bracket[1]:
        raise ValueError(f"Invalid yield bracket {bracket}")
    if len(bonds) == 0:
        return []

    cal_cache = dict(calendars) if calendars is not None else {}
    results: list[BatchBondResult | None] = [None] * len(bonds)
    buckets: dict[int, list[_CandidateJob]] = {}
    cand_results_per_slot: dict[int, list[BatchBondResult]] = {}

    for idx, (raw_bond, p_val) in enumerate(zip(bonds, prices)):
        bond_id = raw_bond.id if isinstance(raw_bond, BondTermSheet) else str(raw_bond.get("id", f"idx-{idx}"))
        try:
            p_float = float(p_val)
            if not math.isfinite(p_float):
                raise ValueError(f"price must be finite, got {p_val}")

            bond, cal, settle = _prepare_bond_and_calendar(raw_bond, valuation_date, cal_cache)
            bond_id = bond.id
            if settle == bond.maturity_date:
                raise ValueError(
                    f"Cannot solve yield for bond '{bond.id}' when settlement_date ({settle}) "
                    f"equals maturity_date ({bond.maturity_date})"
                )

            freq = _comp_freq(bond)
            if 1.0 + bracket[0] / freq <= 0.0:
                raise ValueError(
                    f"Lower bracket {bracket[0]} violates 1 + y/f > 0 for frequency={freq}"
                )

            if bond.coupon_type in (CouponType.ZERO, CouponType.FIXED) and not bond.call_schedule:
                accrued, cf_arr, exp_arr, time_arr = _extract_fast_fixed_or_zero(bond, settle, freq)
                target_dirty = p_float + accrued if price_type == "clean" else p_float
                width = _bucket_width(len(cf_arr))
                buckets.setdefault(width, []).append(
                    _CandidateJob(
                        result_slot=idx,
                        bond_id=bond.id,
                        workout_date=bond.maturity_date,
                        is_called=False,
                        freq=freq,
                        coupon_rate=bond.coupon_rate,
                        is_zero=(bond.coupon_type == CouponType.ZERO),
                        accrued_100=accrued,
                        target_val=target_dirty,
                        cf_100=cf_arr,
                        exponents=exp_arr,
                        times=time_arr,
                    )
                )
                continue

            sched = generate_schedule(
                bond, valuation_date=valuation_date, rate_curve=rate_curve, calendar=cal
            )
            accrued = _compute_accrued_float(bond, sched, settle)
            target_dirty = p_float + accrued if price_type == "clean" else p_float

            cands: list[tuple[date, bool, list[CashFlow]]] = [(bond.maturity_date, False, sched)]
            if bond.call_schedule:
                for call_entry in bond.call_schedule:
                    if call_entry.call_date > settle:
                        c_sched = truncate_schedule_to_call(
                            sched, bond, call_entry.call_date, call_entry.call_price, calendar=cal
                        )
                        cands.append((call_entry.call_date, True, c_sched))

            for w_date, is_called, c_sched in cands:
                cf_arr, exp_arr, time_arr = _extract_terms_float(bond, c_sched, settle, freq)
                width = _bucket_width(len(cf_arr))
                buckets.setdefault(width, []).append(
                    _CandidateJob(
                        result_slot=idx,
                        bond_id=bond.id,
                        workout_date=w_date,
                        is_called=is_called,
                        freq=freq,
                        coupon_rate=bond.coupon_rate,
                        is_zero=(bond.coupon_type == CouponType.ZERO),
                        accrued_100=accrued,
                        target_val=target_dirty,
                        cf_100=cf_arr,
                        exponents=exp_arr,
                        times=time_arr,
                    )
                )
        except Exception as exc:
            results[idx] = BatchBondResult(
                index=idx,
                bond_id=bond_id,
                ok=False,
                error=str(exc),
            )

    lo, hi = float(bracket[0]), float(bracket[1])
    for width, job_list in buckets.items():
        for start in range(0, len(job_list), chunk_size):
            chunk = job_list[start : start + chunk_size]
            cf_mat, exp_mat, time_mat, mask_mat, freq_vec, cpn_vec, accrued_vec, target_dirty_vec = (
                _pad_chunk(chunk, width)
            )
            is_zero_vec = np.array([j.is_zero for j in chunk], dtype=bool)
            y_vec, iters, conv, resid = _solve_yield_matrix(
                cf_mat,
                exp_mat,
                time_mat,
                mask_mat,
                target_dirty_vec,
                freq_vec,
                cpn_vec,
                is_zero_vec,
                lo=lo,
                hi=hi,
                tol=tol,
                max_iter=max_iter,
            )

            # Compute risk measures for converged rows in one vectorized pass.
            safe_y = np.where(conv, y_vec, 0.0)
            _, _, mac_dur, mod_dur, convx, dv01 = _eval_price_risk_matrix(
                cf_mat, exp_mat, time_mat, mask_mat, safe_y, freq_vec, accrued_vec
            )

            for row, job in enumerate(chunk):
                if conv[row]:
                    cand = BatchBondResult(
                        index=job.result_slot,
                        bond_id=job.bond_id,
                        ok=True,
                        clean_price=float(job.target_val - job.accrued_100),
                        dirty_price=float(job.target_val),
                        accrued_interest=float(job.accrued_100),
                        ytm=float(y_vec[row]),
                        macaulay_duration=float(mac_dur[row]),
                        modified_duration=float(mod_dur[row]),
                        convexity=float(convx[row]),
                        dv01=float(dv01[row]),
                        iterations=int(iters[row]),
                        converged=True,
                        residual=float(resid[row]),
                        workout_date=job.workout_date,
                        is_called=job.is_called,
                    )
                else:
                    cand = BatchBondResult(
                        index=job.result_slot,
                        bond_id=job.bond_id,
                        ok=False,
                        error=(
                            f"No yield solution in bracket [{lo}, {hi}] or solver failed to converge "
                            f"for target dirty price {job.target_val:.6f}"
                        ),
                        iterations=int(iters[row]),
                        converged=False,
                        workout_date=job.workout_date,
                        is_called=job.is_called,
                    )
                cand_results_per_slot.setdefault(job.result_slot, []).append(cand)

    # Pick Yield-to-Worst across maturity and valid call dates (or error if maturity fails).
    for slot, cands_res in cand_results_per_slot.items():
        mat_res = next((c for c in cands_res if not c.is_called), None)
        valid_cands = [c for c in cands_res if c.ok]
        if mat_res is not None and mat_res.ok and valid_cands:
            worst = min(valid_cands, key=lambda c: c.ytm)  # type: ignore[arg-type, return-value]
            results[slot] = worst
        elif mat_res is not None:
            results[slot] = mat_res
        else:
            results[slot] = cands_res[0]

    return [r for r in results if r is not None]
