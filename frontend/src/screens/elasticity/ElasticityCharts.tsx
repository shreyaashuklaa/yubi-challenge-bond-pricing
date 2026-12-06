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

const axisTick = { fontSize: 11, fill: "var(--muted)", fontFamily: "IBM Plex Mono, monospace" };
const tooltipStyle = {
  backgroundColor: "var(--sheet)",
  border: "1px solid var(--rule)",
  borderRadius: "3px",
  fontSize: "12px",
  fontFamily: "IBM Plex Mono, monospace",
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
    <div className="sheet-box p-3">
      <div className="text-[13px] font-semibold mb-2">Demand fit &amp; 95% confidence band</div>
      <div className="w-full h-[240px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 12, left: 10, bottom: 24 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--rule)" />
            <XAxis
              dataKey="price"
              type="number"
              domain={["dataMin", "dataMax"]}
              tick={axisTick}
              stroke="var(--rule)"
              label={{ value: "Price (/100)", position: "insideBottom", offset: -4, ...axisTick }}
            />
            <YAxis
              tick={axisTick}
              stroke="var(--rule)"
              width={58}
              label={{ value: "Volume", angle: -90, position: "insideLeft", ...axisTick }}
            />
            <Tooltip
              formatter={(val: number, name: string) => [formatDecimal(val, 2), name]}
              labelFormatter={(v) => `Price: ${formatPrice(Number(v))}`}
              contentStyle={tooltipStyle}
            />
            <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "14px" }} />
            <Line dataKey="predicted" name="Fitted Volume" stroke="var(--accent)" dot={false} strokeWidth={1.5} connectNulls isAnimationActive={false} />
            <Line dataKey="ciUpper" name="95% CI Upper" stroke="var(--muted)" dot={false} strokeWidth={1.5} strokeDasharray="4 2" connectNulls isAnimationActive={false} />
            <Line dataKey="ciLower" name="95% CI Lower" stroke="var(--muted)" dot={false} strokeWidth={1.5} strokeDasharray="4 2" connectNulls isAnimationActive={false} />
            <Scatter dataKey="observed" name="Observed" fill="var(--negative)" isAnimationActive={false} />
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
    <div className="sheet-box p-3">
      <div className="text-[13px] font-semibold mb-2">Issuer raise vs yield trade-off</div>
      <div className="w-full h-[220px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={reachable} margin={{ top: 8, right: 12, left: 10, bottom: 24 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--rule)" />
            <XAxis
              dataKey="targetRaise"
              tick={axisTick}
              stroke="var(--rule)"
              label={{ value: "Target Raise", position: "insideBottom", offset: -4, ...axisTick }}
            />
            <YAxis
              tick={axisTick}
              stroke="var(--rule)"
              width={58}
              label={{ value: "YTM (%)", angle: -90, position: "insideLeft", ...axisTick }}
            />
            <Tooltip
              formatter={(val: number) => [formatYieldPercent(val / 100), "YTM"]}
              labelFormatter={(v) => `Target: ${formatDecimal(Number(v), 2)}`}
              contentStyle={tooltipStyle}
            />
            <Line dataKey="ytmPct" name="YTM (%)" stroke="var(--accent)" strokeWidth={1.5} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
