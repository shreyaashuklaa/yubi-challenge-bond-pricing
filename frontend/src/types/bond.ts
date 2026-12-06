export type CouponType = "zero" | "fixed" | "step_up" | "amortizing" | "floating" | "callable";
export type DayCountConvention =
  | "30/360 US"
  | "30E/360"
  | "ACT/360"
  | "ACT/365"
  | "ACT/ACT ISDA"
  | "ACT/ACT ICMA";
export type BusinessDayConvention =
  | "Unadjusted"
  | "Following"
  | "Modified Following"
  | "Preceding";
export type StubConvention = "short_front" | "long_front" | "short_back" | "long_back";

export interface StepUpEntry {
  effective_date: string;
  coupon_rate: number;
}

export interface AmortizationEntry {
  date: string;
  principal_pct: number;
}

export interface CallScheduleEntry {
  call_date: string;
  call_price: number;
}

export interface RateCurvePoint {
  tenor_years: number;
  rate: number;
}

export interface RateCurve {
  points: RateCurvePoint[];
}

export interface BondTermSheet {
  id: string;
  issuer: string;
  currency: string;
  face_value: number;
  issue_date: string;
  maturity_date: string;
  coupon_type: CouponType;
  coupon_rate: number;
  frequency: number;
  day_count: DayCountConvention;
  business_day_convention: BusinessDayConvention;
  calendar: string;
  settlement_days: number;
  end_of_month?: boolean;
  stub_convention?: StubConvention;
  spread?: number;
  step_up_schedule?: StepUpEntry[] | null;
  amortization_schedule?: AmortizationEntry[] | null;
  call_schedule?: CallScheduleEntry[] | null;
}
