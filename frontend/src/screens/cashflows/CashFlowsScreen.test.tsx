import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BondTermSheet, ScheduleResponse } from "../../types/api";
import { CashFlowsScreen } from "./CashFlowsScreen";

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

const MOCK_SCHEDULE: ScheduleResponse = {
  bond_id: "UST-2030",
  valuation_date: "2026-12-05",
  settlement_date: "2026-12-07",
  ytm_used: 0.05,
  dirty_price: 99.1234,
  rows: [
    {
      period_index: 1,
      accrual_start: "2025-01-15",
      unadjusted_date: "2025-07-15",
      adjusted_date: "2025-07-15",
      year_fraction: 0.5,
      coupon_rate: 0.045,
      coupon_amount: 2.25,
      principal_amount: 0,
      amount: 2.25,
      discount_factor: null,
      pv: null,
      is_future: false,
      is_stub: false,
      kind: "coupon",
    },
    {
      period_index: 2,
      accrual_start: "2026-07-15",
      unadjusted_date: "2027-01-15",
      adjusted_date: "2027-01-15",
      year_fraction: 0.5,
      coupon_rate: 0.045,
      coupon_amount: 2.25,
      principal_amount: 100,
      amount: 102.25,
      discount_factor: 0.969348,
      pv: 99.1234,
      is_future: true,
      is_stub: true,
      kind: "maturity",
    },
  ],
};

describe("CashFlowsScreen", () => {
  it("loads /schedule, filters future periods, and updates with exact 0.051 yield", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () => JSON.stringify(MOCK_SCHEDULE),
    });
    vi.stubGlobal("fetch", mockFetch);

    const onChangeYtm = vi.fn();
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <CashFlowsScreen
          termSheet={SAMPLE_BOND}
          valuationDate="2026-12-05"
          ytmInput={0.05}
          onChangeYtmInput={onChangeYtm}
          rateCurve={null}
        />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText("99.1234").length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getByText("[stub]")).toBeInTheDocument();
    expect(screen.getAllByText("2025-07-15").length).toBe(2);

    fireEvent.click(screen.getByLabelText("Future periods only"));
    expect(screen.queryByText("2025-07-15")).not.toBeInTheDocument();
    expect(screen.getAllByText("2027-01-15").length).toBe(2);

    fireEvent.change(screen.getByLabelText("Discount Yield"), { target: { value: "5.1" } });
    fireEvent.click(screen.getByRole("button", { name: "Update schedule" }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const secondBodyStr = String((mockFetch.mock.calls[1][1] as RequestInit).body);
    expect(secondBodyStr).not.toContain("0.051000000000000004");
    expect(JSON.parse(secondBodyStr).ytm).toBe(0.051);
    expect(onChangeYtm).toHaveBeenCalledWith(0.051);

    vi.unstubAllGlobals();
  });

  it("shows network error banner when /schedule fetch fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <CashFlowsScreen
          termSheet={SAMPLE_BOND}
          valuationDate="2026-12-05"
          ytmInput={0.05}
          onChangeYtmInput={() => {}}
          rateCurve={null}
        />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Cannot reach the server")).toBeInTheDocument();
    });
    vi.unstubAllGlobals();
  });
});
