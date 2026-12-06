import React, { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, postElasticityCurve, postElasticityFit } from "../../api/client";
import { EmptyState, ErrorBanner, InlineSpinner, SectionBox, SignedMono } from "../../components/StatusViews";
import type {
  BondTermSheet,
  ElasticityCurveResponse,
  ElasticityFitResponse,
  RateCurve,
} from "../../types/api";
import { formatCount, formatDecimal, formatPrice, formatYieldPercent, isNegativeValue } from "../../utils/format";
import { isValidIsoDate } from "../../utils/validation";
import { DemandFitChart, TradeoffChart } from "./ElasticityCharts";

const DEFAULT_PAIRS = "95, 552\n98, 520\n100, 500\n102, 480\n105, 453";

function parsePairs(raw: string): Array<{ price: number; volume: number }> {
  const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter((l) => l.length > 0 && !l.startsWith("#"));
  const pairs: Array<{ price: number; volume: number }> = [];
  for (const line of lines) {
    const parts = line.split(/[,\s]+/).filter(Boolean);
    if (parts.length < 2) throw new Error(`Invalid pair line: "${line}"`);
    const price = Number(parts[0]);
    const volume = Number(parts[1]);
    if (!Number.isFinite(price) || !Number.isFinite(volume)) {
      if (pairs.length === 0 && /price/i.test(parts[0])) continue;
      throw new Error(`Non-numeric price/volume in "${line}"`);
    }
    pairs.push({ price, volume });
  }
  if (pairs.length < 3) throw new Error("Provide at least 3 price,volume rows.");
  return pairs;
}

interface ElasticityScreenProps {
  termSheet: BondTermSheet;
  valuationDate: string;
  rateCurve: RateCurve | null;
}

export function ElasticityScreen({ termSheet, valuationDate, rateCurve }: ElasticityScreenProps) {
  const [pairsText, setPairsText] = useState(DEFAULT_PAIRS);
  const [model, setModel] = useState<"constant_elasticity" | "linear">("constant_elasticity");
  const [rangeMin, setRangeMin] = useState("90");
  const [rangeMax, setRangeMax] = useState("110");
  const [targetsText, setTargetsText] = useState("450000, 500000, 550000, 650000");
  const [formErr, setFormErr] = useState<string | null>(null);
  const [observed, setObserved] = useState<Array<{ price: number; volume: number }>>([]);
  const [fitRes, setFitRes] = useState<ElasticityFitResponse | null>(null);
  const [curveRes, setCurveRes] = useState<ElasticityCurveResponse | null>(null);

  const fitMutation = useMutation({
    mutationFn: () => {
      const pairs = parsePairs(pairsText);
      const lo = Number(rangeMin);
      const hi = Number(rangeMax);
      const priceRange = rangeMin.trim() && rangeMax.trim() && Number.isFinite(lo) && Number.isFinite(hi)
        ? ([lo, hi] as [number, number])
        : undefined;
      setObserved(pairs);
      return postElasticityFit({
        prices: pairs.map((p) => p.price),
        volumes: pairs.map((p) => p.volume),
        model,
        price_range: priceRange,
      });
    },
    onSuccess: (data) => {
      setFitRes(data);
      setCurveRes(null);
      setFormErr(null);
    },
  });

  const curveMutation = useMutation({
    mutationFn: () => {
      if (!fitRes) throw new Error("Fit a demand model first.");
      if (!isValidIsoDate(valuationDate)) throw new Error("Valuation date must be YYYY-MM-DD");
      const targets = targetsText.split(/[,\s]+/).filter(Boolean).map(Number);
      if (targets.length === 0 || targets.some((t) => !Number.isFinite(t))) {
        throw new Error("Target raises must be finite numbers");
      }
      const lo = Number(rangeMin) || 80;
      const hi = Number(rangeMax) || 120;
      return postElasticityCurve({
        demand: fitRes.fit,
        term_sheet: termSheet,
        valuation_date: valuationDate,
        target_raises: targets,
        price_range: [lo, hi],
        rate_curve: termSheet.coupon_type === "floating" ? rateCurve : null,
      });
    },
    onSuccess: (data) => setCurveRes(data),
  });

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setPairsText(await f.text());
    setFormErr(null);
  }

  function handleFitSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormErr(null);
    fitMutation.mutate();
  }

  const activeErr = fitMutation.error ?? curveMutation.error;
  const errMsg = formErr ?? (activeErr instanceof ApiError
    ? (activeErr.isNetworkError ? "Cannot reach the server" : activeErr.message)
    : (activeErr instanceof Error ? activeErr.message : null));

  return (
    <div className="space-y-4">
      <SectionBox title="Demand Fit & Elasticity">
        <form onSubmit={handleFitSubmit} className="space-y-3" noValidate>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label htmlFor="el-model" className="block text-[12px] font-medium mb-1">Demand Model</label>
              <select
                id="el-model"
                value={model}
                onChange={(e) => setModel(e.target.value as "constant_elasticity" | "linear")}
                className="w-full px-2 py-1 text-[13px]"
              >
                <option value="constant_elasticity">Constant elasticity (log-log)</option>
                <option value="linear">Linear (Q = a - bP)</option>
              </select>
            </div>
            <div>
              <label htmlFor="el-rmin" className="block text-[12px] font-medium mb-1">Price Range Min (/100)</label>
              <input id="el-rmin" type="number" step="any" value={rangeMin} onChange={(e) => setRangeMin(e.target.value)} className="w-full px-2 py-1 text-[13px] mono" />
            </div>
            <div>
              <label htmlFor="el-rmax" className="block text-[12px] font-medium mb-1">Price Range Max (/100)</label>
              <input id="el-rmax" type="number" step="any" value={rangeMax} onChange={(e) => setRangeMax(e.target.value)} className="w-full px-2 py-1 text-[13px] mono" />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="el-file" className="text-[12px] font-medium">Upload CSV</label>
            <input id="el-file" type="file" accept=".csv,.txt,text/csv" onChange={(e) => void handleUpload(e)} className="text-[12px] p-1" />
          </div>

          <div>
            <label htmlFor="el-pairs" className="block text-[12px] font-medium mb-1">Price, Volume Pairs (one per line)</label>
            <textarea id="el-pairs" rows={4} value={pairsText} onChange={(e) => setPairsText(e.target.value)} className="w-full p-2 text-[12.5px] mono" />
          </div>

          <div className="flex items-center gap-3">
            <button type="submit" disabled={fitMutation.isPending} className="btn-primary">Fit demand</button>
            {fitMutation.isPending ? <InlineSpinner label="Fitting..." /> : null}
          </div>
        </form>
        {errMsg ? <div className="mt-3"><ErrorBanner message={errMsg} /></div> : null}
      </SectionBox>

      {fitRes ? (
        <SectionBox title="Fitted Demand & Proceeds Optimum">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3 panel-subtle mb-3">
            {fitRes.fit.model_type === "constant_elasticity" ? (
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Elasticity (95% CI)</div>
                <div className="text-[13px] font-medium mono">
                  {formatDecimal(fitRes.fit.elasticity, 4)} [{formatDecimal(fitRes.fit.ci_lower, 3)}, {formatDecimal(fitRes.fit.ci_upper, 3)}]
                </div>
              </div>
            ) : (
              <div>
                <div className="text-[11px]" style={{ color: "var(--muted)" }}>Linear Slope b (SE)</div>
                <div className="text-[13px] font-medium mono">{formatDecimal(fitRes.fit.b, 4)} ({formatDecimal(fitRes.fit.se_b, 4)})</div>
              </div>
            )}
            <div>
              <div className="text-[11px]" style={{ color: "var(--muted)" }}>R² / n</div>
              <div className="text-[13px] font-medium mono">{formatDecimal(fitRes.fit.r_squared, 4)} / {formatCount(fitRes.fit.n)}</div>
            </div>
            <div>
              <div className="text-[11px]" style={{ color: "var(--muted)" }}>Optimal Price / Vol</div>
              <div className="text-[13px] font-medium mono">{formatPrice(fitRes.optimal_proceeds.optimal_price)} / {formatDecimal(fitRes.optimal_proceeds.expected_volume, 2)}</div>
            </div>
            <div>
              <div className="text-[11px]" style={{ color: "var(--muted)" }}>Max Proceeds (/100)</div>
              <div className="text-[13px] font-medium mono">{formatDecimal(fitRes.optimal_proceeds.max_proceeds_per_100, 2)}</div>
            </div>
          </div>

          <div className="mb-3 text-[12px] p-2 panel-subtle">
            <strong>Optimum note:</strong> {fitRes.optimal_proceeds.note}
          </div>

          <DemandFitChart fittedCurve={fitRes.fitted_curve} observed={observed} />

          <div className="mt-4 pt-3 flex flex-wrap items-end gap-3" style={{ borderTop: "1px solid var(--border)" }}>
            <div className="flex-1 min-w-[220px]">
              <label htmlFor="el-targets" className="block text-[12px] font-medium mb-1">
                Target Raises for {termSheet.id} (comma-separated)
              </label>
              <input id="el-targets" type="text" value={targetsText} onChange={(e) => setTargetsText(e.target.value)} className="w-full px-2 py-1 text-[13px] mono" />
            </div>
            <button type="button" disabled={curveMutation.isPending} onClick={() => curveMutation.mutate()} className="btn-primary">
              Compute trade-off curve
            </button>
            {curveMutation.isPending ? <InlineSpinner label="Solving..." /> : null}
          </div>

          {curveRes ? (
            <div className="mt-4 space-y-3">
              {curveRes.unreachable_targets.length > 0 ? (
                <div className="p-2.5 panel text-[12px] mono" style={{ borderColor: "var(--danger)", color: "var(--danger)" }}>
                  Unreachable targets: {curveRes.unreachable_targets.map((t) => formatDecimal(t, 2)).join(", ")}
                </div>
              ) : null}
              <TradeoffChart points={curveRes.points} />
              <div className="overflow-x-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th className="num">Target Raise</th>
                      <th>Reachable</th>
                      <th className="num">Price (/100)</th>
                      <th className="num">Expected Vol</th>
                      <th className="num">YTM</th>
                      <th>Message</th>
                    </tr>
                  </thead>
                  <tbody>
                    {curveRes.points.map((pt, i) => (
                      <tr key={`${pt.target_raise}-${i}`}>
                        <td className="num">{formatDecimal(pt.target_raise, 2)}</td>
                        <td className="mono" style={{ color: pt.reachable ? "var(--muted)" : "var(--danger)" }}>{pt.reachable ? "YES" : "NO"}</td>
                        <td className="num">{formatPrice(pt.price)}</td>
                        <td className="num">{formatDecimal(pt.expected_volume, 2)}</td>
                        <td className="num"><SignedMono negative={isNegativeValue(pt.ytm)} text={formatYieldPercent(pt.ytm)} /></td>
                        <td className="text-[12px]">{pt.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </SectionBox>
      ) : !fitMutation.isPending ? (
        <EmptyState message="Enter or upload price/volume pairs and click Fit demand." />
      ) : null}
    </div>
  );
}
