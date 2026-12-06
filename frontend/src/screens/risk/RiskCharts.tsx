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

const tooltipStyle = {
  backgroundColor: "var(--panel)",
  border: "1px solid var(--border)",
  borderRadius: "4px",
  fontSize: "12px",
  fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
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
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="panel p-3">
        <div className="text-[13px] font-semibold mb-2">Price-Yield Curve</div>
        <div className="w-full h-[240px]">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={curveData} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
              <XAxis
                dataKey="ytmPct"
                type="number"
                domain={["dataMin", "dataMax"]}
                tick={{ fontSize: 11, fill: "var(--muted)" }}
                stroke="var(--border)"
                label={{ value: "Yield (%)", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }}
              />
              <YAxis
                tick={{ fontSize: 11, fill: "var(--muted)" }}
                stroke="var(--border)"
                width={58}
                label={{ value: "Price (/100)", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }}
              />
              <Tooltip
                labelFormatter={(v) => `YTM: ${Number(v).toFixed(4)}%`}
                formatter={(val: number, name: string) => [formatPrice(val), name]}
                contentStyle={tooltipStyle}
              />
              <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
              <Line dataKey="clean" name="Clean Price" stroke="#1f5fbf" dot={false} strokeWidth={2} isAnimationActive={false} />
              <Line dataKey="dirty" name="Dirty Price" stroke="#5f6b76" dot={false} strokeWidth={1.5} strokeDasharray="4 2" isAnimationActive={false} />
              <ReferenceDot x={currentX} y={cleanPrice} r={4} fill="#b3261e" stroke="#ffffff" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel p-3">
        <div className="text-[13px] font-semibold mb-2">Key-Rate Durations</div>
        <div className="w-full h-[240px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={krdData} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="tenor"
                tick={{ fontSize: 11, fill: "var(--muted)" }}
                stroke="var(--border)"
                label={{ value: "Tenor (yrs)", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }}
              />
              <YAxis
                tick={{ fontSize: 11, fill: "var(--muted)" }}
                stroke="var(--border)"
                width={58}
                label={{ value: "KRD (yrs)", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }}
              />
              <Tooltip
                formatter={(val: number) => [formatDuration(val), "KRD (yrs)"]}
                contentStyle={tooltipStyle}
              />
              <Bar dataKey="duration" name="KRD (yrs)" fill="#1f5fbf" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
