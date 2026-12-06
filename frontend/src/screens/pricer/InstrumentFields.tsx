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
    <div className="text-[11px] mt-0.5" style={{ color: "var(--negative)" }}>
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

  const labelCls = "block text-[12px] font-normal mb-[3px]";

  return (
    <div>
      <h2 className="text-[13px] font-semibold m-0 pb-1 mb-3" style={{ borderBottom: "1px solid var(--rule)" }}>
        Instrument
      </h2>
      <div className="grid grid-cols-12 gap-x-3 gap-y-3 items-start">
        <div className="col-span-4">
          <label htmlFor="ts-id" className={labelCls} style={{ color: "var(--muted)" }}>Bond ID</label>
          <input
            id="ts-id"
            type="text"
            value={termSheet.id}
            onChange={(e) => setField("id", e.target.value)}
            onBlur={() => onBlurField("id")}
            className="w-full mono"
          />
          <FieldError msg={errors.id} />
        </div>

        <div className="col-span-5">
          <label htmlFor="ts-issuer" className={labelCls} style={{ color: "var(--muted)" }}>Issuer</label>
          <input
            id="ts-issuer"
            type="text"
            value={termSheet.issuer}
            onChange={(e) => setField("issuer", e.target.value)}
            onBlur={() => onBlurField("issuer")}
            className="w-full"
          />
          <FieldError msg={errors.issuer} />
        </div>

        <div className="col-span-3">
          <label htmlFor="ts-ccy" className={labelCls} style={{ color: "var(--muted)" }}>Currency</label>
          <input
            id="ts-ccy"
            type="text"
            value={termSheet.currency}
            onChange={(e) => setField("currency", e.target.value.toUpperCase())}
            onBlur={() => onBlurField("currency")}
            className="w-full mono"
          />
          <FieldError msg={errors.currency} />
        </div>

        <div className="col-span-4">
          <label htmlFor="ts-issue" className={labelCls} style={{ color: "var(--muted)" }}>Issue date</label>
          <input
            id="ts-issue"
            type="text"
            placeholder="YYYY-MM-DD"
            value={termSheet.issue_date}
            onChange={(e) => setField("issue_date", e.target.value)}
            onBlur={() => onBlurField("issue_date")}
            className="w-full mono"
          />
          <FieldError msg={errors.issue_date} />
        </div>

        <div className="col-span-4">
          <label htmlFor="ts-mat" className={labelCls} style={{ color: "var(--muted)" }}>Maturity date</label>
          <input
            id="ts-mat"
            type="text"
            placeholder="YYYY-MM-DD"
            value={termSheet.maturity_date}
            onChange={(e) => setField("maturity_date", e.target.value)}
            onBlur={() => onBlurField("maturity_date")}
            className="w-full mono"
          />
          <FieldError msg={errors.maturity_date} />
        </div>

        <div className="col-span-4">
          <label htmlFor="ts-face" className={labelCls} style={{ color: "var(--muted)" }}>Face value</label>
          <input
            id="ts-face"
            type="number"
            step="any"
            value={termSheet.face_value}
            onChange={(e) => setField("face_value", Number(e.target.value))}
            onBlur={() => onBlurField("face_value")}
            className="w-full mono"
          />
          <FieldError msg={errors.face_value} />
        </div>
      </div>
    </div>
  );
}
