"""Cash-flow schedule generation backward from maturity with stub, EOM, and lag support."""

from __future__ import annotations

from datetime import date

from bondengine.calendar import (
    HolidayCalendar,
    add_months,
    is_end_of_month,
    load_calendar,
)
from bondengine.daycount import year_fraction
from bondengine.models import (
    BondTermSheet,
    CashFlow,
    CouponType,
    RateCurve,
    StubConvention,
)


def compute_settlement_date(
    valuation_date: date,
    bond: BondTermSheet,
    calendar: HolidayCalendar | None = None,
) -> date:
    """Advance valuation_date by bond.settlement_days business days."""
    cal = calendar if calendar is not None else load_calendar(bond.calendar)
    return cal.advance_business_days(valuation_date, bond.settlement_days)


def _generate_unadjusted_dates(bond: BondTermSheet) -> tuple[list[date], bool, bool]:
    """Build sorted unadjusted schedule dates and indicate front/back stubs.

    Returns (dates, has_front_stub, has_back_stub).
    """
    step_months = 12 // bond.frequency
    issue = bond.issue_date
    maturity = bond.maturity_date

    if bond.stub_convention in (StubConvention.SHORT_BACK, StubConvention.LONG_BACK):
        anchor = bond.first_coupon_date or issue
        preserve_eom = bond.end_of_month and is_end_of_month(anchor)
        dates: list[date] = [issue]
        if bond.first_coupon_date is not None and bond.first_coupon_date > issue:
            dates.append(bond.first_coupon_date)
        k = 1
        while True:
            nxt = add_months(anchor, k * step_months, preserve_eom=preserve_eom)
            if nxt >= maturity:
                if nxt == maturity:
                    dates.append(maturity)
                    return dates, False, False
                if bond.stub_convention == StubConvention.LONG_BACK and len(dates) >= 2:
                    dates[-1] = maturity
                else:
                    dates.append(maturity)
                return dates, False, True
            dates.append(nxt)
            k += 1

    # Default: generate backward from maturity (or penultimate_coupon_date if provided).
    anchor = bond.penultimate_coupon_date or maturity
    preserve_eom = bond.end_of_month and is_end_of_month(anchor)

    rev_dates: list[date] = [maturity]
    if bond.penultimate_coupon_date is not None and bond.penultimate_coupon_date < maturity:
        rev_dates.append(bond.penultimate_coupon_date)

    has_back_stub = (
        bond.penultimate_coupon_date is not None
        and add_months(bond.penultimate_coupon_date, step_months, preserve_eom=preserve_eom)
        != maturity
    )

    if bond.first_coupon_date is not None:
        # Step backward until reaching or passing first_coupon_date, then prepend issue_date.
        k = 1
        while True:
            prev = add_months(anchor, -k * step_months, preserve_eom=preserve_eom)
            if prev <= bond.first_coupon_date:
                if rev_dates[-1] != bond.first_coupon_date:
                    rev_dates.append(bond.first_coupon_date)
                rev_dates.append(issue)
                dates = list(reversed(rev_dates))
                expected_prev = add_months(
                    bond.first_coupon_date, -step_months, preserve_eom=preserve_eom
                )
                return dates, (expected_prev != issue), has_back_stub
            rev_dates.append(prev)
            k += 1

    k = 1
    while True:
        prev = add_months(anchor, -k * step_months, preserve_eom=preserve_eom)
        if prev <= issue:
            if prev == issue:
                rev_dates.append(issue)
                return list(reversed(rev_dates)), False, has_back_stub
            if bond.stub_convention == StubConvention.LONG_FRONT and len(rev_dates) >= 2:
                rev_dates[-1] = issue
            else:
                rev_dates.append(issue)
            return list(reversed(rev_dates)), True, has_back_stub
        rev_dates.append(prev)
        k += 1


def _reference_period_for_segment(
    seg_start: date,
    seg_end: date,
    idx: int,
    num_segments: int,
    is_front_stub: bool,
    is_back_stub: bool,
    step_months: int,
    preserve_eom: bool,
) -> tuple[date, date]:
    """Determine notional ICMA reference period (ref_start, ref_end) for a segment."""
    if is_front_stub and idx == 0:
        return add_months(seg_end, -step_months, preserve_eom=preserve_eom), seg_end
    if is_back_stub and idx == num_segments - 1:
        return seg_start, add_months(seg_start, step_months, preserve_eom=preserve_eom)
    return seg_start, seg_end


def _step_up_rate_for_date(bond: BondTermSheet, period_start: date) -> float:
    rate = bond.coupon_rate
    if bond.step_up_schedule:
        for entry in bond.step_up_schedule:
            if entry.effective_date <= period_start:
                rate = entry.coupon_rate
            else:
                break
    return rate


def _map_amortization_by_period(
    bond: BondTermSheet,
    dates: list[date],
) -> list[float]:
    """Compute principal repayment amount for each coupon period."""
    num_periods = len(dates) - 1
    repayments = [0.0] * num_periods
    if bond.coupon_type != CouponType.AMORTIZING:
        repayments[-1] = bond.face_value
        return repayments

    if not bond.amortization_schedule:
        # Uniform principal repayment across all coupon periods.
        per_period = bond.face_value / num_periods
        repayments = [per_period] * num_periods
        repayments[-1] = bond.face_value - sum(repayments[:-1])
        return repayments

    remaining = bond.face_value
    for entry in bond.amortization_schedule:
        amt = min(remaining, bond.face_value * entry.principal_pct)
        # Assign to first period whose unadjusted accrual_end >= entry.date.
        for idx in range(num_periods):
            if entry.date <= dates[idx + 1]:
                repayments[idx] += amt
                remaining -= amt
                break

    if remaining > 1e-12:
        repayments[-1] += remaining
    return repayments


def generate_schedule(
    bond: BondTermSheet,
    *,
    valuation_date: date | None = None,
    rate_curve: RateCurve | None = None,
    calendar: HolidayCalendar | None = None,
) -> list[CashFlow]:
    """Generate the full cash-flow schedule from issue_date to maturity_date.

    Accrual dates remain unadjusted (standard bond convention) while payment dates
    are adjusted using bond.business_day_convention against the loaded calendar.
    """
    cal = calendar if calendar is not None else load_calendar(bond.calendar)

    if bond.coupon_type == CouponType.ZERO:
        pay_date = cal.adjust(bond.maturity_date, bond.business_day_convention)
        dcf = year_fraction(bond.issue_date, bond.maturity_date, bond.day_count)
        return [
            CashFlow(
                period_index=0,
                accrual_start=bond.issue_date,
                accrual_end=bond.maturity_date,
                payment_date=pay_date,
                ref_start=bond.issue_date,
                ref_end=bond.maturity_date,
                year_fraction=dcf,
                notional=bond.face_value,
                coupon_rate=0.0,
                coupon_amount=0.0,
                principal_amount=bond.face_value,
                total_amount=bond.face_value,
                is_stub=False,
                kind="zero_redemption",
            )
        ]

    if bond.coupon_type == CouponType.FLOATING and rate_curve is None:
        raise ValueError("Floating-rate bond schedule requires a rate_curve")

    val_date = valuation_date if valuation_date is not None else bond.issue_date
    dates, has_front_stub, has_back_stub = _generate_unadjusted_dates(bond)
    num_periods = len(dates) - 1
    step_months = 12 // bond.frequency
    anchor_eom = (
        bond.end_of_month
        and is_end_of_month(
            bond.first_coupon_date or bond.issue_date
            if bond.stub_convention in (StubConvention.SHORT_BACK, StubConvention.LONG_BACK)
            else bond.penultimate_coupon_date or bond.maturity_date
        )
    )

    principal_repayments = _map_amortization_by_period(bond, dates)
    remaining_notional = bond.face_value
    cash_flows: list[CashFlow] = []

    for idx in range(num_periods):
        acc_start = dates[idx]
        acc_end = dates[idx + 1]
        is_stub = (has_front_stub and idx == 0) or (has_back_stub and idx == num_periods - 1)
        ref_start, ref_end = _reference_period_for_segment(
            acc_start,
            acc_end,
            idx,
            num_periods,
            has_front_stub,
            has_back_stub,
            step_months,
            anchor_eom,
        )
        pay_date = cal.adjust(acc_end, bond.business_day_convention)
        dcf = year_fraction(
            acc_start,
            acc_end,
            bond.day_count,
            ref_start=ref_start,
            ref_end=ref_end,
            frequency=bond.frequency,
        )

        if bond.coupon_type == CouponType.STEP_UP:
            period_rate = _step_up_rate_for_date(bond, acc_start)
        elif bond.coupon_type == CouponType.FLOATING:
            assert rate_curve is not None
            t1 = (
                0.0
                if acc_start <= val_date
                else year_fraction(
                    val_date,
                    acc_start,
                    bond.day_count,
                    ref_start=ref_start,
                    ref_end=ref_end,
                    frequency=bond.frequency,
                )
            )
            t2 = (
                0.0
                if acc_end <= val_date
                else year_fraction(
                    val_date,
                    acc_end,
                    bond.day_count,
                    ref_start=ref_start,
                    ref_end=ref_end,
                    frequency=bond.frequency,
                )
            )
            fwd = rate_curve.forward_rate(t1, t2)
            period_rate = fwd + bond.spread
        else:
            period_rate = bond.coupon_rate

        coupon_amt = remaining_notional * period_rate * dcf
        principal_amt = principal_repayments[idx]
        total_amt = coupon_amt + principal_amt

        if principal_amt > 0.0 and coupon_amt != 0.0:
            kind = "coupon_and_principal"
        elif principal_amt > 0.0:
            kind = "principal"
        else:
            kind = "coupon"

        cash_flows.append(
            CashFlow(
                period_index=idx,
                accrual_start=acc_start,
                accrual_end=acc_end,
                payment_date=pay_date,
                ref_start=ref_start,
                ref_end=ref_end,
                year_fraction=dcf,
                notional=remaining_notional,
                coupon_rate=period_rate,
                coupon_amount=coupon_amt,
                principal_amount=principal_amt,
                total_amount=total_amt,
                is_stub=is_stub,
                kind=kind,
            )
        )
        remaining_notional = max(0.0, remaining_notional - principal_amt)

    return cash_flows


def truncate_schedule_to_call(
    schedule: list[CashFlow],
    bond: BondTermSheet,
    call_date: date,
    call_price: float,
    calendar: HolidayCalendar | None = None,
) -> list[CashFlow]:
    """Truncate a bond's cash-flow schedule for redemption at call_date.

    call_price is quoted per 100 of face value and scaled to the remaining
    notional at call_date.
    """
    if call_date <= bond.issue_date or call_date > bond.maturity_date:
        raise ValueError(f"call_date ({call_date}) must lie in (issue_date, maturity_date]")
    cal = calendar if calendar is not None else load_calendar(bond.calendar)

    if bond.coupon_type == CouponType.ZERO:
        pay_date = cal.adjust(call_date, bond.business_day_convention)
        dcf = year_fraction(bond.issue_date, call_date, bond.day_count)
        redemption = call_price * (bond.face_value / 100.0)
        return [
            CashFlow(
                period_index=0,
                accrual_start=bond.issue_date,
                accrual_end=call_date,
                payment_date=pay_date,
                ref_start=bond.issue_date,
                ref_end=bond.maturity_date,
                year_fraction=dcf,
                notional=bond.face_value,
                coupon_rate=0.0,
                coupon_amount=0.0,
                principal_amount=redemption,
                total_amount=redemption,
                is_stub=call_date < bond.maturity_date,
                kind="call",
            )
        ]

    truncated: list[CashFlow] = []
    for cf in schedule:
        if cf.accrual_end < call_date:
            truncated.append(cf)
            continue

        redemption = call_price * (cf.notional / 100.0)
        if cf.accrual_end == call_date:
            # Called on a regular coupon date: full coupon plus call price redemption.
            truncated.append(
                cf.model_copy(
                    update={
                        "principal_amount": redemption,
                        "total_amount": cf.coupon_amount + redemption,
                        "kind": "call",
                    }
                )
            )
            break

        # Called strictly inside a coupon period: pay accrued coupon up to call_date + call_price.
        dcf = year_fraction(
            cf.accrual_start,
            call_date,
            bond.day_count,
            ref_start=cf.ref_start,
            ref_end=cf.ref_end,
            frequency=bond.frequency,
        )
        accrued_coupon = cf.notional * cf.coupon_rate * dcf
        pay_date = cal.adjust(call_date, bond.business_day_convention)
        truncated.append(
            CashFlow(
                period_index=cf.period_index,
                accrual_start=cf.accrual_start,
                accrual_end=call_date,
                payment_date=pay_date,
                ref_start=cf.ref_start,
                ref_end=cf.ref_end,
                year_fraction=dcf,
                notional=cf.notional,
                coupon_rate=cf.coupon_rate,
                coupon_amount=accrued_coupon,
                principal_amount=redemption,
                total_amount=accrued_coupon + redemption,
                is_stub=True,
                kind="call",
            )
        )
        break

    return truncated
