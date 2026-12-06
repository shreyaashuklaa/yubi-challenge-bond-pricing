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
    amount: Number(r.amount.toFixed(6)),
  }));

  return (
    <div className="w-full h-[240px]">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 12, left: 10, bottom: 16 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 11, fill: "var(--muted)" }}
            stroke="var(--border)"
            minTickGap={24}
            label={{ value: "Payment Date", position: "insideBottom", offset: -10, fontSize: 11, fill: "var(--muted)" }}
          />
          <YAxis
            tick={{ fontSize: 11, fill: "var(--muted)" }}
            stroke="var(--border)"
            width={62}
            label={{ value: "PV (/100)", angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted)" }}
          />
          <Tooltip
            formatter={(val: number, name: string) => [formatPrice(val), name]}
            contentStyle={{
              backgroundColor: "var(--panel)",
              border: "1px solid var(--border)",
              borderRadius: "4px",
              fontSize: "12px",
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
            }}
          />
          <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
          <Bar dataKey="pv" name="PV (/100)" fill="#1f5fbf" isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
