import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BondTermSheet, RiskResponse } from "../../types/api";
import { RiskScreen } from "./RiskScreen";

const SAMPLE_BOND: BondTermSheet = {
  id: "UST-2030",
  issuer: "US Treasury",
  currency: "USD",
  face_value: 1000,
  issue_date: "2025-01-15",
  maturity_date: "2030-01-15",
  coupon_type: "fixed",
  coupon_rate: 0.045,
  frequency: 2,
  day_count: "ACT/ACT ICMA",
  business_day_convention: "Modified Following",
  calendar: "US",
  settlement_days: 1,
};

function makeRiskResponse(shiftBps: number): RiskResponse {
  const shift = shiftBps / 10000;
  const clean = 98.5 - shift * 300;
  return {
    valuation_date: "2026-12-05",
    settlement_date: "2026-12-07",
    effective_ytm: 0.05 + shift,
    clean_price: clean,
    dirty_price: clean + 1.5,
    accrued_interest: 1.5,
    effective_duration: 2.95,
    effective_convexity: 9.8,
    effective_dv01: 0.029,
    workout_date_base: "2030-01-15",
    workout_date_up: "2030-01-15",
    workout_date_down: "2030-01-15",
    is_called_base: false,
    key_rate_durations: [
      { tenor_years: 1, duration: 0.25, dv01: 0.0025 },
      { tenor_years: 5, duration: 2.7, dv01: 0.0265 },
    ],
    total_krd: 2.95,
    price_yield_curve: [
      { ytm: 0.02, clean_price: 107.5, dirty_price: 109.0 },
      { ytm: 0.05, clean_price: 98.5, dirty_price: 100.0 },
      { ytm: 0.08, clean_price: 90.1, dirty_price: 91.6 },
    ],
  };
}

describe("RiskScreen", () => {
  it("loads /risk, debounces 250ms parallel slider, and displays KRD and repriced delta", async () => {
    const mockFetch = vi.fn().mockImplementation(async (_url, init) => {
      const body = JSON.parse(String((init as RequestInit).body));
      return {
        ok: true,
        status: 200,
        text: async () => JSON.stringify(makeRiskResponse(body.shift_bps ?? 0)),
      };
    });
    vi.stubGlobal("fetch", mockFetch);

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <RiskScreen
          termSheet={SAMPLE_BOND}
          valuationDate="2026-12-05"
          ytmInput={0.05}
          onChangeYtmInput={() => {}}
          rateCurve={null}
        />
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText(/Price-yield curve/i)).toBeInTheDocument());
    expect(screen.getByText("2.700")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Parallel Yield Shift"), { target: { value: "50" } });
    expect(mockFetch).toHaveBeenCalledTimes(1);

    await act(async () => {
      await new Promise((r) => setTimeout(r, 300));
    });

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const shiftedBody = JSON.parse(String((mockFetch.mock.calls[1][1] as RequestInit).body));
    expect(shiftedBody.shift_bps).toBe(50);
    await waitFor(() => expect(screen.getAllByText("-1.5000").length).toBeGreaterThanOrEqual(1));

    vi.unstubAllGlobals();
  });
});
