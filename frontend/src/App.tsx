import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, fetchSamples } from "./api/client";
import { Layout, NAV_ITEMS, type NavTab } from "./components/Layout";
import { EmptyState } from "./components/StatusViews";
import { BatchScreen } from "./screens/batch/BatchScreen";
import { CashFlowsScreen } from "./screens/cashflows/CashFlowsScreen";
import { ElasticityScreen } from "./screens/elasticity/ElasticityScreen";
import { PricerScreen } from "./screens/pricer/PricerScreen";
import { RiskScreen } from "./screens/risk/RiskScreen";
import type { BondTermSheet } from "./types/api";
import { isValidIsoDate } from "./utils/validation";

const INITIAL_BOND: BondTermSheet = {
  id: "IN-GSEC-2034",
  issuer: "Government of India",
  currency: "INR",
  face_value: 1000,
  issue_date: "2024-04-15",
  maturity_date: "2034-04-15",
  coupon_type: "fixed",
  coupon_rate: 0.0718,
  frequency: 2,
  day_count: "30/360 US",
  business_day_convention: "Modified Following",
  calendar: "IN",
  settlement_days: 1,
  end_of_month: true,
  stub_convention: "short_front",
};

function parseHashTab(): NavTab {
  const raw = window.location.hash.replace(/^#\/?/, "").toLowerCase();
  const match = NAV_ITEMS.find((item) => item.id === raw);
  return match ? match.id : "pricer";
}

function initialDarkMode(): boolean {
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }
  return false;
}

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>(() => parseHashTab());
  const [darkMode, setDarkMode] = useState<boolean>(() => initialDarkMode());
  const [termSheet, setTermSheet] = useState<BondTermSheet>(INITIAL_BOND);
  const [valuationDate, setValuationDate] = useState("2026-12-05");
  const [valDateTouched, setValDateTouched] = useState(false);
  const [ytm, setYtm] = useState(0.0685);

  useEffect(() => {
    if (!window.location.hash) {
      window.location.hash = "#/pricer";
    }
    const onHashChange = () => setActiveTab(parseHashTab());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const samplesQuery = useQuery({
    queryKey: ["samples"],
    queryFn: fetchSamples,
    retry: false,
  });

  useEffect(() => {
    if (samplesQuery.data && samplesQuery.data.samples.length > 0) {
      const first = samplesQuery.data.samples[0];
      setTermSheet(first);
      setValuationDate(samplesQuery.data.valuation_date);
      const y = samplesQuery.data.yields[first.id];
      if (typeof y === "number") {
        setYtm(y);
      }
    }
  }, [samplesQuery.data]);

  const valDateError =
    valDateTouched && !isValidIsoDate(valuationDate)
      ? "Valuation date must be YYYY-MM-DD"
      : undefined;

  const currentNav = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];
  const samplesError =
    samplesQuery.isError && samplesQuery.error instanceof ApiError
      ? samplesQuery.error
      : null;

  return (
    <Layout
      activeTab={activeTab}
      pageTitle={currentNav.title}
      valuationDate={valuationDate}
      valuationDateError={valDateError}
      onChangeValuationDate={setValuationDate}
      onBlurValuationDate={() => setValDateTouched(true)}
      darkMode={darkMode}
      onToggleDarkMode={() => setDarkMode((p) => !p)}
    >
      {activeTab === "pricer" ? (
        <PricerScreen
          termSheet={termSheet}
          onChangeTermSheet={setTermSheet}
          valuationDate={valuationDate}
          onChangeValuationDate={setValuationDate}
          ytmInput={ytm}
          onChangeYtmInput={setYtm}
          rateCurve={samplesQuery.data?.rate_curve ?? null}
          samplesData={samplesQuery.data}
          samplesLoading={samplesQuery.isLoading}
          samplesError={samplesError}
          onRetrySamples={() => void samplesQuery.refetch()}
        />
      ) : activeTab === "cashflows" ? (
        <CashFlowsScreen
          termSheet={termSheet}
          valuationDate={valuationDate}
          ytmInput={ytm}
          onChangeYtmInput={setYtm}
          rateCurve={samplesQuery.data?.rate_curve ?? null}
        />
      ) : activeTab === "risk" ? (
        <RiskScreen
          termSheet={termSheet}
          valuationDate={valuationDate}
          ytmInput={ytm}
          onChangeYtmInput={setYtm}
          rateCurve={samplesQuery.data?.rate_curve ?? null}
        />
      ) : activeTab === "batch" ? (
        <BatchScreen
          valuationDate={valuationDate}
          rateCurve={samplesQuery.data?.rate_curve ?? null}
          samplesData={samplesQuery.data}
          samplesLoading={samplesQuery.isLoading}
        />
      ) : activeTab === "elasticity" ? (
        <ElasticityScreen
          termSheet={termSheet}
          valuationDate={valuationDate}
          rateCurve={samplesQuery.data?.rate_curve ?? null}
        />
      ) : (
        <EmptyState message={`${currentNav.label} screen is queued next.`} />
      )}
    </Layout>
  );
}

export default App;
