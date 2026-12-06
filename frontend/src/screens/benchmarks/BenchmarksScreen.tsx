import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, fetchBenchmark, fetchInvariants } from "../../api/client";
import { EmptyState, ErrorBanner, InlineSpinner, SectionBox } from "../../components/StatusViews";
import { formatCount, formatDecimal } from "../../utils/format";

const tooltipStyle = {
  backgroundColor: "var(--panel)",
  border: "1px solid var(--border)",
  borderRadius: "4px",
  fontSize: "12px",
  fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
};

interface BenchmarksScreenProps {
  valuationDate: string;
}

export function BenchmarksScreen({ valuationDate }: BenchmarksScreenProps) {
  const benchQuery = useQuery({
    queryKey: ["benchmark"],
    queryFn: fetchBenchmark,
    retry: false,
  });

  const invMutation = useMutation({
    mutationFn: () => fetchInvariants(valuationDate),
  });

  const b = benchQuery.data ?? null;
  const throughputData = b
    ? Object.entries(b.throughput).map(([size, row]) => ({
        size,
        priceBps: row.price_bonds_per_sec,
        yieldBps: row.yield_bonds_per_sec,
      }))
    : [];

  const latencyData = b
    ? [
        { pct: "p50", priceMs: b.single_bond_latency.price_decimal.p50_ms, yieldMs: b.single_bond_latency.yield_decimal.p50_ms },
        { pct: "p95", priceMs: b.single_bond_latency.price_decimal.p95_ms, yieldMs: b.single_bond_latency.yield_decimal.p95_ms },
        { pct: "p99", priceMs: b.single_bond_latency.price_decimal.p99_ms, yieldMs: b.single_bond_latency.yield_decimal.p99_ms },
      ]
    : [];

  const benchErr = benchQuery.isError ? benchQuery.error : null;
  const benchErrMsg = benchErr instanceof ApiError
    ? (benchErr.status === 404
        ? "Run make bench first"
        : benchErr.isNetworkError
          ? "Cannot reach the server"
          : benchErr.message)
    : (benchErr instanceof Error ? benchErr.message : null);

  const invErr = invMutation.isError ? invMutation.error : null;
  const invErrMsg = invErr instanceof ApiError
    ? (invErr.isNetworkError ? "Cannot reach the server" : invErr.message)
    : (invErr instanceof Error ? invErr.message : null);

  return (
    <div className="space-y-4">
      <SectionBox
        title="Engine Benchmarks"
        actions={
          <button type="button" className="btn-secondary text-[12px]" onClick={() => void benchQuery.refetch()}>
            Refresh
          </button>
        }
      >
        {benchQuery.isFetching ? <InlineSpinner label="Loading benchmark results..." /> : null}
        {benchErrMsg ? <ErrorBanner message={benchErrMsg} onRetry={() => void benchQuery.refetch()} /> : null}

        {b ? (
          <div className="space-y-4">
            <div className="text-[12px] mono p-2.5 panel-subtle">
              seed={b.seed} · val_date={b.valuation_date} · {b.machine_info.platform} · {b.machine_info.cpu_count} CPUs · Python {b.machine_info.python_version} · NumPy {b.machine_info.numpy_version} · total {b.total_benchmark_sec.toFixed(3)}s
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3 panel-subtle">
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Price Speedup (500)</div>
                <div className="text-[13px] font-medium mono">{b.scalar_vs_vectorized_500.price_speedup_x.toFixed(2)}x</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Yield Speedup (500)</div>
                <div className="text-[13px] font-medium mono">{b.scalar_vs_vectorized_500.yield_speedup_x.toFixed(2)}x</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>100k Converged</div>
                <div className="text-[13px] font-medium mono">
                  {formatCount(b.solver_iterations_100k.converged)} / {formatCount(b.solver_iterations_100k.total)}
                </div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Solver Iters (mean / max)</div>
                <div className="text-[13px] font-medium mono">
                  {formatDecimal(b.solver_iterations_100k.mean, 3)} / {b.solver_iterations_100k.max}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="panel p-3">
                <div className="text-[13px] font-semibold mb-2">Vectorized Throughput (bonds/s)</div>
                <div className="w-full h-[220px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={throughputData} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                      <XAxis dataKey="size" tick={{ fontSize: 11, fill: "var(--muted)" }} stroke="var(--border)" label={{ value: "Batch Size", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }} />
                      <YAxis tick={{ fontSize: 11, fill: "var(--muted)" }} stroke="var(--border)" width={64} label={{ value: "Bonds/sec", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }} />
                      <Tooltip formatter={(v: number, n: string) => [formatCount(v), n]} contentStyle={tooltipStyle} />
                      <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                      <Bar dataKey="priceBps" name="Price (bonds/s)" fill="#1f5fbf" isAnimationActive={false} />
                      <Bar dataKey="yieldBps" name="Yield (bonds/s)" fill="#4e79a7" isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="panel p-3">
                <div className="text-[13px] font-semibold mb-2">Scalar Decimal Latency (ms)</div>
                <div className="w-full h-[220px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={latencyData} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                      <XAxis dataKey="pct" tick={{ fontSize: 11, fill: "var(--muted)" }} stroke="var(--border)" label={{ value: "Percentile", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }} />
                      <YAxis tick={{ fontSize: 11, fill: "var(--muted)" }} stroke="var(--border)" width={58} label={{ value: "ms", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }} />
                      <Tooltip formatter={(v: number, n: string) => [formatDecimal(v, 3), n]} contentStyle={tooltipStyle} />
                      <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                      <Bar dataKey="priceMs" name="Price (ms)" fill="#1f5fbf" isAnimationActive={false} />
                      <Bar dataKey="yieldMs" name="Yield (ms)" fill="#4e79a7" isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </SectionBox>

      <SectionBox
        title="Mathematical Invariant Suite"
        actions={
          <button
            type="button"
            className="btn-primary text-[12px]"
            disabled={invMutation.isPending}
            onClick={() => invMutation.mutate()}
          >
            Run invariant checks
          </button>
        }
      >
        {invMutation.isPending ? <InlineSpinner label="Running 100-bond invariant suite..." /> : null}
        {invErrMsg ? <div className="mb-3"><ErrorBanner message={invErrMsg} /></div> : null}

        {invMutation.data ? (
          <div className="space-y-3">
            <div className="text-[12.5px] mono">
              seed={invMutation.data.seed} · val_date={invMutation.data.valuation_date} · overall:{" "}
              <strong style={{ color: invMutation.data.all_passed ? "var(--accent)" : "var(--danger)" }}>
                {invMutation.data.all_passed ? "PASS" : "FAIL"}
              </strong>
            </div>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Check</th>
                    <th>Status</th>
                    <th>Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {invMutation.data.checks.map((c) => (
                    <tr key={c.name}>
                      <td className="mono">{c.name}</td>
                      <td className="mono font-semibold" style={{ color: c.passed ? "var(--accent)" : "var(--danger)" }}>
                        {c.passed ? "PASS" : "FAIL"}
                      </td>
                      <td className="mono text-[12px]">{c.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : !invMutation.isPending && !invErrMsg ? (
          <EmptyState message='Click "Run invariant checks" to verify round-trip, par, monotonicity, and scalar/batch parity.' />
        ) : null}
      </SectionBox>
    </div>
  );
}
