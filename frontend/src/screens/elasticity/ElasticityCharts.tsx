import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "../../components/StatusViews";
import type { ElasticityCurvePoint, TradeoffPointResponse } from "../../types/api";
import { decimalToPercent, formatDecimal, formatPrice, formatYieldPercent } from "../../utils/format";

const tooltipStyle = {
  backgroundColor: "var(--panel)",
  border: "1px solid var(--border)",
  borderRadius: "4px",
  fontSize: "12px",
  fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
};

interface FitChartProps {
  fittedCurve: ElasticityCurvePoint[];
  observed: Array<{ price: number; volume: number }>;
}

export function DemandFitChart({ fittedCurve, observed }: FitChartProps) {
  const obsByPrice = new Map(observed.map((o) => [o.price, o.volume]));
  const data = fittedCurve.map((pt) => ({
    price: pt.price,
    predicted: pt.predicted_volume,
    ciLower: pt.ci_lower_volume ?? null,
    ciUpper: pt.ci_upper_volume ?? null,
    observed: obsByPrice.get(pt.price) ?? null,
  }));
  for (const o of observed) {
    if (!fittedCurve.some((pt) => Math.abs(pt.price - o.price) < 1e-6)) {
      data.push({
        price: o.price,
        predicted: null as unknown as number,
        ciLower: null,
        ciUpper: null,
        observed: o.volume,
      });
    }
  }
  data.sort((a, b) => a.price - b.price);

  return (
    <div className="panel p-3">
      <div className="text-[13px] font-semibold mb-2">Demand Fit &amp; 95% Confidence Band</div>
      <div className="w-full h-[240px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis
              dataKey="price"
              type="number"
              domain={["dataMin", "dataMax"]}
              tick={{ fontSize: 11, fill: "var(--muted)" }}
              stroke="var(--border)"
              label={{ value: "Price (/100)", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }}
            />
            <YAxis
              tick={{ fontSize: 11, fill: "var(--muted)" }}
              stroke="var(--border)"
              width={58}
              label={{ value: "Volume", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }}
            />
            <Tooltip
              formatter={(val: number, name: string) => [formatDecimal(val, 2), name]}
              labelFormatter={(v) => `Price: ${formatPrice(Number(v))}`}
              contentStyle={tooltipStyle}
            />
            <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
            <Line dataKey="predicted" name="Fitted Volume" stroke="#1f5fbf" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
            <Line dataKey="ciUpper" name="95% CI Upper" stroke="#5f6b76" dot={false} strokeDasharray="4 2" connectNulls isAnimationActive={false} />
            <Line dataKey="ciLower" name="95% CI Lower" stroke="#5f6b76" dot={false} strokeDasharray="4 2" connectNulls isAnimationActive={false} />
            <Scatter dataKey="observed" name="Observed" fill="#b3261e" isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function TradeoffChart({ points }: { points: TradeoffPointResponse[] }) {
  const reachable = points
    .filter((p) => p.reachable && p.ytm !== null)
    .map((p) => ({
      targetRaise: p.target_raise,
      ytmPct: decimalToPercent(p.ytm as number),
      ytmDec: p.ytm as number,
    }));

  if (reachable.length === 0) {
    return <EmptyState message="No reachable target raises to plot." />;
  }

  return (
    <div className="panel p-3">
      <div className="text-[13px] font-semibold mb-2">Issuer Raise vs Yield Trade-Off</div>
      <div className="w-full h-[220px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={reachable} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis
              dataKey="targetRaise"
              tick={{ fontSize: 11, fill: "var(--muted)" }}
              stroke="var(--border)"
              label={{ value: "Target Raise", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }}
            />
            <YAxis
              tick={{ fontSize: 11, fill: "var(--muted)" }}
              stroke="var(--border)"
              width={58}
              label={{ value: "YTM (%)", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }}
            />
            <Tooltip
              formatter={(val: number) => [formatYieldPercent(val / 100), "YTM"]}
              labelFormatter={(v) => `Target: ${formatDecimal(Number(v), 2)}`}
              contentStyle={tooltipStyle}
            />
            <Line dataKey="ytmPct" name="YTM (%)" stroke="#1f5fbf" strokeWidth={2} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
