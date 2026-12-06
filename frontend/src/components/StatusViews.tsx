import React from "react";

export function InlineSpinner({ label = "Loading..." }: { label?: string }) {
  return (
    <span className="text-[12px] mono" style={{ color: "var(--muted)" }}>
      {label}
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
      className="text-[13px] flex flex-wrap items-center gap-2 py-1"
      style={{ color: "var(--negative)" }}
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
    <div className="py-2 text-[13px]" style={{ color: "var(--muted)" }}>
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
  const isNa = text === "n/a";
  return (
    <span
      className="mono"
      style={{ color: isNa ? "var(--muted)" : negative ? "var(--negative)" : "inherit" }}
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
  <section className="mt-5 first:mt-0">
    <div
      className="flex flex-wrap items-center justify-between gap-2 pb-1.5 mb-3"
      style={{ borderBottom: "1px solid var(--rule)" }}
    >
      <h2 className="text-[13px] font-semibold m-0">{title}</h2>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
    {children}
  </section>
);
