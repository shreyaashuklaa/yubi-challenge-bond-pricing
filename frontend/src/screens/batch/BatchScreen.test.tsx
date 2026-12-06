import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BatchPriceResponse, SamplesPayload } from "../../types/api";
import { BatchScreen } from "./BatchScreen";

const MOCK_SAMPLES: SamplesPayload = {
  valuation_date: "2026-12-05",
  rate_curve: { points: [{ tenor_years: 1, rate: 0.04 }] },
  yields: { "B-1": 0.05, "B-BAD": 0.05 },
  samples: [
    {
      id: "B-1",
      issuer: "Treasury",
      currency: "USD",
      face_value: 1000,
      issue_date: "2024-01-15",
      maturity_date: "2030-01-15",
      coupon_type: "fixed",
      coupon_rate: 0.05,
      frequency: 2,
      day_count: "30/360 US",
      business_day_convention: "Modified Following",
      calendar: "US",
      settlement_days: 1,
    },
    {
      id: "B-BAD",
      issuer: "Old",
      currency: "USD",
      face_value: 1000,
      issue_date: "2010-01-15",
      maturity_date: "2020-01-15",
      coupon_type: "fixed",
      coupon_rate: 0.05,
      frequency: 2,
      day_count: "30/360 US",
      business_day_convention: "Modified Following",
      calendar: "US",
      settlement_days: 1,
    },
  ],
};

const MOCK_BATCH_RES: BatchPriceResponse = {
  valuation_date: "2026-12-05",
  total: 2,
  succeeded: 1,
  failed: 1,
  elapsed_ms: 12.5,
  throughput_bonds_per_sec: 160,
  results: [
    {
      index: 0,
      bond_id: "B-1",
      ok: true,
      error: null,
      clean_price: 99.5,
      dirty_price: 101.2,
      accrued_interest: 1.7,
      ytm: 0.05,
      macaulay_duration: 2.9,
      modified_duration: 2.83,
      convexity: 9.1,
      dv01: 0.0286,
      workout_date: "2030-01-15",
      is_called: false,
    },
    {
      index: 1,
      bond_id: "B-BAD",
      ok: false,
      error: "Bond 'B-BAD' matured on 2020-01-15",
      clean_price: null,
      dirty_price: null,
      accrued_interest: null,
      ytm: null,
      macaulay_duration: null,
      modified_duration: null,
      convexity: null,
      dv01: null,
      workout_date: null,
      is_called: null,
    },
  ],
};

describe("BatchScreen", () => {
  it("runs sample portfolio, renders stats and isolated error list, and filters rows", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        text: async () => JSON.stringify(MOCK_BATCH_RES),
      })
    );

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <BatchScreen
          valuationDate="2026-12-05"
          rateCurve={MOCK_SAMPLES.rate_curve}
          samplesData={MOCK_SAMPLES}
          samplesLoading={false}
        />
      </QueryClientProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Run sample portfolio" }));

    await waitFor(() => expect(screen.getByText(/Per-Bond Errors \(1\)/)).toBeInTheDocument());
    expect(screen.getByText(/Bond 'B-BAD' matured on 2020-01-15/)).toBeInTheDocument();
    expect(screen.getByText("99.5000")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "error" } });
    expect(screen.queryByText("99.5000")).not.toBeInTheDocument();

    vi.unstubAllGlobals();
  });
});
