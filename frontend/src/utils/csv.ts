import type { BatchBondItemResponse, ScheduleRowResponse } from "../types/api";

function csvCell(val: string | number | boolean | null | undefined): string {
  if (val === null || val === undefined) {
    return "";
  }
  const str = String(val);
  if (str.includes(",") || str.includes('"') || str.includes("\n")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function scheduleToCsv(rows: ScheduleRowResponse[]): string {
  const headers = [
    "period_index",
    "accrual_start",
    "unadjusted_date",
    "adjusted_date",
    "year_fraction",
    "coupon_rate",
    "coupon_amount",
    "principal_amount",
    "amount",
    "discount_factor",
    "pv",
    "is_future",
    "is_stub",
    "kind",
  ];
  const lines = [headers.join(",")];
  for (const r of rows) {
    lines.push(
      [
        r.period_index,
        r.accrual_start,
        r.unadjusted_date,
        r.adjusted_date,
        r.year_fraction,
        r.coupon_rate,
        r.coupon_amount,
        r.principal_amount,
        r.amount,
        r.discount_factor,
        r.pv,
        r.is_future,
        r.is_stub,
        r.kind,
      ]
        .map(csvCell)
        .join(",")
    );
  }
  return lines.join("\n");
}

export function batchResultsToCsv(rows: BatchBondItemResponse[]): string {
  const headers = [
    "index",
    "bond_id",
    "ok",
    "clean_price",
    "dirty_price",
    "accrued_interest",
    "ytm",
    "macaulay_duration",
    "modified_duration",
    "convexity",
    "dv01",
    "workout_date",
    "is_called",
    "error",
  ];
  const lines = [headers.join(",")];
  for (const r of rows) {
    lines.push(
      [
        r.index,
        r.bond_id,
        r.ok,
        r.clean_price,
        r.dirty_price,
        r.accrued_interest,
        r.ytm,
        r.macaulay_duration,
        r.modified_duration,
        r.convexity,
        r.dv01,
        r.workout_date,
        r.is_called,
        r.error,
      ]
        .map(csvCell)
        .join(",")
    );
  }
  return lines.join("\n");
}

export interface ParsedBatchCsv {
  bonds: Array<Record<string, unknown>>;
  yields: unknown[];
}

export function parseBatchCsv(text: string): ParsedBatchCsv {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);
  if (lines.length < 2) {
    throw new Error("CSV must contain a header row and at least one bond row");
  }
  const headers = lines[0].split(",").map((h) => h.trim());
  const yIdx = headers.indexOf("ytm");
  if (yIdx === -1) {
    throw new Error("CSV must include a 'ytm' column");
  }

  const numericCols = new Set(["face_value", "coupon_rate", "frequency", "settlement_days", "spread"]);
  const boolCols = new Set(["end_of_month"]);
  const bonds: Array<Record<string, unknown>> = [];
  const yields: unknown[] = [];

  for (let i = 1; i < lines.length; i++) {
    const cols = lines[i].split(",").map((c) => c.trim());
    const bond: Record<string, unknown> = {};
    let yVal: unknown = null;
    for (let j = 0; j < headers.length; j++) {
      const key = headers[j];
      const raw = cols[j] ?? "";
      if (j === yIdx) {
        yVal = raw === "" ? null : Number(raw);
        continue;
      }
      if (raw === "") {
        continue;
      }
      if (numericCols.has(key)) {
        bond[key] = Number(raw);
      } else if (boolCols.has(key)) {
        bond[key] = raw.toLowerCase() === "true";
      } else {
        bond[key] = raw;
      }
    }
    bonds.push(bond);
    yields.push(yVal);
  }
  return { bonds, yields };
}
