import React, { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, postPrice } from "../../api/client";
import { ErrorBanner } from "../../components/StatusViews";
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
        throw new Error("Clean price (per 100) must be a positive number");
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

      <div className="grid grid-cols-1 lg:grid-cols-[58fr_42fr] gap-8 items-start">
        <form onSubmit={handleSubmit} noValidate>
          <div className="flex flex-wrap items-center gap-2 mb-4">
            <label htmlFor="sample-select" className="text-[12px]" style={{ color: "var(--muted)" }}>
              Sample
            </label>
            <select
              id="sample-select"
              value={samplesData?.samples.some((s) => s.id === termSheet.id) ? termSheet.id : ""}
              disabled={samplesLoading}
              onKeyDown={(e) => { if (e.key === "Escape") e.currentTarget.blur(); }}
              onChange={(e) => handleSelectSample(e.target.value)}
              className="w-[240px]"
            >
              <option value="">Custom term sheet</option>
              {samplesData?.samples.map((s) => (
                <option key={s.id} value={s.id}>{s.id} ({s.currency} {s.coupon_type})</option>
              ))}
            </select>
            <button type="button" onClick={() => setPasteMode((p) => !p)} className="btn-secondary">
              {pasteMode ? "Form view" : "Paste JSON"}
            </button>
          </div>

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

          <div className="mt-5">
            <h2 className="text-[13px] font-semibold m-0 pb-1 mb-3" style={{ borderBottom: "1px solid var(--rule)" }}>
              Pricing
            </h2>

            <div className="inline-flex mb-3 rounded-[3px] overflow-hidden" style={{ border: "1px solid var(--rule)" }}>
              <button
                type="button"
                onClick={() => setMode("yield")}
                className="h-[30px] px-3 text-[13px] border-0 cursor-pointer"
                style={{
                  backgroundColor: mode === "yield" ? "var(--ink)" : "var(--sheet)",
                  color: mode === "yield" ? "var(--paper)" : "var(--ink)",
                  fontWeight: mode === "yield" ? 600 : 400,
                }}
              >
                Price from yield
              </button>
              <button
                type="button"
                onClick={() => setMode("price")}
                className="h-[30px] px-3 text-[13px] border-0 cursor-pointer"
                style={{
                  borderLeft: "1px solid var(--rule)",
                  backgroundColor: mode === "price" ? "var(--ink)" : "var(--sheet)",
                  color: mode === "price" ? "var(--paper)" : "var(--ink)",
                  fontWeight: mode === "price" ? 600 : 400,
                }}
              >
                Yield from price
              </button>
            </div>

            <div className="grid grid-cols-12 gap-x-3 items-end">
              <div className="col-span-5">
                {mode === "yield" ? (
                  <>
                    <label htmlFor="input-yield" className="block text-[12px] mb-[3px]" style={{ color: "var(--muted)" }}>
                      Yield to maturity
                    </label>
                    <div className="relative">
                      <input
                        id="input-yield"
                        type="number"
                        step="0.001"
                        value={yieldPct}
                        onChange={(e) => setYieldPct(e.target.value)}
                        className="w-full mono pr-6"
                      />
                      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[12px]" style={{ color: "var(--muted)" }}>
                        %
                      </span>
                    </div>
                  </>
                ) : (
                  <>
                    <label htmlFor="input-clean-price" className="block text-[12px] mb-[3px]" style={{ color: "var(--muted)" }}>
                      Clean price (per 100)
                    </label>
                    <div className="relative">
                      <input
                        id="input-clean-price"
                        type="number"
                        step="0.0001"
                        value={cleanPrice}
                        onChange={(e) => setCleanPrice(e.target.value)}
                        className="w-full mono pr-10"
                      />
                      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[12px]" style={{ color: "var(--muted)" }}>
                        /100
                      </span>
                    </div>
                  </>
                )}
              </div>

              <div className="col-span-7 flex items-center gap-3">
                <button type="submit" disabled={mutation.isPending} className="btn-primary">
                  {mutation.isPending ? "Pricing..." : "Price bond"}
                </button>
                <span className="text-[12px]" style={{ color: "var(--muted)" }}>
                  Enter to price
                </span>
              </div>
            </div>
          </div>
        </form>

        <PriceResultTable
          result={result}
          isLoading={mutation.isPending}
          errorMsg={apiBannerMsg ?? visibleErrors.valuation_date}
          onRetry={apiErr instanceof ApiError && apiErr.isNetworkError ? () => mutation.mutate() : undefined}
        />
      </div>
    </div>
  );
}
