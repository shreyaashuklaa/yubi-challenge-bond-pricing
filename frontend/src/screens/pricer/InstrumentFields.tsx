import type { BondTermSheet } from "../../types/api";

interface InstrumentFieldsProps {
  termSheet: BondTermSheet;
  errors: Record<string, string>;
  onChange: (sheet: BondTermSheet) => void;
  onBlurField: (field: string) => void;
}

function FieldError({ msg }: { msg?: string }) {
  if (!msg) return null;
  return (
    <div className="text-[11px] mt-0.5" style={{ color: "var(--danger)" }}>
      {msg}
    </div>
  );
}

export function InstrumentFields({
  termSheet,
  errors,
  onChange,
  onBlurField,
}: InstrumentFieldsProps) {
  function setField<K extends keyof BondTermSheet>(key: K, val: BondTermSheet[K]) {
    onChange({ ...termSheet, [key]: val });
  }

  const labelCls = "block text-[12px] font-medium mb-1";
  const inputCls = "w-full px-2 py-1 text-[13px]";

  return (
    <div>
      <div
        className="text-[12px] font-semibold uppercase tracking-wide mb-2"
        style={{ color: "var(--muted)" }}
      >
        Instrument
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ts-id" className={labelCls}>Bond ID</label>
          <input
            id="ts-id"
            type="text"
            value={termSheet.id}
            onChange={(e) => setField("id", e.target.value)}
            onBlur={() => onBlurField("id")}
            className={`${inputCls} mono`}
          />
          <FieldError msg={errors.id} />
        </div>

        <div>
          <label htmlFor="ts-issuer" className={labelCls}>Issuer</label>
          <input
            id="ts-issuer"
            type="text"
            value={termSheet.issuer}
            onChange={(e) => setField("issuer", e.target.value)}
            onBlur={() => onBlurField("issuer")}
            className={inputCls}
          />
          <FieldError msg={errors.issuer} />
        </div>

        <div>
          <label htmlFor="ts-ccy" className={labelCls}>Currency</label>
          <input
            id="ts-ccy"
            type="text"
            value={termSheet.currency}
            onChange={(e) => setField("currency", e.target.value.toUpperCase())}
            onBlur={() => onBlurField("currency")}
            className={`${inputCls} mono`}
          />
          <FieldError msg={errors.currency} />
        </div>

        <div>
          <label htmlFor="ts-face" className={labelCls}>Face Value</label>
          <input
            id="ts-face"
            type="number"
            step="any"
            value={termSheet.face_value}
            onChange={(e) => setField("face_value", Number(e.target.value))}
            onBlur={() => onBlurField("face_value")}
            className={`${inputCls} mono`}
          />
          <FieldError msg={errors.face_value} />
        </div>

        <div>
          <label htmlFor="ts-issue" className={labelCls}>Issue Date</label>
          <input
            id="ts-issue"
            type="date"
            value={termSheet.issue_date}
            onChange={(e) => setField("issue_date", e.target.value)}
            onBlur={() => onBlurField("issue_date")}
            className={`${inputCls} mono`}
          />
          <FieldError msg={errors.issue_date} />
        </div>

        <div>
          <label htmlFor="ts-mat" className={labelCls}>Maturity Date</label>
          <input
            id="ts-mat"
            type="date"
            value={termSheet.maturity_date}
            onChange={(e) => setField("maturity_date", e.target.value)}
            onBlur={() => onBlurField("maturity_date")}
            className={`${inputCls} mono`}
          />
          <FieldError msg={errors.maturity_date} />
        </div>
      </div>
    </div>
  );
}
