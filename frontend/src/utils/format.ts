function shiftDecimal(value: number, places: number): number {
  if (!Number.isFinite(value)) {
    return Number.NaN;
  }
  if (value === 0) {
    return 0;
  }
  const neg = value < 0;
  const raw = Math.abs(value).toString();
  const [mantissa, expStr] = raw.split(/[eE]/);
  const exp = expStr ? Number.parseInt(expStr, 10) : 0;
  const [intPart, fracPart = ""] = mantissa.split(".");
  const digits = `${intPart}${fracPart}`;
  const totalExp = exp - fracPart.length + places;
  let shifted: string;
  if (totalExp >= 0) {
    shifted = `${digits}${"0".repeat(totalExp)}`;
  } else {
    const pos = digits.length + totalExp;
    shifted = pos > 0 ? `${digits.slice(0, pos)}.${digits.slice(pos)}` : `0.${"0".repeat(-pos)}${digits}`;
  }
  const result = Number(neg ? `-${shifted}` : shifted);
  return result === 0 ? 0 : result;
}

export function percentToDecimal(percent: number): number {
  return shiftDecimal(percent, -2);
}

export function decimalToPercent(decimal: number): number {
  return shiftDecimal(decimal, 2);
}

export function formatPrice(value: number | null | undefined): string {
  return formatDecimal(value, 4);
}

export function formatYieldPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "n/a";
  }
  return `${formatDecimal(decimalToPercent(value), 4)}%`;
}

export function formatDuration(value: number | null | undefined): string {
  return formatDecimal(value, 3);
}

export function formatDv01(value: number | null | undefined): string {
  return formatDecimal(value, 4);
}

export function formatConvexity(value: number | null | undefined): string {
  return formatDecimal(value, 4);
}

export function formatDecimal(
  value: number | null | undefined,
  decimals = 4
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "n/a";
  }
  return value.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "n/a";
  }
  return Math.round(value).toLocaleString("en-US");
}

export function isNegativeValue(value: number | null | undefined): boolean {
  return value !== null && value !== undefined && Number.isFinite(value) && value < 0;
}
