import React, { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, postBatch } from "../../api/client";
import { EmptyState, ErrorBanner, InlineSpinner, SectionBox } from "../../components/StatusViews";
import type { BatchPriceResponse, RateCurve, SamplesPayload } from "../../types/api";
import { batchResultsToCsv, parseBatchCsv } from "../../utils/csv";
import { formatCount } from "../../utils/format";
import { isValidIsoDate } from "../../utils/validation";
import { BatchTable } from "./BatchTable";

interface BatchScreenProps {
  valuationDate: string;
  rateCurve: RateCurve | null;
  samplesData?: SamplesPayload;
  samplesLoading: boolean;
}

function parseJsonBatch(raw: string): { bonds: Array<Record<string, unknown>>; yields: unknown[] } {
  const parsed: unknown = JSON.parse(raw);
  if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
    const obj = parsed as Record<string, unknown>;
    if (Array.isArray(obj.bonds) && Array.isArray(obj.yields)) {
      return { bonds: obj.bonds as Array<Record<string, unknown>>, yields: obj.yields };
    }
  }
  if (Array.isArray(parsed)) {
    const bonds: Array<Record<string, unknown>> = [];
    const yields: unknown[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== "object") throw new Error("Each JSON entry must be an object");
      const rec = { ...(item as Record<string, unknown>) };
      const y = rec.ytm ?? 0.05;
      delete rec.ytm;
      bonds.push(rec);
      yields.push(y);
    }
    return { bonds, yields };
  }
  throw new Error('JSON must be { "bonds": [...], "yields": [...] } or an array of bonds');
}

function downloadResultsCsv(filename: string, res: BatchPriceResponse) {
  const csv = batchResultsToCsv(res.results);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.setAttribute("download", filename);
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function BatchScreen({
  valuationDate,
  rateCurve,
  samplesData,
  samplesLoading,
}: BatchScreenProps) {
  const [rawInput, setRawInput] = useState("");
  const [parseErr, setParseErr] = useState<string | null>(null);
  const [result, setResult] = useState<BatchPriceResponse | null>(null);

  const mutation = useMutation({
    mutationFn: (payload: { bonds: Array<Record<string, unknown>>; yields: unknown[] }) => {
      if (!isValidIsoDate(valuationDate)) {
        throw new Error("Valuation date must be YYYY-MM-DD");
      }
      return postBatch({
        valuation_date: valuationDate,
        bonds: payload.bonds,
        yields: payload.yields,
        rate_curve: rateCurve,
      });
    },
    onSuccess: (data) => setResult(data),
  });

  function handleRunSamples() {
    if (!samplesData) return;
    setParseErr(null);
    const bonds = samplesData.samples.map((s) => ({ ...s })) as Array<Record<string, unknown>>;
    const yields = samplesData.samples.map((s) => samplesData.yields[s.id] ?? 0.05);
    mutation.mutate({ bonds, yields });
  }

  function handleRunText(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = rawInput.trim();
    if (!trimmed) {
      setParseErr("Paste CSV/JSON or upload a file first.");
      return;
    }
    try {
      const parsed = trimmed.startsWith("{") || trimmed.startsWith("[")
        ? parseJsonBatch(trimmed)
        : parseBatchCsv(trimmed);
      setParseErr(null);
      mutation.mutate(parsed);
    } catch (err) {
      setParseErr(err instanceof Error ? err.message : "Unable to parse batch input");
    }
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setRawInput(text);
    setParseErr(null);
  }

  const failedRows = result ? result.results.filter((r) => !r.ok) : [];
  const apiErr = mutation.isError ? mutation.error : null;
  const apiErrMsg = apiErr instanceof ApiError
    ? (apiErr.isNetworkError ? "Cannot reach the server" : apiErr.message)
    : (apiErr instanceof Error ? apiErr.message : null);

  return (
    <div className="space-y-4">
      <SectionBox
        title="Batch Portfolio Valuation"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-secondary"
              disabled={samplesLoading || !samplesData || mutation.isPending}
              onClick={handleRunSamples}
            >
              Run sample portfolio
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={!result}
              onClick={() => result && downloadResultsCsv(`batch-${result.valuation_date}.csv`, result)}
            >
              Download results
            </button>
          </div>
        }
      >
        <form onSubmit={handleRunText} className="space-y-3" noValidate>
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="batch-file" className="text-[12px] font-medium">
              Upload CSV / JSON
            </label>
            <input
              id="batch-file"
              type="file"
              accept=".csv,.json,text/csv,application/json"
              onChange={(e) => void handleFileUpload(e)}
              className="text-[12px] p-1"
            />
          </div>

          <div>
            <label htmlFor="batch-text" className="block text-[12px] font-medium mb-1">
              Batch Input (CSV with ytm column, or JSON)
            </label>
            <textarea
              id="batch-text"
              rows={5}
              value={rawInput}
              onChange={(e) => setRawInput(e.target.value)}
              placeholder='id,issuer,currency,face_value,issue_date,maturity_date,coupon_type,coupon_rate,frequency,day_count,business_day_convention,calendar,settlement_days,ytm'
              className="w-full p-2 text-[12px] mono"
            />
          </div>

          <div className="flex items-center gap-3">
            <button type="submit" disabled={mutation.isPending} className="btn-primary">
              Price batch
            </button>
            {mutation.isPending ? <InlineSpinner label="Pricing batch..." /> : null}
          </div>
        </form>

        {parseErr ? <div className="mt-3"><ErrorBanner message={parseErr} /></div> : null}
        {apiErrMsg ? <div className="mt-3"><ErrorBanner message={apiErrMsg} /></div> : null}
      </SectionBox>

      {result ? (
        <SectionBox title="Batch Results">
          <div className="mb-3 p-2.5 panel-subtle text-[12.5px] mono flex flex-wrap gap-4">
            <span><strong>{formatCount(result.total)}</strong> bonds</span>
            <span><strong>{(result.elapsed_ms / 1000).toFixed(3)}</strong> s</span>
            <span><strong>{formatCount(result.throughput_bonds_per_sec)}</strong> bonds/s</span>
            <span><strong>{formatCount(result.succeeded)}</strong> ok</span>
            <span style={{ color: result.failed > 0 ? "var(--danger)" : "inherit" }}>
              <strong>{formatCount(result.failed)}</strong> errors
            </span>
          </div>

          {failedRows.length > 0 ? (
            <div className="mb-4 pt-2 text-[12px]" style={{ borderTop: "1px solid var(--border)" }}>
              <div className="text-[12.5px] font-semibold mb-1.5" style={{ color: "var(--danger)" }}>
                Per-Bond Errors ({formatCount(failedRows.length)})
              </div>
              <ul className="space-y-1 text-[12px] mono max-h-36 overflow-y-auto" style={{ color: "var(--danger)" }}>
                {failedRows.map((err) => (
                  <li key={err.index}>
                    #{err.index} <strong>{err.bond_id}</strong>: {err.error}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <BatchTable rows={result.results} />
        </SectionBox>
      ) : !mutation.isPending ? (
        <EmptyState message="Run the 30-bond sample portfolio or paste/upload CSV or JSON to price a batch." />
      ) : null}
    </div>
  );
}
