import React from "react";

export type NavTab =
  | "pricer"
  | "cashflows"
  | "risk"
  | "batch"
  | "elasticity"
  | "benchmarks";

export const NAV_ITEMS: Array<{ id: NavTab; label: string; title: string }> = [
  { id: "pricer", label: "Pricer", title: "Bond pricer" },
  { id: "cashflows", label: "Cash Flows", title: "Cash-flow schedule" },
  { id: "risk", label: "Risk", title: "Risk & sensitivities" },
  { id: "batch", label: "Batch", title: "Batch valuation" },
  { id: "elasticity", label: "Elasticity", title: "Price elasticity & trade-off" },
  { id: "benchmarks", label: "Benchmarks", title: "Benchmarks & invariants" },
];

interface LayoutProps {
  activeTab: NavTab;
  pageTitle: string;
  valuationDate: string;
  valuationDateError?: string;
  onChangeValuationDate: (next: string) => void;
  onBlurValuationDate?: () => void;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  engineVersion?: string | null;
  apiOk: boolean;
  children: React.ReactNode;
}

export function Layout({
  activeTab,
  pageTitle,
  valuationDate,
  valuationDateError,
  onChangeValuationDate,
  onBlurValuationDate,
  darkMode,
  onToggleDarkMode,
  engineVersion,
  apiOk,
  children,
}: LayoutProps) {
  return (
    <div className={darkMode ? "dark" : ""}>
      <div
        className="min-h-screen flex flex-col md:flex-row"
        style={{ backgroundColor: "var(--paper)", color: "var(--ink)" }}
      >
        <aside
          className="w-full md:w-[168px] shrink-0 flex flex-row md:flex-col justify-between px-3 py-2 md:py-5 md:px-3"
          style={{
            backgroundColor: "var(--sidebar-bg)",
            color: "var(--sidebar-text)",
            borderRight: "1px solid var(--sidebar-rule)",
          }}
        >
          <div className="flex flex-row md:flex-col items-center md:items-stretch gap-3 md:gap-0 w-full">
            <div
              className="md:pb-3 md:mb-2 pr-3 md:pr-0 shrink-0"
              style={{ borderBottom: "1px solid var(--sidebar-rule)" }}
            >
              <div className="text-[14px] font-semibold leading-tight text-[#ffffff]">
                Bond pricer
              </div>
            </div>

            <nav aria-label="Primary navigation" className="flex flex-row md:flex-col gap-0.5 overflow-x-auto">
              {NAV_ITEMS.map((item) => {
                const active = item.id === activeTab;
                return (
                  <a
                    key={item.id}
                    href={`#/${item.id}`}
                    aria-current={active ? "page" : undefined}
                    className="px-2.5 py-[8px] text-[13px] whitespace-nowrap block"
                    style={{
                      borderLeft: active ? "2px solid var(--accent-light)" : "2px solid transparent",
                      fontWeight: active ? 600 : 400,
                      color: active ? "var(--sidebar-active)" : "var(--sidebar-text)",
                    }}
                  >
                    {item.label}
                  </a>
                );
              })}
            </nav>
          </div>

          <div className="hidden md:flex flex-col gap-1 pt-3 mt-4" style={{ borderTop: "1px solid var(--sidebar-rule)" }}>
            <button
              type="button"
              onClick={onToggleDarkMode}
              className="bg-transparent border-0 p-0 text-left text-[12px] underline cursor-pointer"
              style={{ color: "var(--sidebar-text)" }}
            >
              {darkMode ? "Light" : "Dark"}
            </button>
            <div className="text-[11px] mono" style={{ color: "var(--muted)" }}>
              {engineVersion ? `v${engineVersion}` : "v—"}
            </div>
          </div>
        </aside>

        <div className="flex-1 min-w-0 flex flex-col justify-between p-6 pb-3">
          <div className="max-w-[1040px] w-full">
            <header
              className="flex flex-wrap items-center justify-between gap-3 pb-3 mb-5"
              style={{ borderBottom: "1px solid var(--rule)" }}
            >
              <h1 className="text-[17px] font-semibold m-0">{pageTitle}</h1>

              <div className="flex items-start gap-2">
                <label
                  htmlFor="global-valuation-date"
                  className="text-[12px] pt-[6px]"
                  style={{ color: "var(--muted)" }}
                >
                  Valuation date
                </label>
                <div>
                  <input
                    id="global-valuation-date"
                    type="text"
                    placeholder="YYYY-MM-DD"
                    value={valuationDate}
                    onChange={(e) => onChangeValuationDate(e.target.value)}
                    onBlur={onBlurValuationDate}
                    className="mono w-[130px]"
                  />
                  {valuationDateError ? (
                    <div className="text-[11px] mt-0.5" style={{ color: "var(--negative)" }}>
                      {valuationDateError}
                    </div>
                  ) : null}
                </div>
              </div>
            </header>

            <main>{children}</main>
          </div>

          <footer
            className="max-w-[1040px] w-full h-[24px] mt-6 pt-1 flex items-center text-[11px] mono"
            style={{
              borderTop: "1px solid var(--rule)",
              color: apiOk ? "var(--muted)" : "var(--negative)",
            }}
          >
            {apiOk
              ? `Valuation ${valuationDate || "—"} | API ok | engine v${engineVersion ?? "—"}`
              : `Valuation ${valuationDate || "—"} | API unreachable`}
          </footer>
        </div>
      </div>
    </div>
  );
}
