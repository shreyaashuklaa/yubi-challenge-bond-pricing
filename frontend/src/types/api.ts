import type { BondTermSheet, RateCurve } from "./bond";

export type {
  AmortizationEntry,
  BondTermSheet,
  BusinessDayConvention,
  CallScheduleEntry,
  CouponType,
  DayCountConvention,
  RateCurve,
  RateCurvePoint,
  StepUpEntry,
  StubConvention,
} from "./bond";

export interface PriceResponse {
  valuation_date: string;
  settlement_date: string;
  clean_price: number;
  dirty_price: number;
  accrued_interest: number;
  ytm: number;
  macaulay_duration: number;
  modified_duration: number;
  convexity: number;
  dv01: number;
  workout_date: string;
  is_called: boolean;
  price_to_maturity_clean: number;
}

export interface BatchBondItemResponse {
  index: number;
  bond_id: string;
  ok: boolean;
  error: string | null;
  clean_price: number | null;
  dirty_price: number | null;
  accrued_interest: number | null;
  ytm: number | null;
  macaulay_duration: number | null;
  modified_duration: number | null;
  convexity: number | null;
  dv01: number | null;
  workout_date: string | null;
  is_called: boolean | null;
}

export interface BatchPriceResponse {
  valuation_date: string;
  total: number;
  succeeded: number;
  failed: number;
  elapsed_ms: number;
  throughput_bonds_per_sec: number;
  results: BatchBondItemResponse[];
}

export interface ScheduleRowResponse {
  period_index: number;
  accrual_start: string;
  unadjusted_date: string;
  adjusted_date: string;
  year_fraction: number;
  coupon_rate: number;
  coupon_amount: number;
  principal_amount: number;
  amount: number;
  discount_factor: number | null;
  pv: number | null;
  is_future: boolean;
  is_stub: boolean;
  kind: string;
}

export interface ScheduleResponse {
  bond_id: string;
  valuation_date: string;
  settlement_date: string;
  ytm_used: number;
  dirty_price: number | null;
  rows: ScheduleRowResponse[];
}

export interface KeyRateDurationItem {
  tenor_years: number;
  duration: number;
  dv01: number;
}

export interface PriceYieldPoint {
  ytm: number;
  clean_price: number;
  dirty_price: number;
}

export interface RiskResponse {
  valuation_date: string;
  settlement_date: string;
  effective_ytm: number;
  clean_price: number;
  dirty_price: number;
  accrued_interest: number;
  effective_duration: number;
  effective_convexity: number;
  effective_dv01: number;
  workout_date_base: string;
  workout_date_up: string;
  workout_date_down: string;
  is_called_base: boolean;
  key_rate_durations: KeyRateDurationItem[];
  total_krd: number;
  price_yield_curve: PriceYieldPoint[];
}

export interface FittedDemandSpec {
  model_type: "constant_elasticity" | "linear";
  q0?: number | null;
  p0?: number | null;
  elasticity?: number | null;
  std_error?: number | null;
  ci_lower?: number | null;
  ci_upper?: number | null;
  a?: number | null;
  b?: number | null;
  se_a?: number | null;
  se_b?: number | null;
  r_squared: number;
  n: number;
}

export interface OptimalProceedsResponse {
  model_type: string;
  optimal_price: number;
  expected_volume: number;
  max_proceeds_per_100: number;
  is_interior: boolean;
  is_flat: boolean;
  note: string;
}

export interface ElasticityCurvePoint {
  price: number;
  predicted_volume: number;
  ci_lower_volume?: number | null;
  ci_upper_volume?: number | null;
}

export interface ElasticityFitResponse {
  fit: FittedDemandSpec;
  point_elasticity_at_mean: number;
  arc_elasticity_bounds: number;
  optimal_proceeds: OptimalProceedsResponse;
  fitted_curve: ElasticityCurvePoint[];
}

export interface TradeoffPointResponse {
  target_raise: number;
  reachable: boolean;
  price: number | null;
  expected_volume: number | null;
  ytm: number | null;
  message: string;
}

export interface ElasticityCurveResponse {
  bond_id: string;
  valuation_date: string;
  points: TradeoffPointResponse[];
  unreachable_targets: number[];
}

export interface SamplesPayload {
  valuation_date: string;
  rate_curve: RateCurve;
  yields: Record<string, number>;
  samples: BondTermSheet[];
}

export interface InvariantCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface InvariantsPayload {
  seed: number;
  valuation_date: string;
  all_passed: boolean;
  checks: InvariantCheck[];
}

export interface BenchmarkPayload {
  seed: number;
  valuation_date: string;
  total_benchmark_sec: number;
  machine_info: {
    platform: string;
    processor: string;
    cpu_count: number;
    python_version: string;
    numpy_version: string;
  };
  single_bond_latency: {
    sample_size: number;
    price_decimal: { p50_ms: number; p95_ms: number; p99_ms: number };
    yield_decimal: { p50_ms: number; p95_ms: number; p99_ms: number };
  };
  throughput: Record<
    string,
    {
      price_elapsed_sec: number;
      price_bonds_per_sec: number;
      yield_elapsed_sec: number;
      yield_bonds_per_sec: number;
    }
  >;
  scalar_vs_vectorized_500: {
    sample_size: number;
    scalar_price_sec: number;
    vectorized_price_sec: number;
    price_speedup_x: number;
    scalar_yield_sec: number;
    vectorized_yield_sec: number;
    yield_speedup_x: number;
  };
  solver_iterations_100k: {
    converged: number;
    total: number;
    min: number;
    p50: number;
    p95: number;
    max: number;
    mean: number;
  };
}
