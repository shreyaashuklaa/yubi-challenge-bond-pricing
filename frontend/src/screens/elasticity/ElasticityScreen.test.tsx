import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BondTermSheet } from "../../types/api";
import { ElasticityScreen } from "./ElasticityScreen";

const BOND: BondTermSheet = {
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

describe("ElasticityScreen", () => {
  it("fits demand, displays CI/R2/boundary note, and lists unreachable trade-off targets", async () => {
    const mockFetch = vi.fn().mockImplementation(async (url: string) => {
      if (url === "/elasticity/fit") {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              fit: {
                model_type: "constant_elasticity",
                q0: 500,
                p0: 100,
                elasticity: 1.97,
                std_error: 0.04,
                ci_lower: 1.84,
                ci_upper: 2.1,
                r_squared: 0.9988,
                n: 5,
              },
              point_elasticity_at_mean: 1.97,
              arc_elasticity_bounds: 1.97,
              optimal_proceeds: {
                model_type: "constant_elasticity",
                optimal_price: 90.0,
                expected_volume: 615.4,
                max_proceeds_per_100: 55386.0,
                is_interior: false,
                is_flat: false,
                note: "Boundary maximum at lower bound (90.0000) because elasticity > 1.",
              },
              fitted_curve: [
                { price: 90, predicted_volume: 615.4, ci_lower_volume: 605, ci_upper_volume: 626 },
                { price: 110, predicted_volume: 414.2, ci_lower_volume: 405, ci_upper_volume: 424 },
              ],
            }),
        };
      }
      return {
        ok: true,
        status: 200,
        text: async () =>
          JSON.stringify({
            bond_id: "UST-2030",
            valuation_date: "2026-12-05",
            points: [
              { target_raise: 46000, reachable: true, price: 108.5, expected_volume: 423.9, ytm: 0.025, message: "OK" },
              { target_raise: 60000, reachable: false, price: null, expected_volume: null, ytm: null, message: "Exceeds max proceeds" },
            ],
            unreachable_targets: [60000],
          }),
      };
    });
    vi.stubGlobal("fetch", mockFetch);

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <ElasticityScreen termSheet={BOND} valuationDate="2026-12-05" rateCurve={null} />
      </QueryClientProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Fit demand" }));
    await waitFor(() => expect(screen.getByText(/Boundary maximum at lower bound/)).toBeInTheDocument());
    expect(screen.getByText(/0\.9988 \/ 5/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Compute trade-off curve" }));
    await waitFor(() => expect(screen.getByText(/Unreachable targets: 60,000\.00/)).toBeInTheDocument());

    vi.unstubAllGlobals();
  });
});
