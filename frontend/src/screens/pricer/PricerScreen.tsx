import React, { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, postPrice } from "../../api/client";
import { ErrorBanner, InlineSpinner, SectionBox } from "../../components/StatusViews";
import type { BondTermSheet, PriceResponse, RateCurve, SamplesPayload } from "../../types/api";
import { decimalToPercent, percentToDecimal } from "../../utils/format";
import { mapApiFieldErrors, validateTermSheet } from "../../utils/validation";
import { JsonTermSheetEditor } from "./JsonTermSheetEditor";
import { PriceResultTable } from "./PriceResultTable";
import { TermSheetForm } from "./TermSheetForm";

interface PricerScreenProps {
  termSheet: BondTermSheet;
  onChangeTermSheet: (sheet: BondTermSheet) => void;
  valuationDate: string;
  onChangeValuationDate: (d: string) => void;
  ytmInput: number;
  onChangeYtmInput: (y: number) => void;
  rateCurve: RateCurve | null;
  samplesData?: SamplesPayload;
  samplesLoading: boolean;
  samplesError?: ApiError | null;
  onRetrySamples?: () => void;
}

export function PricerScreen(props: PricerScreenProps) {
  const {
    termSheet, onChangeTermSheet, valuationDate, onChangeValuationDate,
    ytmInput, onChangeYtmInput, rateCurve, samplesData,
    samplesLoading, samplesError, onRetrySamples,
  } = props;
  const [pasteMode, setPasteMode] = useState(false);
  const [jsonText, setJsonText] = useState(() => JSON.stringify(termSheet, null, 2));
  const [jsonErr, setJsonErr] = useState<string | null>(null);
  const [mode, setMode] = useState<"yield" | "price">("yield");
  const [yieldPct, setYieldPct] = useState(() => String(decimalToPercent(ytmInput)));
  const [cleanPrice, setCleanPrice] = useState("100.0000");
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);
  const [result, setResult] = useState<PriceResponse | null>(null);

  useEffect(() => { setJsonText(JSON.stringify(termSheet, null, 2)); }, [termSheet]);
  useEffect(() => { setYieldPct(String(decimalToPercent(ytmInput))); }, [ytmInput]);

  const allErrors = validateTermSheet(termSheet, valuationDate);

  const mutation = useMutation({
    mutationFn: async () => {
      if (mode === "yield") {
        const yDec = percentToDecimal(Number(yieldPct));
        if (!Number.isFinite(yDec)) throw new Error("Yield (%) must be a finite number");
        onChangeYtmInput(yDec);
        return postPrice({
          term_sheet: termSheet,
          valuation_date: valuationDate,
          ytm: yDec,
          rate_curve: termSheet.coupon_type === "floating" ? rateCurve : null,
        });
      }
      const pVal = Number(cleanPrice);
      if (!Number.isFinite(pVal) || pVal <= 0) {
        throw new Error("Clean price (/100) must be a positive number");
      }
      const res = await postPrice({
        term_sheet: termSheet,
        valuation_date: valuationDate,
        clean_price: pVal,
        rate_curve: termSheet.coupon_type === "floating" ? rateCurve : null,
      });
      onChangeYtmInput(res.ytm);
      return res;
    },
    onSuccess: (data) => {
      setResult(data);
      setCleanPrice(data.clean_price.toFixed(4));
    },
  });

  function handleSelectSample(id: string) {
    if (!samplesData) return;
    const found = samplesData.samples.find((s) => s.id === id);
    if (!found) return;
    onChangeTermSheet({
      ...found,
      call_schedule: found.call_schedule ?? null,
      step_up_schedule: found.step_up_schedule ?? null,
      amortization_schedule: found.amortization_schedule ?? null,
    });
    onChangeValuationDate(samplesData.valuation_date);
    const y = samplesData.yields[found.id];
    if (typeof y === "number") onChangeYtmInput(y);
    setTouched({});
    setSubmitted(false);
    setResult(null);
  }

  function handleJsonChange(nextText: string) {
    setJsonText(nextText);
    try {
      const parsed = JSON.parse(nextText) as BondTermSheet;
      if (parsed && typeof parsed === "object") {
        onChangeTermSheet(parsed);
        setJsonErr(null);
      }
    } catch (err) {
      setJsonErr(err instanceof Error ? err.message : "Invalid JSON");
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    if (jsonErr || Object.keys(allErrors).length > 0) return;
    mutation.mutate();
  }

  const apiErr = mutation.isError ? mutation.error : null;
  const apiFieldErrs = apiErr instanceof ApiError ? mapApiFieldErrors(apiErr.fieldErrors) : {};
  const visibleErrors: Record<string, string> = { ...apiFieldErrs };
  for (const [k, msg] of Object.entries(allErrors)) {
    if (submitted || touched[k]) visibleErrors[k] = msg;
  }
  const apiBannerMsg =
    apiErr instanceof ApiError ? apiErr.message : apiErr instanceof Error ? apiErr.message : null;

  return (
    <div className="space-y-4">
      {samplesError ? (
        <ErrorBanner
          message={samplesError.isNetworkError ? "Cannot reach the server" : samplesError.message}
          onRetry={onRetrySamples}
        />
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-[1.2fr_1fr] gap-4 items-start">
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <SectionBox
            title="Term Sheet"
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="sample-select" className="text-[12px]" style={{ color: "var(--muted)" }}>
                  Sample
                </label>
                <select
                  id="sample-select"
                  value={samplesData?.samples.some((s) => s.id === termSheet.id) ? termSheet.id : ""}
                  disabled={samplesLoading}
                  onKeyDown={(e) => { if (e.key === "Escape") e.currentTarget.blur(); }}
                  onChange={(e) => handleSelectSample(e.target.value)}
                  className="px-2 py-1 text-[12px]"
                >
                  <option value="">Custom term sheet</option>
                  {samplesData?.samples.map((s) => (
                    <option key={s.id} value={s.id}>{s.id} ({s.currency} {s.coupon_type})</option>
                  ))}
                </select>
                <button type="button" onClick={() => setPasteMode((p) => !p)} className="btn-secondary text-[12px]">
                  {pasteMode ? "Form view" : "Paste JSON"}
                </button>
              </div>
            }
          >
            {pasteMode ? (
              <JsonTermSheetEditor value={jsonText} error={jsonErr} onChange={handleJsonChange} />
            ) : (
              <TermSheetForm
                termSheet={termSheet}
                errors={visibleErrors}
                onChange={onChangeTermSheet}
                onBlurField={(f) => setTouched((prev) => ({ ...prev, [f]: true }))}
              />
            )}

            <div className="mt-4 pt-3 flex flex-wrap items-end gap-3" style={{ borderTop: "1px solid var(--border)" }}>
              <div>
                <span className="block text-[12px] font-medium mb-1">Pricing Mode</span>
                <div className="inline-flex">
                  <button
                    type="button"
                    onClick={() => setMode("yield")}
                    className={mode === "yield" ? "btn-primary rounded-r-none" : "btn-secondary rounded-r-none"}
                  >
                    Price from yield
                  </button>
                  <button
                    type="button"
                    onClick={() => setMode("price")}
                    className={mode === "price" ? "btn-primary rounded-l-none" : "btn-secondary rounded-l-none"}
                  >
                    Yield from price
                  </button>
                </div>
              </div>

              {mode === "yield" ? (
                <div className="w-40">
                  <label htmlFor="input-yield" className="block text-[12px] font-medium mb-1">Yield to Maturity</label>
                  <div className="flex items-center gap-1.5">
                    <input
                      id="input-yield"
                      type="number"
                      step="0.001"
                      value={yieldPct}
                      onChange={(e) => setYieldPct(e.target.value)}
                      className="w-full px-2 py-1 text-[13px] mono"
                    />
                    <span className="text-[12px]" style={{ color: "var(--muted)" }}>%</span>
                  </div>
                </div>
              ) : (
                <div className="w-44">
                  <label htmlFor="input-clean-price" className="block text-[12px] font-medium mb-1">Clean price (per 100)</label>
                  <div className="flex items-center gap-1.5">
                    <input
                      id="input-clean-price"
                      type="number"
                      step="0.0001"
                      value={cleanPrice}
                      onChange={(e) => setCleanPrice(e.target.value)}
                      className="w-full px-2 py-1 text-[13px] mono"
                    />
                    <span className="text-[12px]" style={{ color: "var(--muted)" }}>/100</span>
                  </div>
                </div>
              )}

              <button type="submit" disabled={mutation.isPending} className="btn-primary">
                Price bond
              </button>
              <div className="min-w-[90px]">{mutation.isPending ? <InlineSpinner label="Pricing..." /> : null}</div>
            </div>
          </SectionBox>
        </form>

        <div className="space-y-3">
          {apiBannerMsg ? (
            <ErrorBanner
              message={apiBannerMsg}
              onRetry={apiErr instanceof ApiError && apiErr.isNetworkError ? () => mutation.mutate() : undefined}
            />
          ) : null}
          <PriceResultTable result={result} />
        </div>
      </div>
    </div>
  );
}
