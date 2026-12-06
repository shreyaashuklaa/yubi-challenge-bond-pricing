import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { KeyRateDurationItem, PriceYieldPoint } from "../../types/api";
import { decimalToPercent, formatDuration, formatPrice } from "../../utils/format";

interface RiskChartsProps {
  curve: PriceYieldPoint[];
  effectiveYtm: number;
  cleanPrice: number;
  keyRateDurations: KeyRateDurationItem[];
}

const axisTick = { fontSize: 11, fill: "var(--muted)", fontFamily: "IBM Plex Mono, monospace" };
const tooltipStyle = {
  backgroundColor: "var(--sheet)",
  border: "1px solid var(--rule)",
  borderRadius: "3px",
  fontSize: "12px",
  fontFamily: "IBM Plex Mono, monospace",
};

export function RiskCharts({
  curve,
  effectiveYtm,
  cleanPrice,
  keyRateDurations,
}: RiskChartsProps) {
  const curveData = curve.map((pt) => ({
    ytmPct: decimalToPercent(pt.ytm),
    clean: pt.clean_price,
    dirty: pt.dirty_price,
  }));
  const krdData = keyRateDurations.map((k) => ({
    tenor: `${k.tenor_years}y`,
    duration: k.duration,
  }));
  const currentX = decimalToPercent(effectiveYtm);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="sheet-box p-3">
        <div className="text-[13px] font-semibold mb-2">Price-yield curve</div>
        <div className="w-full h-[240px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={curveData} margin={{ top: 8, right: 12, left: 10, bottom: 24 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--rule)" />
              <XAxis
                dataKey="ytmPct"
                type="number"
                domain={["dataMin", "dataMax"]}
                tick={axisTick}
                stroke="var(--rule)"
                label={{ value: "Yield (%)", position: "insideBottom", offset: -4, ...axisTick }}
              />
              <YAxis
                tick={axisTick}
                stroke="var(--rule)"
                width={58}
                label={{ value: "Price (/100)", angle: -90, position: "insideLeft", ...axisTick }}
              />
              <Tooltip
                labelFormatter={(v) => `YTM: ${Number(v).toFixed(4)}%`}
                formatter={(val: number, name: string) => [formatPrice(val), name]}
                contentStyle={tooltipStyle}
              />
              <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "14px" }} />
              <Line dataKey="clean" name="Clean Price" stroke="var(--accent)" dot={false} strokeWidth={1.5} isAnimationActive={false} />
              <Line dataKey="dirty" name="Dirty Price" stroke="var(--muted)" dot={false} strokeWidth={1.5} strokeDasharray="4 2" isAnimationActive={false} />
              <ReferenceDot x={currentX} y={cleanPrice} r={4} fill="var(--negative)" stroke="var(--sheet)" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="sheet-box p-3">
        <div className="text-[13px] font-semibold mb-2">Key-rate durations</div>
        <div className="w-full h-[240px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={krdData} margin={{ top: 8, right: 12, left: 10, bottom: 24 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--rule)" vertical={false} />
              <XAxis
                dataKey="tenor"
                tick={axisTick}
                stroke="var(--rule)"
                label={{ value: "Tenor (yrs)", position: "insideBottom", offset: -4, ...axisTick }}
              />
              <YAxis
                tick={axisTick}
                stroke="var(--rule)"
                width={58}
                label={{ value: "KRD (yrs)", angle: -90, position: "insideLeft", ...axisTick }}
              />
              <Tooltip formatter={(val: number) => [formatDuration(val), "KRD (yrs)"]} contentStyle={tooltipStyle} />
              <Bar dataKey="duration" name="KRD (yrs)" fill="var(--accent)" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
