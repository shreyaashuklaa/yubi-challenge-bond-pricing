import { describe, expect, it } from "vitest";
import {
  decimalToPercent,
  formatCount,
  formatDuration,
  formatDv01,
  formatPrice,
  formatYieldPercent,
  isNegativeValue,
  percentToDecimal,
} from "./format";

describe("format utilities", () => {
  it("formats prices, yields, durations, DV01, and counts consistently", () => {
    expect(formatPrice(101.25)).toBe("101.2500");
    expect(formatPrice(1234567.89123)).toBe("1,234,567.8912");
    expect(formatYieldPercent(0.0525)).toBe("5.2500%");
    expect(formatYieldPercent(-0.0045)).toBe("-0.4500%");
    expect(formatDuration(12.3456)).toBe("12.346");
    expect(formatDv01(0.04126)).toBe("0.0413");
    expect(formatCount(100000)).toBe("100,000");
  });

  it("renders null, undefined, and non-finite values as n/a", () => {
    expect(formatPrice(null)).toBe("n/a");
    expect(formatPrice(undefined)).toBe("n/a");
    expect(formatPrice(Number.NaN)).toBe("n/a");
    expect(formatYieldPercent(null)).toBe("n/a");
    expect(formatDuration(Number.POSITIVE_INFINITY)).toBe("n/a");
    expect(formatCount(null)).toBe("n/a");
  });

  it("detects negative finite values", () => {
    expect(isNegativeValue(-0.0001)).toBe(true);
    expect(isNegativeValue(0)).toBe(false);
    expect(isNegativeValue(100)).toBe(false);
    expect(isNegativeValue(null)).toBe(false);
  });

  it("converts between percent and decimal without IEEE-754 artefacts", () => {
    expect(percentToDecimal(5.1)).toBe(0.051);
    expect(JSON.stringify(percentToDecimal(5.1))).toBe("0.051");
    expect(percentToDecimal(0.07)).toBe(0.0007);
    expect(percentToDecimal(-0.45)).toBe(-0.0045);
    expect(percentToDecimal(-5.1)).toBe(-0.051);
    expect(Object.is(percentToDecimal(0), 0)).toBe(true);
    expect(Object.is(percentToDecimal(-0), 0)).toBe(true);

    expect(decimalToPercent(0.051)).toBe(5.1);
    expect(decimalToPercent(0.0007)).toBe(0.07);
    expect(decimalToPercent(0.29)).toBe(29);
    expect(decimalToPercent(0.14)).toBe(14);
    expect(decimalToPercent(-0.0045)).toBe(-0.45);
    expect(decimalToPercent(-0.051)).toBe(-5.1);
    expect(Object.is(decimalToPercent(0), 0)).toBe(true);
    expect(Object.is(decimalToPercent(-0), 0)).toBe(true);

    expect(formatYieldPercent(0.051)).toBe("5.1000%");
    expect(formatYieldPercent(0.0007)).toBe("0.0700%");
    expect(formatYieldPercent(0)).toBe("0.0000%");
  });
});
