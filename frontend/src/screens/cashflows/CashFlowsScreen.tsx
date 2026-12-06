import React, { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, postSchedule } from "../../api/client";
import {
  EmptyState,
  ErrorBanner,
  InlineSpinner,
  SectionBox,
  SignedMono,
} from "../../components/StatusViews";
import type { BondTermSheet, RateCurve, ScheduleRowResponse } from "../../types/api";
import { scheduleToCsv } from "../../utils/csv";
import {
  decimalToPercent, formatCount, formatDecimal, formatPrice, formatYieldPercent, isNegativeValue, percentToDecimal,
} from "../../utils/format";
import { validateTermSheet } from "../../utils/validation";
import { CashFlowChart } from "./CashFlowChart";

interface CashFlowsScreenProps {
  termSheet: BondTermSheet;
  valuationDate: string;
  ytmInput: number;
  onChangeYtmInput: (y: number) => void;
  rateCurve: RateCurve | null;
}

function downloadCsv(filename: string, csvText: string) {
  const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function CashFlowsScreen(props: CashFlowsScreenProps) {
  const { termSheet, valuationDate, ytmInput, onChangeYtmInput, rateCurve } = props;
  const [yieldPct, setYieldPct] = useState(() => String(decimalToPercent(ytmInput)));
  const [committedYtm, setCommittedYtm] = useState<number>(ytmInput);
  const [onlyFuture, setOnlyFuture] = useState(false);
  const [inputError, setInputError] = useState<string | null>(null);

  useEffect(() => {
    setYieldPct(String(decimalToPercent(ytmInput)));
    setCommittedYtm(ytmInput);
  }, [ytmInput]);

  const sheetErrors = validateTermSheet(termSheet, valuationDate);
  const firstSheetError = Object.values(sheetErrors)[0] ?? null;
  const activeCurve = termSheet.coupon_type === "floating" ? rateCurve : null;
  const canQuery = firstSheetError === null && Number.isFinite(committedYtm);

  const scheduleQuery = useQuery({
    queryKey: ["schedule", termSheet, valuationDate, committedYtm, activeCurve],
    queryFn: () =>
      postSchedule({
        term_sheet: termSheet,
        valuation_date: valuationDate,
        ytm: committedYtm,
        rate_curve: activeCurve,
      }),
    enabled: canQuery,
    retry: false,
  });

  function handleApplyYield(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = yieldPct.trim();
    const parsed = Number(trimmed);
    if (!trimmed || !Number.isFinite(parsed)) {
      setInputError("Discount yield (%) must be a finite number");
      return;
    }
    const dec = percentToDecimal(parsed);
    setInputError(null);
    setCommittedYtm(dec);
    onChangeYtmInput(dec);
  }

  const data = scheduleQuery.data ?? null;
  const rows: ScheduleRowResponse[] = data?.rows ?? [];
  const visibleRows = onlyFuture ? rows.filter((r) => r.is_future) : rows;
  const futureCount = rows.filter((r) => r.is_future).length;
  const totalFuturePv = rows.reduce((acc, r) => acc + (r.is_future && r.pv !== null ? r.pv : 0), 0);

  const apiErr = scheduleQuery.isError ? scheduleQuery.error : null;
  const apiErrMsg = apiErr instanceof ApiError
    ? (apiErr.isNetworkError ? "Cannot reach the server" : apiErr.message)
    : (apiErr instanceof Error ? apiErr.message : null);

  return (
    <div className="space-y-4">
      <SectionBox
        title="Cash Flow Schedule"
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-[12px] mono" style={{ color: "var(--muted)" }}>
              {termSheet.id} · {termSheet.coupon_type} · {termSheet.day_count} · freq {termSheet.frequency}
            </span>
            <button
              type="button"
              className="btn-secondary text-[12px]"
              disabled={visibleRows.length === 0}
              onClick={() => downloadCsv(`${data?.bond_id ?? termSheet.id}-schedule.csv`, scheduleToCsv(visibleRows))}
            >
              Export CSV
            </button>
          </div>
        }
      >
        <form onSubmit={handleApplyYield} className="flex flex-wrap items-end gap-3 mb-4" noValidate>
          <div className="w-36">
            <label htmlFor="cf-yield" className="block text-[12px] mb-[3px]" style={{ color: "var(--muted)" }}>
              Discount Yield
            </label>
            <div className="relative">
              <input
                id="cf-yield"
                type="number"
                step="0.001"
                value={yieldPct}
                onChange={(e) => setYieldPct(e.target.value)}
                className="w-full mono pr-6"
              />
              <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[12px]" style={{ color: "var(--muted)" }}>%</span>
            </div>
          </div>
          <button type="submit" disabled={scheduleQuery.isFetching} className="btn-primary">
            Update schedule
          </button>
          <label className="inline-flex items-center gap-2 text-[12.5px] pb-1">
            <input
              type="checkbox"
              checked={onlyFuture}
              onChange={(e) => setOnlyFuture(e.target.checked)}
            />
            <span>Future periods only</span>
          </label>
          <div className="min-w-[120px] pb-1">
            {scheduleQuery.isFetching ? <InlineSpinner label="Loading..." /> : null}
          </div>
        </form>

        {inputError ? <div className="mb-3"><ErrorBanner message={inputError} /></div> : null}
        {firstSheetError ? <div className="mb-3"><ErrorBanner message={firstSheetError} /></div> : null}
        {apiErrMsg ? (
          <div className="mb-3">
            <ErrorBanner
              message={apiErrMsg}
              onRetry={apiErr instanceof ApiError && apiErr.isNetworkError ? () => void scheduleQuery.refetch() : undefined}
            />
          </div>
        ) : null}

        {data ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 p-3 panel-subtle">
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Settlement Date</div>
                <div className="text-[13px] font-medium mono">{data.settlement_date}</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Yield Used</div>
                <div className="text-[13px] font-medium mono">{formatYieldPercent(data.ytm_used)}</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Dirty Price (/100)</div>
                <div className="text-[13px] font-medium mono">{formatPrice(data.dirty_price)}</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Total / Future Periods</div>
                <div className="text-[13px] font-medium mono">
                  {formatCount(rows.length)} / {formatCount(futureCount)}
                </div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Sum of Future PV</div>
                <div className="text-[13px] font-medium mono">{formatPrice(totalFuturePv)}</div>
              </div>
            </div>

            <CashFlowChart rows={visibleRows} />

            {visibleRows.length === 0 ? (
              <EmptyState message="No schedule periods to display." />
            ) : (
              <div className="overflow-x-auto max-h-[420px] overflow-y-auto">
                <table className="data-table">
                  <thead className="sticky top-0 z-10">
                    <tr>
                      <th>#</th>
                      <th>Accrual Start</th>
                      <th>Unadj. End</th>
                      <th>Pay Date</th>
                      <th>Kind</th>
                      <th className="num">Year Frac</th>
                      <th className="num">Coupon Rate</th>
                      <th className="num">Coupon</th>
                      <th className="num">Principal</th>
                      <th className="num">Total</th>
                      <th className="num">DF</th>
                      <th className="num">PV</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRows.map((r) => (
                      <tr key={`${r.period_index}-${r.adjusted_date}`} className={r.is_future ? "" : "opacity-65"}>
                        <td className="mono">{r.period_index}</td>
                        <td className="mono">{r.accrual_start}</td>
                        <td className="mono">{r.unadjusted_date}</td>
                        <td className="mono">{r.adjusted_date}</td>
                        <td>
                          {r.kind}
                          {r.is_stub ? (
                            <span className="ml-1 text-[11px] mono" style={{ color: "var(--accent)" }}>[stub]</span>
                          ) : null}
                        </td>
                        <td className="num">{formatDecimal(r.year_fraction, 6)}</td>
                        <td className="num"><SignedMono negative={isNegativeValue(r.coupon_rate)} text={formatYieldPercent(r.coupon_rate)} /></td>
                        <td className="num"><SignedMono negative={isNegativeValue(r.coupon_amount)} text={formatPrice(r.coupon_amount)} /></td>
                        <td className="num"><SignedMono negative={isNegativeValue(r.principal_amount)} text={formatPrice(r.principal_amount)} /></td>
                        <td className="num"><SignedMono negative={isNegativeValue(r.amount)} text={formatPrice(r.amount)} /></td>
                        <td className="num">{r.discount_factor === null ? "n/a" : formatDecimal(r.discount_factor, 6)}</td>
                        <td className="num"><SignedMono negative={isNegativeValue(r.pv)} text={formatPrice(r.pv)} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : !scheduleQuery.isFetching && !apiErrMsg && !firstSheetError ? (
          <EmptyState message="Enter a valid term sheet and valuation date to view cash flows." />
        ) : null}
      </SectionBox>
    </div>
  );
}
