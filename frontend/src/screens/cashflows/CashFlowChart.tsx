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
import { EmptyState } from "../../components/StatusViews";
import type { ScheduleRowResponse } from "../../types/api";
import { formatPrice } from "../../utils/format";

const axisTick = { fontSize: 11, fill: "var(--muted)", fontFamily: "IBM Plex Mono, monospace" };
const tooltipStyle = {
  backgroundColor: "var(--sheet)",
  border: "1px solid var(--rule)",
  borderRadius: "3px",
  fontSize: "12px",
  fontFamily: "IBM Plex Mono, monospace",
};

interface CashFlowChartProps {
  rows: ScheduleRowResponse[];
}

export function CashFlowChart({ rows }: CashFlowChartProps) {
  if (rows.length === 0) {
    return <EmptyState message="No cash-flow periods match the current filter." />;
  }

  const data = rows.map((r) => ({
    date: r.adjusted_date,
    pv: Number((r.pv ?? 0).toFixed(6)),
  }));

  return (
    <div className="sheet-box p-3">
      <div className="w-full h-[240px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 12, left: 10, bottom: 24 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--rule)" vertical={false} />
            <XAxis
              dataKey="date"
              tick={axisTick}
              stroke="var(--rule)"
              minTickGap={24}
              label={{ value: "Payment Date", position: "insideBottom", offset: -4, ...axisTick }}
            />
            <YAxis
              tick={axisTick}
              stroke="var(--rule)"
              width={62}
              label={{ value: "PV (/100)", angle: -90, position: "insideLeft", ...axisTick }}
            />
            <Tooltip formatter={(val: number, name: string) => [formatPrice(val), name]} contentStyle={tooltipStyle} />
            <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "14px" }} />
            <Bar dataKey="pv" name="PV (/100)" fill="var(--accent)" isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
