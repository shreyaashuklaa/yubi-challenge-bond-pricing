import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BondTermSheet, SamplesPayload } from "../../types/api";
import { PricerScreen } from "./PricerScreen";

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
  end_of_month: true,
  stub_convention: "short_front",
};

describe("PricerScreen", () => {
  it("renders valuation output from mocked /price API response", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          valuation_date: "2026-12-05",
          settlement_date: "2026-12-07",
          clean_price: 98.5432,
          dirty_price: 100.321,
          accrued_interest: 1.7778,
          ytm: 0.05,
          macaulay_duration: 2.912,
          modified_duration: 2.841,
          convexity: 9.8765,
          dv01: 0.0285,
          workout_date: "2030-01-15",
          is_called: false,
          price_to_maturity_clean: 98.5432,
        }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <PricerScreen
          termSheet={SAMPLE_BOND}
          onChangeTermSheet={() => {}}
          valuationDate="2026-12-05"
          onChangeValuationDate={() => {}}
          ytmInput={0.05}
          onChangeYtmInput={() => {}}
          rateCurve={null}
          samplesLoading={false}
        />
      </QueryClientProvider>
    );

    expect(screen.getByText("Pick a sample, then click Price bond.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Price bond" }));

    await waitFor(() => {
      expect(screen.getByText("98.5432")).toBeInTheDocument();
    });
    expect(screen.getByText("100.3210")).toBeInTheDocument();
    expect(screen.getByText("1.7778")).toBeInTheDocument();
    expect(screen.getByText("5.0000%")).toBeInTheDocument();
    expect(screen.getByText("2.912")).toBeInTheDocument();
    expect(screen.getByText("2.841")).toBeInTheDocument();
    expect(screen.getByText("0.0285")).toBeInTheDocument();

    vi.unstubAllGlobals();
  });

  it("clears previous sample schedules/rate_curve on sample switch, sends exact 0.051, and shows Clean price (per 100)", async () => {
    const complexSample: BondTermSheet = {
      ...SAMPLE_BOND,
      id: "COMPLEX-1",
      coupon_type: "floating",
      spread: 0.015,
      call_schedule: [{ call_date: "2028-01-15", call_price: 101 }],
      step_up_schedule: [{ effective_date: "2027-01-15", coupon_rate: 0.055 }],
      amortization_schedule: [{ date: "2029-01-15", principal_pct: 0.5 }],
    };
    const plainSample: BondTermSheet = { ...SAMPLE_BOND, id: "PLAIN-2", coupon_type: "fixed" };
    const samplesData: SamplesPayload = {
      valuation_date: "2026-12-05",
      rate_curve: { points: [{ tenor_years: 1, rate: 0.04 }] },
      yields: { "COMPLEX-1": 0.051, "PLAIN-2": 0.04 },
      samples: [complexSample, plainSample],
    };

    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          valuation_date: "2026-12-05",
          settlement_date: "2026-12-07",
          clean_price: 100.0,
          dirty_price: 101.0,
          accrued_interest: 1.0,
          ytm: 0.04,
          macaulay_duration: 2.5,
          modified_duration: 2.4,
          convexity: 8.0,
          dv01: 0.024,
          workout_date: "2030-01-15",
          is_called: false,
          price_to_maturity_clean: 100.0,
        }),
    });
    vi.stubGlobal("fetch", mockFetch);

    function Harness() {
      const [sheet, setSheet] = useState<BondTermSheet>(complexSample);
      const [valDate, setValDate] = useState("2026-12-05");
      const [ytm, setYtm] = useState(0.051);
      return (
        <PricerScreen
          termSheet={sheet}
          onChangeTermSheet={setSheet}
          valuationDate={valDate}
          onChangeValuationDate={setValDate}
          ytmInput={ytm}
          onChangeYtmInput={setYtm}
          rateCurve={samplesData.rate_curve}
          samplesData={samplesData}
          samplesLoading={false}
        />
      );
    }

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <Harness />
      </QueryClientProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Yield from price" }));
    expect(screen.getByLabelText("Clean price (per 100)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Price from yield" }));

    const ytmInputEl = screen.getByLabelText(/Yield to maturity/i) as HTMLInputElement;
    expect(ytmInputEl.value).toBe("5.1");
    fireEvent.change(ytmInputEl, { target: { value: "5.1" } });
    fireEvent.click(screen.getByRole("button", { name: "Price bond" }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(1));
    const firstBodyStr = String((mockFetch.mock.calls[0][1] as RequestInit).body);
    expect(firstBodyStr).not.toContain("0.051000000000000004");
    const firstBody = JSON.parse(firstBodyStr);
    expect(firstBody.ytm).toBe(0.051);
    expect(firstBody.rate_curve).toEqual(samplesData.rate_curve);
    expect(firstBody.term_sheet.call_schedule).toHaveLength(1);

    fireEvent.change(screen.getByLabelText("Sample"), { target: { value: "PLAIN-2" } });
    fireEvent.click(screen.getByRole("button", { name: "Price bond" }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const secondBody = JSON.parse(String((mockFetch.mock.calls[1][1] as RequestInit).body));
    expect(secondBody.term_sheet.id).toBe("PLAIN-2");
    expect(secondBody.rate_curve).toBeNull();
    expect(secondBody.term_sheet.call_schedule).toBeNull();
    expect(secondBody.term_sheet.step_up_schedule).toBeNull();
    expect(secondBody.term_sheet.amortization_schedule).toBeNull();

    vi.unstubAllGlobals();
  });

  it("shows inline valuation_date error when valuationDate is after maturity_date", () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <PricerScreen
          termSheet={SAMPLE_BOND}
          onChangeTermSheet={() => {}}
          valuationDate="2040-01-01"
          onChangeValuationDate={() => {}}
          ytmInput={0.05}
          onChangeYtmInput={() => {}}
          rateCurve={null}
          samplesLoading={false}
        />
      </QueryClientProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Price bond" }));
    expect(screen.getByText("Valuation date cannot be after maturity date")).toBeInTheDocument();
  });
});
