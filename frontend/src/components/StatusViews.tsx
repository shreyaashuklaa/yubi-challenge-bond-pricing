import React from "react";

export function InlineSpinner({ label = "Loading..." }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px]" style={{ color: "var(--muted)" }}>
      <span
        aria-hidden="true"
        className="inline-block h-3 w-3 rounded-full border-2 border-slate-300 border-t-[#1f5fbf] animate-spin"
      />
      <span>{label}</span>
    </span>
  );
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="rounded-[4px] px-3 py-2 text-[13px] flex flex-wrap items-center justify-between gap-2"
      style={{
        border: "1px solid var(--danger)",
        backgroundColor: "var(--panel)",
        color: "var(--danger)",
      }}
    >
      <span>{message}</span>
      {onRetry ? (
        <button type="button" onClick={onRetry} className="btn-secondary text-[12px]">
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <div className="panel p-4 text-[13px]" style={{ color: "var(--muted)" }}>
      {message}
    </div>
  );
}

export function SignedMono({
  text,
  negative = false,
}: {
  text: string;
  negative?: boolean;
}) {
  return (
    <span
      className="mono"
      style={{ color: negative ? "var(--danger)" : "inherit" }}
    >
      {text}
    </span>
  );
}

export const SectionBox: React.FC<{
  title: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, actions, children }) => (
  <section className="panel p-4">
    <div
      className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-3"
      style={{ borderBottom: "1px solid var(--border)" }}
    >
      <h2 className="text-[14px] font-semibold m-0">{title}</h2>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
    {children}
  </section>
);
