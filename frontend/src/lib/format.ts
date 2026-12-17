export function money(v: string | number | null | undefined, currency?: string | null): string {
  if (v === null || v === undefined || v === "") return "Unknown";
  const n = Number(v);
  if (!isFinite(n)) return String(v);
  const abs = Math.abs(n);
  const s = abs >= 1e9 ? `${(n / 1e9).toFixed(2)}B` : abs >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : abs >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : n.toFixed(0);
  return currency ? `${currency} ${s}` : s;
}

export function byCurrency(m: Record<string, string> | undefined | null): string {
  const e = Object.entries(m ?? {});
  return e.length ? e.map(([c, v]) => money(v, c)).join(" · ") : "—";
}

export const num = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "—" : v.toFixed(d));
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(0)}%`);
export const date = (v?: string | null) => (v ? new Date(v).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "—");
export const label = (s?: string | null) => (s ?? "").replace(/_/g, " ");
