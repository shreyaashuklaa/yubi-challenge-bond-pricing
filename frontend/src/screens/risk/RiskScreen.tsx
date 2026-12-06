import React, { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, postRisk } from "../../api/client";
import {
  EmptyState,
  ErrorBanner,
  InlineSpinner,
  SectionBox,
  SignedMono,
} from "../../components/StatusViews";
import type { BondTermSheet, RateCurve } from "../../types/api";
import {
  decimalToPercent,
  formatConvexity,
  formatDuration,
  formatDv01,
  formatPrice,
  formatYieldPercent,
  isNegativeValue,
  percentToDecimal,
} from "../../utils/format";
import { validateTermSheet } from "../../utils/validation";
import { RiskCharts } from "./RiskCharts";

interface RiskScreenProps {
  termSheet: BondTermSheet;
  valuationDate: string;
  ytmInput: number;
  onChangeYtmInput: (y: number) => void;
  rateCurve: RateCurve | null;
}

export function RiskScreen(props: RiskScreenProps) {
  const { termSheet, valuationDate, ytmInput, onChangeYtmInput, rateCurve } = props;
  const [yieldPct, setYieldPct] = useState(() => String(decimalToPercent(ytmInput)));
  const [committedYtm, setCommittedYtm] = useState<number>(ytmInput);
  const [sliderBps, setSliderBps] = useState<number>(0);
  const [debouncedBps, setDebouncedBps] = useState<number>(0);
  const [inputError, setInputError] = useState<string | null>(null);

  useEffect(() => {
    setYieldPct(String(decimalToPercent(ytmInput)));
    setCommittedYtm(ytmInput);
  }, [ytmInput]);

  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedBps(sliderBps), 250);
    return () => window.clearTimeout(id);
  }, [sliderBps]);

  const sheetErrors = validateTermSheet(termSheet, valuationDate);
  const firstSheetError = Object.values(sheetErrors)[0] ?? null;
  const activeCurve = termSheet.coupon_type === "floating" ? rateCurve : null;
  const canQuery = firstSheetError === null && Number.isFinite(committedYtm);

  const baseQuery = useQuery({
    queryKey: ["risk", termSheet, valuationDate, committedYtm, 0, activeCurve],
    queryFn: () =>
      postRisk({
        term_sheet: termSheet,
        valuation_date: valuationDate,
        ytm: committedYtm,
        shift_bps: 0,
        rate_curve: activeCurve,
      }),
    enabled: canQuery,
    retry: false,
  });

  const shiftedQuery = useQuery({
    queryKey: ["risk", termSheet, valuationDate, committedYtm, debouncedBps, activeCurve],
    queryFn: () =>
      postRisk({
        term_sheet: termSheet,
        valuation_date: valuationDate,
        ytm: committedYtm,
        shift_bps: debouncedBps,
        rate_curve: activeCurve,
      }),
    enabled: canQuery && debouncedBps !== 0,
    retry: false,
  });

  function handleApplyYield(e: React.FormEvent) {
    e.preventDefault();
    const parsed = Number(yieldPct.trim());
    if (!yieldPct.trim() || !Number.isFinite(parsed)) {
      setInputError("Base yield (%) must be a finite number");
      return;
    }
    const dec = percentToDecimal(parsed);
    setInputError(null);
    setCommittedYtm(dec);
    onChangeYtmInput(dec);
  }

  const activeQuery = debouncedBps === 0 ? baseQuery : shiftedQuery;
  const data = activeQuery.data ?? null;
  const baseData = baseQuery.data ?? null;
  const deltaClean = data && baseData ? data.clean_price - baseData.clean_price : null;
  const deltaDirty = data && baseData ? data.dirty_price - baseData.dirty_price : null;

  const apiErr = activeQuery.isError ? activeQuery.error : null;
  const apiErrMsg = apiErr instanceof ApiError
    ? (apiErr.isNetworkError ? "Cannot reach the server" : apiErr.message)
    : (apiErr instanceof Error ? apiErr.message : null);

  return (
    <div className="space-y-4">
      <SectionBox
        title="Risk & Parallel Shift Analysis"
        actions={
          <span className="text-[12px] mono" style={{ color: "var(--muted)" }}>
            {termSheet.id} · {termSheet.coupon_type} · {termSheet.day_count}
          </span>
        }
      >
        <form onSubmit={handleApplyYield} className="flex flex-wrap items-end gap-4 mb-4" noValidate>
          <div className="w-36">
            <label htmlFor="risk-yield" className="block text-[12px] mb-[3px]" style={{ color: "var(--muted)" }}>
              Base Yield
            </label>
            <div className="relative">
              <input
                id="risk-yield"
                type="number"
                step="0.001"
                value={yieldPct}
                onChange={(e) => setYieldPct(e.target.value)}
                className="w-full mono pr-6"
              />
              <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[12px]" style={{ color: "var(--muted)" }}>%</span>
            </div>
          </div>
          <button type="submit" disabled={activeQuery.isFetching} className="btn-primary">
            Apply yield
          </button>

          <div className="flex-1 min-w-[240px]">
            <div className="flex items-center justify-between text-[12px] mb-1">
              <label htmlFor="risk-shift-slider" className="font-medium">
                Parallel Yield Shift
              </label>
              <span className="mono">{sliderBps >= 0 ? `+${sliderBps}` : sliderBps} bps</span>
            </div>
            <div className="flex items-center gap-2">
              <input
                id="risk-shift-slider"
                type="range"
                min={-300}
                max={300}
                step={5}
                value={sliderBps}
                onChange={(e) => setSliderBps(Number(e.target.value))}
                className="w-full border-0 p-0"
              />
              <button
                type="button"
                className="btn-secondary text-[12px] shrink-0"
                disabled={sliderBps === 0}
                onClick={() => setSliderBps(0)}
              >
                Reset
              </button>
            </div>
          </div>

          <div className="min-w-[110px] pb-1">
            {activeQuery.isFetching ? <InlineSpinner label="Computing..." /> : null}
          </div>
        </form>

        {inputError ? <div className="mb-3"><ErrorBanner message={inputError} /></div> : null}
        {firstSheetError ? <div className="mb-3"><ErrorBanner message={firstSheetError} /></div> : null}
        {apiErrMsg ? (
          <div className="mb-3">
            <ErrorBanner
              message={apiErrMsg}
              onRetry={apiErr instanceof ApiError && apiErr.isNetworkError ? () => void activeQuery.refetch() : undefined}
            />
          </div>
        ) : null}

        {data ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 p-3 panel-subtle">
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Effective YTM</div>
                <div className="text-[13px] font-medium mono"><SignedMono negative={isNegativeValue(data.effective_ytm)} text={formatYieldPercent(data.effective_ytm)} /></div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Repriced Clean / Δ</div>
                <div className="text-[13px] font-medium mono">
                  {formatPrice(data.clean_price)}{" "}
                  <span className="text-[11px]">(<SignedMono negative={isNegativeValue(deltaClean)} text={deltaClean === null ? "n/a" : `${deltaClean >= 0 ? "+" : ""}${formatPrice(deltaClean)}`} />)</span>
                </div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Repriced Dirty / Δ</div>
                <div className="text-[13px] font-medium mono">
                  {formatPrice(data.dirty_price)}{" "}
                  <span className="text-[11px]">(<SignedMono negative={isNegativeValue(deltaDirty)} text={deltaDirty === null ? "n/a" : `${deltaDirty >= 0 ? "+" : ""}${formatPrice(deltaDirty)}`} />)</span>
                </div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Eff. Duration</div>
                <div className="text-[13px] font-medium mono">{formatDuration(data.effective_duration)} yrs</div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Eff. Convexity</div>
                <div className="text-[13px] font-medium mono"><SignedMono negative={isNegativeValue(data.effective_convexity)} text={formatConvexity(data.effective_convexity)} /></div>
              </div>
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Eff. DV01 / Total KRD</div>
                <div className="text-[13px] font-medium mono">{formatDv01(data.effective_dv01)} / {formatDuration(data.total_krd)}</div>
              </div>
            </div>

            <div className="text-[12px] mono" style={{ color: "var(--muted)" }}>
              Workout dates — base: {data.workout_date_base} ({data.is_called_base ? "called" : "maturity"}), +bump: {data.workout_date_up}, -bump: {data.workout_date_down}
            </div>

            <RiskCharts
              curve={data.price_yield_curve}
              effectiveYtm={data.effective_ytm}
              cleanPrice={data.clean_price}
              keyRateDurations={data.key_rate_durations}
            />

            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tenor (yrs)</th>
                    <th className="num">Key-Rate Duration (yrs)</th>
                    <th className="num">KRD DV01 (/100)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.key_rate_durations.map((k) => (
                    <tr key={k.tenor_years}>
                      <td className="mono">{k.tenor_years}</td>
                      <td className="num"><SignedMono negative={isNegativeValue(k.duration)} text={formatDuration(k.duration)} /></td>
                      <td className="num"><SignedMono negative={isNegativeValue(k.dv01)} text={formatDv01(k.dv01)} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : !activeQuery.isFetching && !apiErrMsg && !firstSheetError ? (
          <EmptyState message="Enter a valid term sheet and valuation date to compute risk." />
        ) : null}
      </SectionBox>
    </div>
  );
}
