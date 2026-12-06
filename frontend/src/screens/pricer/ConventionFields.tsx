import { decimalToPercent, percentToDecimal } from "../../utils/format";
import type {
  BondTermSheet,
  BusinessDayConvention,
  CouponType,
  DayCountConvention,
  StubConvention,
} from "../../types/api";

interface ConventionFieldsProps {
  termSheet: BondTermSheet;
  errors: Record<string, string>;
  onChange: (sheet: BondTermSheet) => void;
  onBlurField: (field: string) => void;
}

const DAY_COUNTS: DayCountConvention[] = [
  "30/360 US",
  "30E/360",
  "ACT/360",
  "ACT/365",
  "ACT/ACT ISDA",
  "ACT/ACT ICMA",
];

const BDCS: BusinessDayConvention[] = [
  "Modified Following",
  "Following",
  "Preceding",
  "Unadjusted",
];

const COUPON_TYPES: CouponType[] = [
  "fixed",
  "zero",
  "step_up",
  "amortizing",
  "floating",
  "callable",
];

const STUBS: StubConvention[] = [
  "short_front",
  "long_front",
  "short_back",
  "long_back",
];

export function ConventionFields({
  termSheet,
  errors,
  onChange,
  onBlurField,
}: ConventionFieldsProps) {
  function setField<K extends keyof BondTermSheet>(key: K, val: BondTermSheet[K]) {
    onChange({ ...termSheet, [key]: val });
  }

  function handleSelectEscape(e: React.KeyboardEvent<HTMLSelectElement>) {
    if (e.key === "Escape") {
      e.currentTarget.blur();
    }
  }

  const labelCls = "block text-[12px] font-medium mb-1";
  const inputCls = "w-full px-2 py-1 text-[13px]";

  return (
    <div>
      <div
        className="text-[12px] font-semibold uppercase tracking-wide mb-2"
        style={{ color: "var(--muted)" }}
      >
        Schedule &amp; Conventions
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ts-type" className={labelCls}>Coupon Type</label>
          <select
            id="ts-type"
            value={termSheet.coupon_type}
            onKeyDown={handleSelectEscape}
            onChange={(e) => {
              const next = e.target.value as CouponType;
              onChange({
                ...termSheet,
                coupon_type: next,
                coupon_rate: next === "zero" ? 0 : termSheet.coupon_rate,
              });
            }}
            className={inputCls}
          >
            {COUPON_TYPES.map((ct) => (
              <option key={ct} value={ct}>{ct}</option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="ts-cpn" className={labelCls}>Coupon Rate</label>
          <div className="flex items-center gap-1.5">
            <input
              id="ts-cpn"
              type="number"
              step="0.001"
              value={decimalToPercent(termSheet.coupon_rate)}
              onChange={(e) => setField("coupon_rate", percentToDecimal(Number(e.target.value)))}
              onBlur={() => onBlurField("coupon_rate")}
              className={`${inputCls} mono`}
            />
            <span className="text-[12px]" style={{ color: "var(--muted)" }}>%</span>
          </div>
          {errors.coupon_rate ? (
            <div className="text-[11px] mt-0.5" style={{ color: "var(--danger)" }}>
              {errors.coupon_rate}
            </div>
          ) : null}
        </div>

        <div>
          <label htmlFor="ts-freq" className={labelCls}>Frequency</label>
          <select
            id="ts-freq"
            value={termSheet.frequency}
            onKeyDown={handleSelectEscape}
            onChange={(e) => setField("frequency", Number(e.target.value))}
            onBlur={() => onBlurField("frequency")}
            className={inputCls}
          >
            <option value={0}>0 (Zero)</option>
            <option value={1}>1 (Annual)</option>
            <option value={2}>2 (Semi-Annual)</option>
            <option value={4}>4 (Quarterly)</option>
            <option value={12}>12 (Monthly)</option>
          </select>
          {errors.frequency ? (
            <div className="text-[11px] mt-0.5" style={{ color: "var(--danger)" }}>
              {errors.frequency}
            </div>
          ) : null}
        </div>

        <div>
          <label htmlFor="ts-dc" className={labelCls}>Day Count</label>
          <select
            id="ts-dc"
            value={termSheet.day_count}
            onKeyDown={handleSelectEscape}
            onChange={(e) => setField("day_count", e.target.value as DayCountConvention)}
            className={inputCls}
          >
            {DAY_COUNTS.map((dc) => (
              <option key={dc} value={dc}>{dc}</option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="ts-bdc" className={labelCls}>Business Day Convention</label>
          <select
            id="ts-bdc"
            value={termSheet.business_day_convention}
            onKeyDown={handleSelectEscape}
            onChange={(e) => setField("business_day_convention", e.target.value as BusinessDayConvention)}
            className={inputCls}
          >
            {BDCS.map((b) => (
              <option key={b} value={b}>{b}</option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="ts-cal" className={labelCls}>Calendar</label>
          <select
            id="ts-cal"
            value={termSheet.calendar}
            onKeyDown={handleSelectEscape}
            onChange={(e) => setField("calendar", e.target.value)}
            className={inputCls}
          >
            <option value="US">US</option>
            <option value="UK">UK</option>
            <option value="TARGET">TARGET</option>
            <option value="IN">IN</option>
            <option value="weekend_only">weekend_only</option>
          </select>
        </div>

        <div>
          <label htmlFor="ts-settle" className={labelCls}>Settlement Lag</label>
          <div className="flex items-center gap-1.5">
            <input
              id="ts-settle"
              type="number"
              min={0}
              max={30}
              value={termSheet.settlement_days}
              onChange={(e) => setField("settlement_days", Number(e.target.value))}
              onBlur={() => onBlurField("settlement_days")}
              className={`${inputCls} mono`}
            />
            <span className="text-[12px]" style={{ color: "var(--muted)" }}>days</span>
          </div>
          {errors.settlement_days ? (
            <div className="text-[11px] mt-0.5" style={{ color: "var(--danger)" }}>
              {errors.settlement_days}
            </div>
          ) : null}
        </div>

        <div>
          <label htmlFor="ts-stub" className={labelCls}>Stub Convention</label>
          <select
            id="ts-stub"
            value={termSheet.stub_convention ?? "short_front"}
            onKeyDown={handleSelectEscape}
            onChange={(e) => setField("stub_convention", e.target.value as StubConvention)}
            className={inputCls}
          >
            {STUBS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="mt-2.5">
        <label htmlFor="ts-eom" className="inline-flex items-center gap-2 text-[12.5px]">
          <input
            id="ts-eom"
            type="checkbox"
            checked={termSheet.end_of_month ?? true}
            onChange={(e) => setField("end_of_month", e.target.checked)}
          />
          <span>End-of-month rule</span>
        </label>
      </div>
    </div>
  );
}
