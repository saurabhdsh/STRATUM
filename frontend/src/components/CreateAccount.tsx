import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useApp } from "./AppContext";
import { Button, ErrorView, Field, inputCls } from "./ui";

const SUGGESTIONS = [
  { name: "Humana", sub_industry: "payer", industry: "Life Sciences and Healthcare" },
  { name: "Pfizer", sub_industry: "pharma", industry: "Life Sciences and Healthcare" },
];

const EMPTY = {
  name: "",
  industry: "Life Sciences and Healthcare",
  sub_industry: "payer",
  reporting_currency: "USD",
  description: "",
  is_synthetic: false,
};

/** Create a customer account (Humana, Pfizer, …). Available to admins and account leaders. */
export function CreateAccountForm({ onCreated, compact }: { onCreated?: (id: string) => void; compact?: boolean }) {
  const qc = useQueryClient();
  const { setAccountId, can } = useApp();
  const [f, setF] = useState(EMPTY);
  const create = useMutation({
    mutationFn: () => api.post<any>("/api/v1/accounts", {}, {
      name: f.name.trim(),
      industry: f.industry || undefined,
      sub_industry: f.sub_industry || undefined,
      reporting_currency: f.reporting_currency || "USD",
      description: f.description,
      is_synthetic: f.is_synthetic,
    }),
    onSuccess: (acct) => {
      setF(EMPTY);
      qc.invalidateQueries({ queryKey: ["accounts"] });
      setAccountId(acct.id);
      onCreated?.(acct.id);
    },
  });

  if (!can("accounts:create")) return null;

  return (
    <form className={compact ? "space-y-2" : "grid grid-cols-2 gap-2"} onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
      {!compact && (
        <div className="col-span-2 flex flex-wrap gap-1.5 text-[11px]">
          <span className="text-muted">Quick start:</span>
          {SUGGESTIONS.map((s) => (
            <button key={s.name} type="button" className="rounded border border-line px-2 py-0.5 hover:bg-canvas"
              onClick={() => setF({ ...f, ...s, is_synthetic: false })}>{s.name}</button>
          ))}
        </div>
      )}
      <Field label="Account name">
        <input className={inputCls} required value={f.name} placeholder="e.g. Humana" maxLength={200}
          onChange={(e) => setF({ ...f, name: e.target.value })} />
      </Field>
      <Field label="Industry">
        <input className={inputCls} value={f.industry} placeholder="Life Sciences and Healthcare"
          onChange={(e) => setF({ ...f, industry: e.target.value })} />
      </Field>
      <Field label="Sub-industry">
        <select className={inputCls} value={f.sub_industry} onChange={(e) => setF({ ...f, sub_industry: e.target.value })}>
          {["payer", "provider", "pharma", "biotech", "medtech", "other"].map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      </Field>
      <Field label="Reporting currency">
        <input className={inputCls} maxLength={3} value={f.reporting_currency}
          onChange={(e) => setF({ ...f, reporting_currency: e.target.value.toUpperCase() })} />
      </Field>
      {!compact && (
        <Field label="Description">
          <input className={inputCls} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        </Field>
      )}
      <label className="flex items-center gap-2 text-xs">
        <input type="checkbox" checked={f.is_synthetic} onChange={(e) => setF({ ...f, is_synthetic: e.target.checked })} />
        Synthetic / demo account
      </label>
      <div className={compact ? "" : "col-span-2 flex items-center gap-2"}>
        <Button type="submit" variant="primary" disabled={create.isPending || !f.name.trim()}>
          {create.isPending ? "Creating…" : "Create account"}
        </Button>
        {create.error ? <ErrorView error={create.error} /> : null}
        {create.isSuccess && <span className="text-xs text-verified">Created — switched to this account.</span>}
      </div>
    </form>
  );
}

export function CreateAccountDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" role="dialog" aria-modal="true" aria-label="Create account">
      <div className="w-full max-w-lg rounded-lg border border-line bg-panel p-4 shadow-lg">
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-[15px] font-semibold">Create customer account</h2>
            <p className="text-xs text-muted">Add Humana, Pfizer or any other customer. You get lead access automatically.</p>
          </div>
          <button type="button" className="text-xs text-muted underline" onClick={onClose}>Close</button>
        </div>
        <CreateAccountForm onCreated={() => onClose()} />
      </div>
    </div>
  );
}
