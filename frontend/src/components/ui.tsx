import { type ReactNode, useEffect, useRef } from "react";
import { ApiError } from "../api/client";
import { label } from "../lib/format";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

/** Data classification badge. Colour is always paired with explicit text. */
const CLS: Record<string, string> = {
  actual: "bg-verified-soft text-verified", verified: "bg-verified-soft text-verified", confirmed_presence: "bg-verified-soft text-verified",
  source_backed: "bg-verified-soft text-verified", human_validated: "bg-verified-soft text-verified", qualified: "bg-verified-soft text-verified",
  passed: "bg-verified-soft text-verified", succeeded: "bg-verified-soft text-verified", complete: "bg-verified-soft text-verified",
  committed: "bg-verified-soft text-verified", approved: "bg-verified-soft text-verified", done: "bg-verified-soft text-verified",
  ai_inferred: "bg-hypothesis-soft text-hypothesis", hypothesis: "bg-hypothesis-soft text-hypothesis", hypothesis_generated: "bg-hypothesis-soft text-hypothesis",
  estimated: "bg-whitespace-soft text-whitespace", illustrative: "bg-whitespace-soft text-whitespace", provisional: "bg-whitespace-soft text-whitespace",
  warnings: "bg-whitespace-soft text-whitespace", limited_presence: "bg-whitespace-soft text-whitespace", unqualified: "bg-whitespace-soft text-whitespace",
  whitespace: "bg-whitespace-soft text-whitespace", partial: "bg-whitespace-soft text-whitespace", skipped: "bg-whitespace-soft text-whitespace",
  conflicting: "bg-absent-soft text-absent", blocked: "bg-absent-soft text-absent", failed: "bg-absent-soft text-absent",
  verified_absent: "bg-absent-soft text-absent", rejected: "bg-absent-soft text-absent", critical: "bg-absent-soft text-absent", incomplete: "bg-absent-soft text-absent",
  awaiting_review: "bg-accent-soft text-accent", running: "bg-accent-soft text-accent", pending: "bg-unknown-soft text-unknown",
};

export function Badge({ value, title }: { value?: string | null; title?: string }) {
  const v = value ?? "unknown";
  return (
    <span title={title} className={cx("inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap", CLS[v] ?? "bg-unknown-soft text-unknown")}>
      {label(v)}
    </span>
  );
}

export function Card({ title, actions, children, className, subtitle }: { title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-lg border border-line bg-panel", className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-2.5">
          <div>
            {title && <h2 className="text-[13px] font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Kpi({ label: l, value, note, tone, onClick }: { label: string; value: ReactNode; note?: ReactNode; tone?: "verified" | "hypothesis" | "unknown"; onClick?: () => void }) {
  const toneCls = tone === "verified" ? "border-l-verified" : tone === "hypothesis" ? "border-l-hypothesis" : tone === "unknown" ? "border-l-unknown" : "border-l-line";
  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} className={cx("rounded-lg border border-line border-l-4 bg-panel px-4 py-3 text-left", toneCls, onClick && "hover:bg-canvas cursor-pointer")}>
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted">{l}</div>
      <div className="num mt-1 text-xl font-semibold text-ink">{value}</div>
      {note && <div className="mt-1 text-xs text-muted">{note}</div>}
    </Tag>
  );
}

export function Button({ children, onClick, variant = "secondary", disabled, type = "button", title, size = "md" }: {
  children: ReactNode; onClick?: () => void; variant?: "primary" | "secondary" | "danger" | "ghost"; disabled?: boolean; type?: "button" | "submit"; title?: string; size?: "sm" | "md";
}) {
  const v = { primary: "bg-accent text-white hover:bg-accent/90 border-accent", secondary: "bg-panel text-ink hover:bg-canvas border-line",
    danger: "bg-panel text-absent hover:bg-absent-soft border-absent/40", ghost: "border-transparent text-muted hover:text-ink hover:bg-canvas" }[variant];
  return (
    <button type={type} title={title} disabled={disabled} onClick={onClick}
      className={cx("inline-flex items-center gap-1.5 rounded-md border font-medium disabled:cursor-not-allowed disabled:opacity-50", v,
        size === "sm" ? "px-2 py-1 text-xs" : "px-3 py-1.5 text-[13px]")}>
      {children}
    </button>
  );
}

export function Field({ label: l, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-xs">
      <span className="mb-1 block font-medium text-muted">{l}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-muted">{hint}</span>}
    </label>
  );
}

export const inputCls = "w-full rounded-md border border-line bg-panel px-2.5 py-1.5 text-[13px] text-ink placeholder:text-muted/70 focus:border-accent";

export function Loading({ what = "Loading" }: { what?: string }) {
  return <div role="status" aria-live="polite" className="py-8 text-center text-sm text-muted">{what}…</div>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-line px-4 py-8 text-center">
      <div className="text-sm font-medium text-ink">{title}</div>
      {children && <div className="mx-auto mt-1 max-w-lg text-xs text-muted">{children}</div>}
    </div>
  );
}

export function ErrorView({ error, retry }: { error: unknown; retry?: () => void }) {
  const e = error as ApiError;
  return (
    <div role="alert" className="rounded-md border border-absent/30 bg-absent-soft px-4 py-3 text-sm text-absent">
      <div className="font-medium">{e?.message ?? "Something went wrong"}</div>
      {e?.code && <div className="mt-0.5 text-xs opacity-80">code: {e.code}{e.correlationId ? ` · ref ${e.correlationId}` : ""}</div>}
      {retry && <button className="mt-2 text-xs underline" onClick={retry}>Retry</button>}
    </div>
  );
}

/** Renders loading / error / empty consistently for a react-query result. */
export function Async<T>({ q, empty, children }: { q: { isLoading: boolean; error: unknown; data: T | undefined; refetch: () => void }; empty?: (d: T) => ReactNode | false; children: (d: T) => ReactNode }) {
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorView error={q.error} retry={q.refetch} />;
  if (q.data === undefined) return <Loading />;
  const e = empty?.(q.data);
  if (e) return <>{e}</>;
  return <>{children(q.data)}</>;
}

export function Table({ columns, rows, onRow, dense, caption, rowKey }: {
  columns: { key: string; label: ReactNode; align?: "right"; render?: (r: any) => ReactNode; width?: string }[];
  rows: any[]; onRow?: (r: any) => void; dense?: boolean; caption?: string; rowKey?: (r: any, i: number) => string;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[13px]">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
            {columns.map((c) => <th key={c.key} scope="col" style={{ width: c.width }} className={cx("px-2 py-2 font-medium", c.align === "right" && "text-right")}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r, i) : r.id ?? i} onClick={onRow ? () => onRow(r) : undefined}
              onKeyDown={onRow ? (e) => { if (e.key === "Enter") onRow(r); } : undefined} tabIndex={onRow ? 0 : undefined}
              className={cx("border-b border-line/70 last:border-0", onRow && "cursor-pointer hover:bg-canvas")}>
              {columns.map((c) => (
                <td key={c.key} className={cx("px-2 align-top", dense ? "py-1" : "py-2", c.align === "right" && "num text-right")}>
                  {c.render ? c.render(r) : r[c.key] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Drawer({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => { window.removeEventListener("keydown", k); prev?.focus(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : "Details"}>
      <div className="absolute inset-0 bg-ink/20" onClick={onClose} />
      <div ref={ref} tabIndex={-1} className={cx("relative h-full overflow-y-auto border-l border-line bg-panel shadow-xl outline-none", wide ? "w-[min(920px,95vw)]" : "w-[min(560px,95vw)]")}>
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-panel px-5 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="rounded px-2 text-lg text-muted hover:bg-canvas">×</button>
        </div>
        <div className="space-y-4 p-5">{children}</div>
      </div>
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  return <div className={cx("rounded-md px-3 py-2 text-xs", tone === "warn" ? "bg-whitespace-soft text-whitespace" : "bg-accent-soft text-accent")}>{children}</div>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex items-end justify-between gap-4">
      <div>
        <h1 className="text-lg font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-0.5 text-[13px] text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div role="tablist" className="mb-3 flex flex-wrap gap-1 border-b border-line">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("-mb-px border-b-2 px-3 py-1.5 text-[13px]", value === t.id ? "border-accent font-medium text-ink" : "border-transparent text-muted hover:text-ink")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}
