import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auth } from "../api/client";
import { date } from "../lib/format";
import { useApp, useAcct } from "./AppContext";
import { AskPanel } from "./AskPanel";
import { CreateAccountDialog, CreateAccountForm } from "./CreateAccount";
import { EvidenceInspector } from "./EvidenceInspector";
import { Button, cx, inputCls } from "./ui";

const NAV = [
  { to: "/", label: "Executive Dashboard", end: true },
  { to: "/whitespace-pipeline", label: "Whitespace → Pipeline" },
  { to: "/business-map", label: "Customer Business Map" },
  { to: "/presence", label: "Presence & Spend" },
  { to: "/heatmap", label: "BU × Practice Heatmap" },
  { to: "/whitespace", label: "Whitespace Discovery" },
  { to: "/tracker", label: "30-45-60 Tracker" },
  { to: "/knowledge", label: "Knowledge Explorer" },
  { to: "/data-studio", label: "Data Studio" },
  { to: "/agents", label: "Agent Command Center" },
  { to: "/admin", label: "Administration", perm: "admin" },
];

export function Layout() {
  const { me, accounts, accountId, setAccountId, account, asOf, setAsOf, can, askOpen, setAskOpen } = useApp();
  const { p, ready } = useAcct();
  const [createOpen, setCreateOpen] = useState(false);
  const qc = useQueryClient();
  const seedHumana = useMutation({
    mutationFn: () => api.post<any>("/api/v1/pilot/humana", {}, {}),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["accounts"] }); localStorage.setItem("stratum.account", r.account_id); location.assign("/whitespace-pipeline"); },
  });
  const snaps = useQuery({ queryKey: ["snapshots", accountId], enabled: ready, queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/pipeline/snapshots", p) });
  const dates = Array.from(new Set((snaps.data ?? []).map((s) => s.snapshot_date))).sort().reverse();
  return (
    <div className="flex h-full">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-panel focus:p-2">Skip to content</a>
      <nav aria-label="Primary" className="flex w-60 shrink-0 flex-col border-r border-line bg-panel">
        <div className="border-b border-line px-4 py-3">
          <div className="text-[15px] font-semibold tracking-tight">STRATUM <span className="text-accent">AI</span></div>
          <div className="text-[11px] text-muted">From Customer Intelligence to Revenue Acceleration</div>
        </div>
        <ul className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {NAV.filter((n) => !n.perm || can(n.perm)).map((n) => (
            <li key={n.to}>
              <NavLink to={n.to} end={n.end} className={({ isActive }) => cx("block rounded-md px-3 py-1.5 text-[13px]",
                isActive ? "bg-accent-soft font-medium text-accent" : "text-ink/80 hover:bg-canvas")}>{n.label}</NavLink>
            </li>
          ))}
        </ul>
        <div className="border-t border-line p-3 text-xs text-muted">
          <div className="truncate font-medium text-ink">{me?.user.full_name}</div>
          <div className="truncate">{me?.user.email} · {me?.user.role}</div>
          <button className="mt-1 underline" onClick={() => { auth.clear(); location.assign("/login"); }}>Sign out</button>
        </div>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line bg-panel px-5 py-2">
          <label className="flex items-center gap-2 text-xs text-muted">Account
            <select aria-label="Account" className={cx(inputCls, "w-56")} value={accountId ?? ""} onChange={(e) => setAccountId(e.target.value)}>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}{a.is_synthetic ? " (synthetic)" : ""}</option>)}
            </select>
          </label>
          {can("accounts:create") && (
            <Button size="sm" onClick={() => setCreateOpen(true)} title="Create Humana, Pfizer or another customer account">New account</Button>
          )}
          <label className="flex items-center gap-2 text-xs text-muted">CRM as of
            <select aria-label="Snapshot as-of date" className={cx(inputCls, "w-40")} value={asOf ?? ""} onChange={(e) => setAsOf(e.target.value || undefined)}>
              <option value="">Latest</option>
              {dates.map((d) => <option key={d} value={d}>{date(d)}</option>)}
            </select>
          </label>
          <span className="text-xs text-muted" aria-live="polite">
            {dates.length ? `Latest CRM snapshot ${date(dates[0])}` : ready ? "No CRM snapshot loaded" : ""}
          </span>
          {account?.is_synthetic && <span className="rounded bg-whitespace-soft px-2 py-0.5 text-[11px] font-medium text-whitespace">SYNTHETIC DATA</span>}
          <div className="flex-1" />
          <button onClick={() => setAskOpen(!askOpen)} aria-expanded={askOpen}
            className="rounded-md border border-accent bg-accent px-3 py-1.5 text-[13px] font-medium text-white hover:bg-accent/90">Ask STRATUM</button>
        </header>
        <div className="flex min-h-0 flex-1">
          <main id="main" className="min-w-0 flex-1 overflow-y-auto p-5">
            {accounts.length === 0 && me ? (
              <div className="mx-auto max-w-lg space-y-4 rounded-lg border border-dashed border-line p-8">
                <div className="text-center text-sm text-muted">
                  {can("accounts:create")
                    ? "No customer accounts yet. Create Humana, Pfizer or another account to begin."
                    : "No accounts are available to you. Ask an administrator to grant access."}
                </div>
                {can("accounts:create") && (
                  <>
                    <Button variant="primary" disabled={seedHumana.isPending} onClick={() => seedHumana.mutate()}>Create Humana platform</Button>
                    {seedHumana.error ? <div className="text-xs text-absent">{(seedHumana.error as Error).message}</div> : null}
                    <CreateAccountForm />
                  </>
                )}
              </div>
            ) : ready ? <Outlet /> : null}
          </main>
          {askOpen && <AskPanel onClose={() => setAskOpen(false)} />}
        </div>
      </div>
      <EvidenceInspector />
      <CreateAccountDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
