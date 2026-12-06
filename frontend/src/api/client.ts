import type {
  BatchPriceResponse,
  BenchmarkPayload,
  BondTermSheet,
  ElasticityCurveResponse,
  ElasticityFitResponse,
  FittedDemandSpec,
  InvariantsPayload,
  PriceResponse,
  RateCurve,
  RiskResponse,
  SamplesPayload,
  ScheduleResponse,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  isNetworkError: boolean;
  fieldErrors: Array<{ field: string; message: string }>;

  constructor(
    status: number,
    message: string,
    fieldErrors: Array<{ field: string; message: string }> = [],
    isNetworkError = false
  ) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
    this.isNetworkError = isNetworkError;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server", [], true);
  }

  const text = await res.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new ApiError(res.status, text);
    }
  }

  if (!res.ok) {
    if (parsed && typeof parsed === "object") {
      const obj = parsed as Record<string, unknown>;
      if (Array.isArray(obj.detail)) {
        const errs = obj.detail.map((item) => {
          const e = item as Record<string, unknown>;
          return {
            field: String(e.field ?? "input"),
            message: String(e.message ?? "Invalid value"),
          };
        });
        const msg =
          typeof obj.message === "string"
            ? obj.message
            : errs.map((e) => e.message).join("; ");
        throw new ApiError(res.status, msg, errs);
      }
      if (typeof obj.detail === "string") {
        throw new ApiError(res.status, obj.detail);
      }
    }
    throw new ApiError(res.status, `Request failed with status ${res.status}`);
  }

  return parsed as T;
}

export function fetchSamples(): Promise<SamplesPayload> {
  return requestJson<SamplesPayload>("/samples");
}

export function postPrice(payload: {
  term_sheet: BondTermSheet;
  valuation_date: string;
  ytm?: number;
  clean_price?: number;
  rate_curve?: RateCurve | null;
}): Promise<PriceResponse> {
  return requestJson<PriceResponse>("/price", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postSchedule(payload: {
  term_sheet: BondTermSheet;
  valuation_date: string;
  ytm?: number;
  rate_curve?: RateCurve | null;
}): Promise<ScheduleResponse> {
  return requestJson<ScheduleResponse>("/schedule", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postRisk(payload: {
  term_sheet: BondTermSheet;
  valuation_date: string;
  ytm: number;
  shift_bps?: number;
  bump_bps?: number;
  y_min?: number;
  y_max?: number;
  curve_points?: number;
  rate_curve?: RateCurve | null;
}): Promise<RiskResponse> {
  return requestJson<RiskResponse>("/risk", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postBatch(payload: {
  valuation_date: string;
  bonds: Array<Record<string, unknown>>;
  yields: unknown[];
  rate_curve?: RateCurve | null;
  chunk_size?: number;
}): Promise<BatchPriceResponse> {
  return requestJson<BatchPriceResponse>("/price/batch", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postElasticityFit(payload: {
  prices: number[];
  volumes: number[];
  model: "constant_elasticity" | "linear";
  p0?: number;
  price_range?: [number, number];
}): Promise<ElasticityFitResponse> {
  return requestJson<ElasticityFitResponse>("/elasticity/fit", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postElasticityCurve(payload: {
  demand: FittedDemandSpec;
  term_sheet: BondTermSheet;
  valuation_date: string;
  target_raises: number[];
  price_range?: [number, number];
  rate_curve?: RateCurve | null;
}): Promise<ElasticityCurveResponse> {
  return requestJson<ElasticityCurveResponse>("/elasticity/curve", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchBenchmark(): Promise<BenchmarkPayload> {
  return requestJson<BenchmarkPayload>("/benchmark");
}

export function fetchHealth(): Promise<{ status: string; version: string }> {
  return requestJson<{ status: string; version: string }>("/health");
}

export function fetchInvariants(valuationDate?: string): Promise<InvariantsPayload> {
  const query = valuationDate ? `?valuation_date=${encodeURIComponent(valuationDate)}` : "";
  return requestJson<InvariantsPayload>(`/invariants${query}`);
}
