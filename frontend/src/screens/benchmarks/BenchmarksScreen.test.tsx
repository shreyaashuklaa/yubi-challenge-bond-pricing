import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BenchmarksScreen } from "./BenchmarksScreen";

const MOCK_BENCH = {
  seed: 42,
  valuation_date: "2026-12-05",
  total_benchmark_sec: 29.577,
  machine_info: {
    platform: "Windows-11",
    processor: "Intel64",
    cpu_count: 12,
    python_version: "3.12.14",
    numpy_version: "2.5.5",
  },
  single_bond_latency: {
    sample_size: 500,
    price_decimal: { p50_ms: 1.82, p95_ms: 6.65, p99_ms: 9.62 },
    yield_decimal: { p50_ms: 10.97, p95_ms: 42.04, p99_ms: 59.51 },
  },
  throughput: {
    "1000": { price_elapsed_sec: 0.06, price_bonds_per_sec: 16585.9, yield_elapsed_sec: 0.1, yield_bonds_per_sec: 9273.4 },
    "100000": { price_elapsed_sec: 8.81, price_bonds_per_sec: 11352.1, yield_elapsed_sec: 8.6, yield_bonds_per_sec: 11625.0 },
  },
  scalar_vs_vectorized_500: {
    sample_size: 500,
    scalar_price_sec: 1.22,
    vectorized_price_sec: 0.04,
    price_speedup_x: 33.98,
    scalar_yield_sec: 7.42,
    vectorized_yield_sec: 0.04,
    yield_speedup_x: 170.42,
  },
  solver_iterations_100k: { converged: 100000, total: 100000, min: 1, p50: 4, p95: 5, max: 6, mean: 3.728 },
};

describe("BenchmarksScreen", () => {
  it("loads /benchmark and runs /invariants checks on button click", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (url: string) => {
        if (url === "/benchmark") {
          return { ok: true, status: 200, text: async () => JSON.stringify(MOCK_BENCH) };
        }
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              seed: 42,
              valuation_date: "2026-12-05",
              all_passed: true,
              checks: [{ name: "price_yield_round_trip", passed: true, detail: "max_clean_diff=1.0e-12" }],
            }),
        };
      })
    );

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <BenchmarksScreen valuationDate="2026-12-05" />
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("33.98x")).toBeInTheDocument());
    expect(screen.getByText("170.42x")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Run invariant checks" }));
    await waitFor(() => expect(screen.getByText("price_yield_round_trip")).toBeInTheDocument());
    expect(screen.getAllByText("PASS").length).toBeGreaterThanOrEqual(2);

    vi.unstubAllGlobals();
  });

  it('shows "Run make bench first" on 404 from /benchmark', async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        text: async () => JSON.stringify({ detail: "Run make bench first" }),
      })
    );

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <BenchmarksScreen valuationDate="2026-12-05" />
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("Run make bench first")).toBeInTheDocument());
    vi.unstubAllGlobals();
  });
});
