import React from "react";

export type NavTab =
  | "pricer"
  | "cashflows"
  | "risk"
  | "batch"
  | "elasticity"
  | "benchmarks";

export const NAV_ITEMS: Array<{ id: NavTab; label: string; title: string }> = [
  { id: "pricer", label: "Pricer", title: "Bond Pricer" },
  { id: "cashflows", label: "Cash Flows", title: "Cash-Flow Schedule" },
  { id: "risk", label: "Risk", title: "Risk & Sensitivities" },
  { id: "batch", label: "Batch", title: "Batch Valuation" },
  { id: "elasticity", label: "Elasticity", title: "Price Elasticity & Trade-Off" },
  { id: "benchmarks", label: "Benchmarks", title: "Benchmarks & Invariants" },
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
  children,
}: LayoutProps) {
  return (
    <div className={darkMode ? "dark" : ""}>
      <div
        className="min-h-screen flex flex-col md:flex-row"
        style={{ backgroundColor: "var(--bg)", color: "var(--text)" }}
      >
        <aside
          className="w-full md:w-[180px] shrink-0 flex flex-row md:flex-col justify-between px-3 py-2 md:py-4 md:px-3"
          style={{
            backgroundColor: "var(--panel)",
            borderBottom: "1px solid var(--border)",
            borderRight: "1px solid var(--border)",
          }}
        >
          <div className="flex flex-row md:flex-col items-center md:items-stretch gap-3 md:gap-0 w-full">
            <div
              className="md:pb-3 md:mb-3 pr-3 md:pr-0 shrink-0"
              style={{ borderBottom: "1px solid var(--border)" }}
            >
              <div className="text-[14px] font-semibold leading-tight">
                Bond Engine
              </div>
              <div className="text-[11px] hidden md:block" style={{ color: "var(--muted)" }}>
                Fixed Income Desk
              </div>
            </div>

            <nav
              aria-label="Primary navigation"
              className="flex flex-row md:flex-col gap-1 overflow-x-auto"
            >
              {NAV_ITEMS.map((item) => {
                const active = item.id === activeTab;
                return (
                  <a
                    key={item.id}
                    href={`#/${item.id}`}
                    aria-current={active ? "page" : undefined}
                    className="px-2.5 py-1.5 text-[13px] whitespace-nowrap block"
                    style={{
                      borderLeft: active ? "2px solid var(--accent)" : "2px solid transparent",
                      fontWeight: active ? 600 : 400,
                      color: active ? "var(--text)" : "var(--muted)",
                    }}
                  >
                    {item.label}
                  </a>
                );
              })}
            </nav>
          </div>

          <div
            className="hidden md:block pt-3 mt-4"
            style={{ borderTop: "1px solid var(--border)" }}
          >
            <button
              type="button"
              onClick={onToggleDarkMode}
              className="btn-secondary w-full text-left text-[12px]"
            >
              Theme: {darkMode ? "Dark" : "Light"}
            </button>
          </div>
        </aside>

        <div className="flex-1 min-w-0 p-4 md:p-6">
          <div className="max-w-[1100px]">
            <header
              className="flex flex-wrap items-center justify-between gap-3 pb-3 mb-4"
              style={{ borderBottom: "1px solid var(--border)" }}
            >
              <h1 className="text-[18px] font-semibold m-0">{pageTitle}</h1>

              <div className="flex items-center gap-2">
                <label
                  htmlFor="global-valuation-date"
                  className="text-[12px] font-medium"
                  style={{ color: "var(--muted)" }}
                >
                  Valuation Date
                </label>
                <div>
                  <input
                    id="global-valuation-date"
                    type="date"
                    value={valuationDate}
                    onChange={(e) => onChangeValuationDate(e.target.value)}
                    onBlur={onBlurValuationDate}
                    className="mono px-2 py-1 text-[12.5px]"
                  />
                  {valuationDateError ? (
                    <div className="text-[11px] mt-0.5" style={{ color: "var(--danger)" }}>
                      {valuationDateError}
                    </div>
                  ) : null}
                </div>
              </div>
            </header>

            <main>{children}</main>
          </div>
        </div>
      </div>
    </div>
  );
}
