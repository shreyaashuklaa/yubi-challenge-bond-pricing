import type { BondTermSheet } from "../../types/api";
import { ConventionFields } from "./ConventionFields";
import { InstrumentFields } from "./InstrumentFields";

interface TermSheetFormProps {
  termSheet: BondTermSheet;
  errors: Record<string, string>;
  onChange: (sheet: BondTermSheet) => void;
  onBlurField: (field: string) => void;
}

export function TermSheetForm(props: TermSheetFormProps) {
  return (
    <div className="space-y-4">
      <InstrumentFields {...props} />
      <ConventionFields {...props} />
    </div>
  );
}
