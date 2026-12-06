import type { BondTermSheet } from "../types/api";

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function isValidIsoDate(val: string): boolean {
  if (!ISO_DATE_RE.test(val)) {
    return false;
  }
  const [y, m, d] = val.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return (
    dt.getUTCFullYear() === y &&
    dt.getUTCMonth() === m - 1 &&
    dt.getUTCDate() === d
  );
}

export function validateTermSheet(
  sheet: BondTermSheet,
  valuationDate: string
): Record<string, string> {
  const errors: Record<string, string> = {};

  if (!sheet.id.trim()) {
    errors.id = "Bond ID is required";
  }
  if (!sheet.issuer.trim()) {
    errors.issuer = "Issuer is required";
  }
  if (!sheet.currency.trim()) {
    errors.currency = "Currency is required";
  }
  if (!Number.isFinite(sheet.face_value) || sheet.face_value <= 0) {
    errors.face_value = "Face value must be positive";
  }
  if (!isValidIsoDate(sheet.issue_date)) {
    errors.issue_date = "Issue date must be YYYY-MM-DD";
  }
  if (!isValidIsoDate(sheet.maturity_date)) {
    errors.maturity_date = "Maturity date must be YYYY-MM-DD";
  }
  if (
    isValidIsoDate(sheet.issue_date) &&
    isValidIsoDate(sheet.maturity_date) &&
    sheet.maturity_date <= sheet.issue_date
  ) {
    errors.maturity_date = "Maturity must be after issue date";
  }
  if (!isValidIsoDate(valuationDate)) {
    errors.valuation_date = "Valuation date must be YYYY-MM-DD";
  } else if (
    isValidIsoDate(sheet.maturity_date) &&
    valuationDate > sheet.maturity_date
  ) {
    errors.valuation_date = "Valuation date cannot be after maturity date";
  }

  if (!Number.isFinite(sheet.coupon_rate)) {
    errors.coupon_rate = "Coupon rate must be a finite number";
  } else if (sheet.coupon_type === "zero" && sheet.coupon_rate !== 0) {
    errors.coupon_rate = "Zero-coupon bond must have coupon rate 0";
  }

  if (sheet.coupon_type !== "zero" && ![1, 2, 4, 12].includes(sheet.frequency)) {
    errors.frequency = "Coupon-bearing bond frequency must be 1, 2, 4, or 12";
  }
  if (!Number.isInteger(sheet.settlement_days) || sheet.settlement_days < 0) {
    errors.settlement_days = "Settlement days must be a non-negative integer";
  }

  return errors;
}

export function mapApiFieldErrors(
  fieldErrors: Array<{ field: string; message: string }>,
  prefix = "term_sheet."
): Record<string, string> {
  const mapped: Record<string, string> = {};
  for (const item of fieldErrors) {
    if (!item.field || !item.message) continue;
    const key = item.field.startsWith(prefix) ? item.field.slice(prefix.length) : item.field;
    if (!mapped[key]) {
      mapped[key] = item.message;
    }
  }
  return mapped;
}
