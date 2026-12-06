interface JsonTermSheetEditorProps {
  value: string;
  error: string | null;
  onChange: (next: string) => void;
}

export function JsonTermSheetEditor({
  value,
  error,
  onChange,
}: JsonTermSheetEditorProps) {
  return (
    <div>
      <label htmlFor="ts-json-area" className="block text-[12px] font-medium mb-1">
        Term Sheet JSON
      </label>
      <textarea
        id="ts-json-area"
        rows={16}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full p-2.5 mono text-[12px]"
      />
      {error ? (
        <div className="text-[11.5px] mt-1" style={{ color: "var(--danger)" }}>
          {error}
        </div>
      ) : null}
    </div>
  );
}
