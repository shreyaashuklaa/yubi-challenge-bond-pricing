import { describe, expect, it } from "vitest";
import { batchResultsToCsv, parseBatchCsv, scheduleToCsv } from "./csv";

describe("CSV export and import", () => {
  it("exports schedule rows cleanly", () => {
    const csv = scheduleToCsv([
      {
        period_index: 0,
        accrual_start: "2025-01-15",
        unadjusted_date: "2025-07-15",
        adjusted_date: "2025-07-15",
        year_fraction: 0.5,
        coupon_rate: 0.05,
        coupon_amount: 2.5,
        principal_amount: 0,
        amount: 2.5,
        discount_factor: 0.9756,
        pv: 2.439,
        is_future: true,
        is_stub: false,
        kind: "coupon",
      },
    ]);
    const lines = csv.split("\n");
    expect(lines).toHaveLength(2);
    expect(lines[0]).toContain("unadjusted_date,adjusted_date");
    expect(lines[1]).toContain("2025-07-15,2025-07-15,0.5");
  });

  it("parses batch CSV and exports batch results with escaping", () => {
    const raw = [
      "id,issuer,currency,face_value,issue_date,maturity_date,coupon_type,coupon_rate,frequency,day_count,business_day_convention,calendar,settlement_days,ytm",
      "B1,US Treasury,USD,1000,2024-01-15,2030-01-15,fixed,0.05,2,ACT/ACT ICMA,Modified Following,US,1,0.048",
    ].join("\n");
    const parsed = parseBatchCsv(raw);
    expect(parsed.bonds).toHaveLength(1);
    expect(parsed.bonds[0].face_value).toBe(1000);
    expect(parsed.yields).toEqual([0.048]);

    const out = batchResultsToCsv([
      {
        index: 0,
        bond_id: "B1",
        ok: false,
        error: 'Bad field, "coupon"',
        clean_price: null,
        dirty_price: null,
        accrued_interest: null,
        ytm: null,
        macaulay_duration: null,
        modified_duration: null,
        convexity: null,
        dv01: null,
        workout_date: null,
        is_called: null,
      },
    ]);
    expect(out).toContain('"Bad field, ""coupon"""');
  });
});
