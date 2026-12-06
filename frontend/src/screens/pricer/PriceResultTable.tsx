import { ErrorBanner, SignedMono } from "../../components/StatusViews";
import type { PriceResponse } from "../../types/api";
import {
  formatConvexity,
  formatDuration,
  formatDv01,
  formatPrice,
  formatYieldPercent,
  isNegativeValue,
} from "../../utils/format";

interface PriceResultTableProps {
  result: PriceResponse | null;
  isLoading?: boolean;
  errorMsg?: string | null;
  onRetry?: () => void;
}

export function PriceResultTable({ result, isLoading = false, errorMsg, onRetry }: PriceResultTableProps) {
  const cleanText = result ? formatPrice(result.clean_price) : "—";
  const ytmText = result ? formatYieldPercent(result.ytm) : "—";
  const cleanNeg = result ? isNegativeValue(result.clean_price) : false;
  const ytmNeg = result ? isNegativeValue(result.ytm) : false;

  const rows: Array<{ label: string; formatted: string; negative: boolean }> = [
    {
      label: "Dirty price (per 100 face)",
      formatted: result ? formatPrice(result.dirty_price) : "—",
      negative: result ? isNegativeValue(result.dirty_price) : false,
    },
    {
      label: "Accrued interest (per 100 face)",
      formatted: result ? formatPrice(result.accrued_interest) : "—",
      negative: result ? isNegativeValue(result.accrued_interest) : false,
    },
    {
      label: "Macaulay duration (yrs)",
      formatted: result ? formatDuration(result.macaulay_duration) : "—",
      negative: result ? isNegativeValue(result.macaulay_duration) : false,
    },
    {
      label: "Modified duration (yrs)",
      formatted: result ? formatDuration(result.modified_duration) : "—",
      negative: result ? isNegativeValue(result.modified_duration) : false,
    },
    {
      label: "Convexity (yrs^2)",
      formatted: result ? formatConvexity(result.convexity) : "—",
      negative: result ? isNegativeValue(result.convexity) : false,
    },
    {
      label: "DV01 (per 100 face / bp)",
      formatted: result ? formatDv01(result.dv01) : "—",
      negative: result ? isNegativeValue(result.dv01) : false,
    },
  ];

  return (
    <div className={`sheet-box p-4 ${isLoading ? "opacity-60" : ""}`}>
      {errorMsg ? (
        <div className="mb-2">
          <ErrorBanner message={errorMsg} onRetry={onRetry} />
        </div>
      ) : null}

      {!result && !errorMsg ? (
        <div className="text-[12.5px] mb-3" style={{ color: "var(--muted)" }}>
          Pick a sample, then click Price bond.
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-4 pb-3 mb-3" style={{ borderBottom: "1px solid var(--rule)" }}>
        <div>
          <div className="text-[12px] mb-1" style={{ color: "var(--muted)" }}>Clean price per 100</div>
          <div
            className="text-[24px] font-semibold mono leading-tight"
            style={{ color: cleanNeg ? "var(--negative)" : "var(--ink)" }}
          >
            {cleanText}
          </div>
        </div>
        <div>
          <div className="text-[12px] mb-1" style={{ color: "var(--muted)" }}>YTM %</div>
          <div
            className="text-[24px] font-semibold mono leading-tight"
            style={{ color: ytmNeg ? "var(--negative)" : "var(--ink)" }}
          >
            {ytmText}
          </div>
        </div>
      </div>

      {result ? (
        <div className="mono text-[11.5px] mb-2" style={{ color: "var(--muted)" }}>
          Settle {result.settlement_date} | Workout {result.workout_date}
          {result.is_called ? " (Call)" : ""}
        </div>
      ) : null}

      <table className="data-table">
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <td style={{ color: "var(--muted)" }}>{r.label}</td>
              <td className="num">
                <SignedMono text={r.formatted} negative={r.negative} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
