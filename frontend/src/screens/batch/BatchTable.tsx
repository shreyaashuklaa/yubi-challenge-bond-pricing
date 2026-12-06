import { useMemo, useState } from "react";
import { EmptyState, SignedMono } from "../../components/StatusViews";
import type { BatchBondItemResponse } from "../../types/api";
import {
  formatConvexity,
  formatCount,
  formatDuration,
  formatDv01,
  formatPrice,
  formatYieldPercent,
  isNegativeValue,
} from "../../utils/format";

type SortKey = "index" | "bond_id" | "clean_price" | "ytm" | "modified_duration" | "dv01";
const WINDOW_SIZE = 200;

interface BatchTableProps {
  rows: BatchBondItemResponse[];
}

export function BatchTable({ rows }: BatchTableProps) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "ok" | "error">("all");
  const [sortKey, setSortKey] = useState<SortKey>("index");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [offset, setOffset] = useState(0);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((r) => {
      if (statusFilter === "ok" && !r.ok) return false;
      if (statusFilter === "error" && r.ok) return false;
      if (q && !r.bond_id.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rows, query, statusFilter]);

  const sorted = useMemo(() => {
    const copy = [...filtered];
    copy.sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av === null && bv === null) return 0;
      if (av === null) return 1;
      if (bv === null) return -1;
      if (typeof av === "string" && typeof bv === "string") {
        return sortDir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
      }
      return sortDir === "asc" ? Number(av) - Number(bv) : Number(bv) - Number(av);
    });
    return copy;
  }, [filtered, sortKey, sortDir]);

  const safeOffset = offset >= sorted.length ? 0 : offset;
  const windowed = sorted.slice(safeOffset, safeOffset + WINDOW_SIZE);

  function toggleSort(key: SortKey) {
    setOffset(0);
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  }

  function arrow(key: SortKey): string {
    if (sortKey !== key) return "";
    return sortDir === "asc" ? " ^" : " v";
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="batch-filter-id" className="text-[12px] font-medium">Filter ID</label>
          <input
            id="batch-filter-id"
            type="text"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setOffset(0); }}
            placeholder="Bond ID..."
            className="px-2 py-1 text-[12.5px] mono w-44"
          />
          <label htmlFor="batch-filter-status" className="text-[12px] font-medium ml-2">Status</label>
          <select
            id="batch-filter-status"
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value as "all" | "ok" | "error"); setOffset(0); }}
            className="px-2 py-1 text-[12.5px]"
          >
            <option value="all">All ({formatCount(rows.length)})</option>
            <option value="ok">Succeeded</option>
            <option value="error">Errors only</option>
          </select>
        </div>

        {sorted.length > WINDOW_SIZE ? (
          <div className="flex items-center gap-2 text-[12px] mono">
            <span>
              Rows {formatCount(safeOffset + 1)}-{formatCount(Math.min(safeOffset + WINDOW_SIZE, sorted.length))} of {formatCount(sorted.length)}
            </span>
            <button
              type="button"
              className="btn-secondary text-[12px]"
              disabled={safeOffset === 0}
              onClick={() => setOffset(Math.max(0, safeOffset - WINDOW_SIZE))}
            >
              Prev
            </button>
            <button
              type="button"
              className="btn-secondary text-[12px]"
              disabled={safeOffset + WINDOW_SIZE >= sorted.length}
              onClick={() => setOffset(safeOffset + WINDOW_SIZE)}
            >
              Next
            </button>
          </div>
        ) : null}
      </div>

      {windowed.length === 0 ? (
        <EmptyState message="No batch rows match the current filter." />
      ) : (
        <div className="overflow-x-auto max-h-[420px] overflow-y-auto">
          <table className="data-table">
            <thead className="sticky top-0 z-10">
              <tr>
                <th><button type="button" onClick={() => toggleSort("index")}>#{arrow("index")}</button></th>
                <th><button type="button" onClick={() => toggleSort("bond_id")}>Bond ID{arrow("bond_id")}</button></th>
                <th>Status</th>
                <th className="num"><button type="button" onClick={() => toggleSort("clean_price")}>Clean{arrow("clean_price")}</button></th>
                <th className="num">Dirty</th>
                <th className="num">Accrued</th>
                <th className="num"><button type="button" onClick={() => toggleSort("ytm")}>YTM{arrow("ytm")}</button></th>
                <th className="num"><button type="button" onClick={() => toggleSort("modified_duration")}>Mod Dur{arrow("modified_duration")}</button></th>
                <th className="num">Conv</th>
                <th className="num"><button type="button" onClick={() => toggleSort("dv01")}>DV01{arrow("dv01")}</button></th>
                <th>Workout</th>
              </tr>
            </thead>
            <tbody>
              {windowed.map((r) => (
                <tr key={r.index}>
                  <td className="mono">{r.index}</td>
                  <td className="mono font-medium">{r.bond_id}</td>
                  <td className="mono" style={{ color: r.ok ? "var(--muted)" : "var(--danger)" }}>{r.ok ? "OK" : "ERR"}</td>
                  <td className="num">{formatPrice(r.clean_price)}</td>
                  <td className="num">{formatPrice(r.dirty_price)}</td>
                  <td className="num">{formatPrice(r.accrued_interest)}</td>
                  <td className="num"><SignedMono negative={isNegativeValue(r.ytm)} text={formatYieldPercent(r.ytm)} /></td>
                  <td className="num">{formatDuration(r.modified_duration)}</td>
                  <td className="num">{formatConvexity(r.convexity)}</td>
                  <td className="num">{formatDv01(r.dv01)}</td>
                  <td className="mono">{r.workout_date ?? "n/a"}{r.is_called ? " (call)" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
