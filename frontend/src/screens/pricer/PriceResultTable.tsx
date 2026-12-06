import { EmptyState, SectionBox, SignedMono } from "../../components/StatusViews";
import type { PriceResponse } from "../../types/api";
import {
  formatConvexity,
  formatDuration,
  formatDv01,
  formatPrice,
  formatYieldPercent,
  isNegativeValue,
} from "../../utils/format";

export function PriceResultTable({ result }: { result: PriceResponse | null }) {
  if (!result) {
    return <EmptyState message="Pick a sample or paste a term sheet, then click Price bond." />;
  }

  const rows: Array<{ label: string; formatted: string; negative: boolean }> = [
    {
      label: "Clean price (per 100 face)",
      formatted: formatPrice(result.clean_price),
      negative: isNegativeValue(result.clean_price),
    },
    {
      label: "Dirty price (per 100 face)",
      formatted: formatPrice(result.dirty_price),
      negative: isNegativeValue(result.dirty_price),
    },
    {
      label: "Accrued interest (per 100 face)",
      formatted: formatPrice(result.accrued_interest),
      negative: isNegativeValue(result.accrued_interest),
    },
    {
      label: "YTM (street convention, %)",
      formatted: formatYieldPercent(result.ytm),
      negative: isNegativeValue(result.ytm),
    },
    {
      label: "Macaulay duration (yrs)",
      formatted: formatDuration(result.macaulay_duration),
      negative: isNegativeValue(result.macaulay_duration),
    },
    {
      label: "Modified duration (yrs)",
      formatted: formatDuration(result.modified_duration),
      negative: isNegativeValue(result.modified_duration),
    },
    {
      label: "Convexity (yrs^2)",
      formatted: formatConvexity(result.convexity),
      negative: isNegativeValue(result.convexity),
    },
    {
      label: "DV01 (per 100 face / bp)",
      formatted: formatDv01(result.dv01),
      negative: isNegativeValue(result.dv01),
    },
  ];

  return (
    <SectionBox
      title="Valuation Output"
      actions={
        <span className="mono text-[11.5px]" style={{ color: "var(--muted)" }}>
          Settle {result.settlement_date} | Workout {result.workout_date}
          {result.is_called ? " (Call)" : ""}
        </span>
      }
    >
      <table className="data-table">
        <thead>
          <tr>
            <th className="text-left">Measure</th>
            <th className="text-right">Value</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <td>{r.label}</td>
              <td className="text-right">
                <SignedMono text={r.formatted} negative={r.negative} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </SectionBox>
  );
}
