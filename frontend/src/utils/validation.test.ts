import { describe, expect, it } from "vitest";
import type { BondTermSheet } from "../types/api";
import { isValidIsoDate, mapApiFieldErrors, validateTermSheet } from "./validation";

function baseSheet(): BondTermSheet {
  return {
    id: "TEST-1",
    issuer: "Treasury",
    currency: "USD",
    face_value: 1000,
    issue_date: "2024-01-15",
    maturity_date: "2030-01-15",
    coupon_type: "fixed",
    coupon_rate: 0.05,
    frequency: 2,
    day_count: "30/360 US",
    business_day_convention: "Modified Following",
    calendar: "US",
    settlement_days: 1,
  };
}

describe("term sheet validation", () => {
  it("accepts a valid term sheet", () => {
    expect(validateTermSheet(baseSheet(), "2026-12-05")).toEqual({});
  });

  it("rejects maturity on or before issue date", () => {
    const errs = validateTermSheet(
      { ...baseSheet(), issue_date: "2030-01-15", maturity_date: "2030-01-15" },
      "2026-12-05"
    );
    expect(errs.maturity_date).toBe("Maturity must be after issue date");
  });

  it("rejects non-zero coupon on zero-coupon bond and bad dates", () => {
    const errs = validateTermSheet(
      { ...baseSheet(), coupon_type: "zero", coupon_rate: 0.04 },
      "2026-02-30"
    );
    expect(errs.coupon_rate).toBe("Zero-coupon bond must have coupon rate 0");
    expect(errs.valuation_date).toBe("Valuation date must be YYYY-MM-DD");
    expect(isValidIsoDate("2024-02-29")).toBe(true);
    expect(isValidIsoDate("2025-02-29")).toBe(false);
  });

  it("maps backend term_sheet field errors to form field keys", () => {
    expect(
      mapApiFieldErrors([
        { field: "term_sheet.maturity_date", message: "bad maturity" },
        { field: "valuation_date", message: "bad val date" },
      ])
    ).toEqual({
      maturity_date: "bad maturity",
      valuation_date: "bad val date",
    });
  });
});
