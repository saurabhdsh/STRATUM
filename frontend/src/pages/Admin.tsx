import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useApp } from "../components/AppContext";
import { Async, Badge, Button, Card, ErrorView, Field, Notice, PageHeader, Table, Tabs, inputCls } from "../components/ui";
import { date, label } from "../lib/format";

const STAGES = ["prospect", "qualifying", "qualified", "proposal", "negotiation", "won", "lost", "deferred", "unknown"];

export function Admin() {
  const { can, accounts } = useApp();
  const [tab, setTab] = useState("accounts");
  if (!can("admin")) return <Notice tone="warn">Administration requires the admin role.</Notice>;
  return (
    <div className="space-y-4">
      <PageHeader title="Administration & Governance" subtitle="Credentials are always masked. Integration states are reported as tested, not assumed." />
      <Tabs value={tab} onChange={setTab} tabs={["accounts", "users", "integrations", "taxonomy", "scoring", "stages", "validation", "schedules", "learning", "audit"].map((id) => ({ id, label: label(id) }))} />
      {tab === "accounts" && <AccountsAdmin />}
      {tab === "users" && <UsersAdmin />}
      {tab === "integrations" && <Integrations />}
      {tab === "taxonomy" && <Taxonomy />}
      {tab === "scoring" && <Scoring />}
      {tab === "stages" && <Stages accounts={accounts} />}
      {tab === "validation" && <ValidationTemplates />}
      {tab === "schedules" && <Schedules accounts={accounts} />}
      {tab === "learning" && <Learning />}
      {tab === "audit" && <Audit />}
    </div>
  );
}

function AccountsAdmin() {
  const qc = useQueryClient();
  const { accounts } = useApp();
  const [f, setF] = useState({ name: "", sub_industry: "", reporting_currency: "USD", is_synthetic: false });
  const [sel, setSel] = useState<string>();
  const create = useMutation({ mutationFn: () => api.post("/api/v1/accounts", {}, f), onSuccess: () => { setF({ name: "", sub_industry: "", reporting_currency: "USD", is_synthetic: false }); qc.invalidateQueries({ queryKey: ["accounts"] }); } });
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<any[]>("/api/v1/users") });
  const perms = useQuery({ queryKey: ["perms", sel], enabled: !!sel, queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/permissions", { account_id: sel! }) });
  const [g, setG] = useState({ user_id: "", access_level: "read", financial_access: false, restricted_document_access: false });
  const grant = useMutation({ mutationFn: () => api.put("/api/v1/accounts/{account_id}/permissions", { account_id: sel! }, g), onSuccess: () => qc.invalidateQueries({ queryKey: ["perms", sel] }) });
  const revoke = useMutation({ mutationFn: (uid: string) => api.del("/api/v1/accounts/{account_id}/permissions/{user_id}", { account_id: sel!, user_id: uid }), onSuccess: () => qc.invalidateQueries({ queryKey: ["perms", sel] }) });
  const email = (id: string) => users.data?.find((u) => u.id === id)?.email ?? id;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Accounts">
        <Table rows={accounts} onRow={(r) => setSel(r.id)} columns={[{ key: "name", label: "Account" }, { key: "s", label: "", render: (r) => (r.is_synthetic ? <Badge value="synthetic" /> : null) }, { key: "reporting_currency", label: "Currency" }]} />
        <form className="mt-3 grid grid-cols-2 gap-2 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <Field label="Name"><input className={inputCls} required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Sub-industry"><input className={inputCls} value={f.sub_industry} onChange={(e) => setF({ ...f, sub_industry: e.target.value })} placeholder="e.g. payer" /></Field>
          <Field label="Reporting currency"><input className={inputCls} maxLength={3} value={f.reporting_currency} onChange={(e) => setF({ ...f, reporting_currency: e.target.value.toUpperCase() })} /></Field>
          <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={f.is_synthetic} onChange={(e) => setF({ ...f, is_synthetic: e.target.checked })} />Synthetic / demo account</label>
          <Button type="submit" variant="primary" disabled={create.isPending}>Create account</Button>
          {create.error ? <ErrorView error={create.error} /> : null}
        </form>
      </Card>
      <Card title={sel ? `Permissions: ${accounts.find((a) => a.id === sel)?.name}` : "Permissions"} subtitle="Select an account. Missing grants mean no access (returns 404).">
        {!sel ? <div className="text-xs text-muted">Select an account on the left.</div> : <>
          <Async q={perms}>{(d) => <Table dense rows={d} columns={[{ key: "u", label: "User", render: (r) => email(r.user_id) }, { key: "access_level", label: "Level" },
            { key: "f", label: "Financial", render: (r) => (r.financial_access ? "yes" : "no") }, { key: "r", label: "Restricted docs", render: (r) => (r.restricted_document_access ? "yes" : "no") },
            { key: "x", label: "", render: (r) => <Button size="sm" variant="danger" onClick={() => revoke.mutate(r.user_id)}>Revoke</Button> }]} />}</Async>
          <form className="mt-3 flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); grant.mutate(); }}>
            <Field label="User"><select className={inputCls} required value={g.user_id} onChange={(e) => setG({ ...g, user_id: e.target.value })}><option value="">—</option>{(users.data ?? []).map((u) => <option key={u.id} value={u.id}>{u.email}</option>)}</select></Field>
            <Field label="Level"><select className={inputCls} value={g.access_level} onChange={(e) => setG({ ...g, access_level: e.target.value })}>{["read", "write", "lead"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={g.financial_access} onChange={(e) => setG({ ...g, financial_access: e.target.checked })} />Financial</label>
            <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={g.restricted_document_access} onChange={(e) => setG({ ...g, restricted_document_access: e.target.checked })} />Restricted docs</label>
            <Button type="submit">Grant</Button>
          </form>
          {[grant.error, revoke.error].filter(Boolean).map((e, i) => <ErrorView key={i} error={e} />)}
        </>}
      </Card>
    </div>
  );
}

function UsersAdmin() {
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api.get<any[]>("/api/v1/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<any[]>("/api/v1/users/roles") });
  const [f, setF] = useState({ email: "", full_name: "", role: "account_member", password: "" });
  const create = useMutation({ mutationFn: () => api.post("/api/v1/users", {}, f), onSuccess: () => { setF({ ...f, email: "", full_name: "", password: "" }); qc.invalidateQueries({ queryKey: ["users"] }); } });
  const upd = useMutation({ mutationFn: ({ id, body }: { id: string; body: any }) => api.patch("/api/v1/users/{user_id}", { user_id: id }, body), onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }) });
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
      <Card title="Users"><Async q={users}>{(d) => <Table rows={d} columns={[{ key: "email", label: "Email" }, { key: "full_name", label: "Name" },
        { key: "role", label: "Role", render: (r) => <select aria-label={`Role for ${r.email}`} className="rounded border border-line px-1 text-[12px]" value={r.role} onChange={(e) => upd.mutate({ id: r.id, body: { role: e.target.value } })}>
          {(roles.data ?? []).map((x) => <option key={x.name}>{x.name}</option>)}</select> },
        { key: "a", label: "Active", render: (r) => <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: r.id, body: { is_active: !r.is_active } })}>{r.is_active ? "Deactivate" : "Activate"}</Button> }]} />}</Async>
        {upd.error ? <ErrorView error={upd.error} /> : null}</Card>
      <Card title="Create user">
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <Field label="Email"><input type="email" required className={inputCls} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Full name"><input className={inputCls} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
          <Field label="Role"><select className={inputCls} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{(roles.data ?? []).map((x) => <option key={x.name}>{x.name}</option>)}</select></Field>
          <Field label="Initial password" hint="At least 10 characters"><input type="password" required minLength={10} autoComplete="new-password" className={inputCls} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          <Button type="submit" variant="primary" disabled={create.isPending}>Create</Button>
          {create.error ? <ErrorView error={create.error} /> : null}
        </form>
        <details className="mt-3 text-xs"><summary className="cursor-pointer text-muted">Role permissions</summary>
          <ul className="mt-1 space-y-1">{(roles.data ?? []).map((r) => <li key={r.name}><span className="font-medium">{r.name}</span>: <span className="text-muted">{r.permissions.join(", ")}</span></li>)}</ul></details>
      </Card>
    </div>
  );
}

function Integrations() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["integrations"], queryFn: () => api.get("/api/v1/admin/integrations") });
  const test = useMutation({ mutationFn: (name: string) => api.post("/api/v1/admin/integrations/{name}/test", { name }, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["integrations"] }) });
  return (
    <Async q={q}>{(d: any) => (<div className="space-y-4">
      <Card title="LLM gateway policy">
        <dl className="grid grid-cols-2 gap-2 text-[13px] lg:grid-cols-5">{Object.entries(d.llm).map(([k, v]: any) => <div key={k}><dt className="text-[11px] text-muted">{label(k)}</dt><dd>{v === null ? "not set" : String(v)}</dd></div>)}
          <div><dt className="text-[11px] text-muted">embedding provider</dt><dd>{d.embedding_provider}</dd></div></dl>
        <p className="mt-2 text-[11px] text-muted">Provider credentials come from environment variables (see .env.example) and are never stored in the database or shown unmasked.</p>
      </Card>
      <Card title="Integrations"><Table rows={d.integrations} rowKey={(r) => r.name} columns={[
        { key: "name", label: "Integration" }, { key: "kind", label: "Kind" }, { key: "state", label: "State", render: (r) => <Badge value={r.state} /> },
        { key: "creds", label: "Credentials (masked)", render: (r) => <span className="font-mono text-[10px]">{Object.entries(r.credentials ?? {}).map(([k, v]) => `${k}=${v ?? "unset"}`).join(" ") || "—"}</span> },
        { key: "t", label: "Last test", render: (r) => <span className="text-xs"><Badge value={r.last_test_status} /> {r.last_test_message ?? ""}</span> },
        { key: "note", label: "", render: (r) => <span className="text-[11px] text-muted">{r.note}</span> },
        { key: "a", label: "", render: (r) => <Button size="sm" onClick={() => test.mutate(r.name)} disabled={test.isPending}>Test</Button> }]} />
        {test.data && <div className="mt-2 text-xs">Test {test.data.name}: <Badge value={test.data.status} /> {test.data.message}</div>}
        {test.error ? <ErrorView error={test.error} /> : null}
      </Card></div>)}</Async>
  );
}

function Taxonomy() {
  const qc = useQueryClient();
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => api.get<any[]>("/api/v1/catalog/practices") });
  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api.get<any[]>("/api/v1/catalog/capabilities") });
  const [json, setJson] = useState("");
  const imp = useMutation({ mutationFn: () => api.post("/api/v1/catalog/import", {}, JSON.parse(json)), onSuccess: () => { qc.invalidateQueries({ queryKey: ["practices"] }); qc.invalidateQueries({ queryKey: ["capabilities"] }); } });
  return (
    <div className="space-y-4">
      <Notice tone="warn">The seeded practice and capability catalog is ILLUSTRATIVE. It is not the official TCS taxonomy. Import an approved catalog to replace it.</Notice>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Service practices"><Async q={practices}>{(d) => <Table dense rows={d} columns={[{ key: "name", label: "Practice" }, { key: "category", label: "Category" }, { key: "taxonomy_version", label: "Version" }, { key: "a", label: "", render: (r) => <Badge value={r.approved ? "approved" : "pending"} /> }]} />}</Async></Card>
        <Card title="Capabilities"><Async q={caps}>{(d) => <Table dense rows={d} columns={[{ key: "name", label: "Capability" }, { key: "practice", label: "Practice" }, { key: "c", label: "Class", render: (r) => <Badge value={r.classification} /> }, { key: "a", label: "", render: (r) => <Badge value={r.approved ? "approved" : "pending"} /> }]} />}</Async></Card>
      </div>
      <Card title="Import approved catalog (JSON)" subtitle='{"version": "...", "practices": [{"name": ..., "capabilities": [...]}], "replace_illustrative": true}'>
        <textarea aria-label="Catalog JSON" className={`${inputCls} font-mono`} rows={6} value={json} onChange={(e) => setJson(e.target.value)} />
        <div className="mt-2 flex items-center gap-2"><Button onClick={() => { try { JSON.parse(json); imp.mutate(); } catch { alert("Invalid JSON"); } }} disabled={!json || imp.isPending}>Import</Button>
          {imp.data && <span className="text-xs text-verified">Imported: {JSON.stringify(imp.data)}</span>}</div>
        {imp.error ? <ErrorView error={imp.error} /> : null}
      </Card>
    </div>
  );
}

export function Scoring() {
  const qc = useQueryClient();
  const { can, me } = useApp();
  const q = useQuery({ queryKey: ["policies"], queryFn: () => api.get<any[]>("/api/v1/scoring/policies") });
  const [weights, setWeights] = useState<Record<string, number>>();
  const active = q.data?.find((x) => x.is_active) ?? q.data?.[q.data.length - 1];
  const w = weights ?? active?.weights ?? {};
  const canPropose = can("policy:propose") || me?.user.role === "admin";
  const propose = useMutation({ mutationFn: () => api.post("/api/v1/scoring/policies", {}, { weights: w, notes: "Proposed in STRATUM UI" }), onSuccess: () => { setWeights(undefined); qc.invalidateQueries({ queryKey: ["policies"] }); } });
  const approve = useMutation({ mutationFn: (id: string) => api.post("/api/v1/scoring/policies/{pid}/approve", { pid: id }, {}), onSuccess: () => { qc.invalidateQueries({ queryKey: ["policies"] }); qc.invalidateQueries({ queryKey: ["hyps"] }); } });
  const total = Object.values(w).reduce((a: number, b: any) => a + Number(b), 0);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Scoring policies" subtitle="Versioned. A draft takes effect only after an authorized approval; scores then recompute reproducibly.">
        <Async q={q}>{(d) => <Table dense rows={d} columns={[{ key: "version", label: "Version" }, { key: "status", label: "Status", render: (r) => <span className="flex gap-1"><Badge value={r.status} />{r.is_active && <Badge value="active" />}</span> },
          { key: "w", label: "Weights", render: (r) => <span className="text-[11px]">{Object.entries(r.weights).map(([k, v]) => `${label(k)} ${v}`).join(" · ")}</span> },
          { key: "a", label: "", render: (r) => (r.status === "draft" && can("policy:approve") ? <Button size="sm" onClick={() => approve.mutate(r.id)}>Approve</Button> : r.status === "draft" ? <span className="text-[11px] text-muted">awaiting approval</span> : null) }]} />}</Async>
        {approve.error ? <ErrorView error={approve.error} /> : null}
      </Card>
      {canPropose ? <Card title="Propose new weights" subtitle="Weights must cover the same factors, be non-negative and sum to exactly 100.">
        <div className="space-y-2">{Object.entries(w).map(([k, v]: any) => (
          <label key={k} className="grid grid-cols-[1fr_80px] items-center gap-2 text-[13px]">{label(k)}<input type="number" step="1" min="0" aria-label={`Weight ${label(k)}`} className={inputCls} value={v} onChange={(e) => setWeights({ ...w, [k]: Number(e.target.value) })} /></label>))}</div>
        <div className={`mt-2 text-xs ${total === 100 ? "text-muted" : "text-absent"}`}>Total {total} / 100</div>
        <Button variant="primary" onClick={() => propose.mutate()} disabled={!weights || total !== 100 || propose.isPending}>Propose policy</Button>
        {propose.error ? <ErrorView error={propose.error} /> : propose.isSuccess ? <div className="mt-1 text-xs text-verified">Draft created; an approver must activate it.</div> : null}
      </Card> : <Notice>Proposing weights requires the policy:propose permission (account leaders).</Notice>}
    </div>
  );
}

function Stages({ accounts }: { accounts: any[] }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["stage-mappings"], queryFn: () => api.get<any[]>("/api/v1/admin/stage-mappings") });
  const [f, setF] = useState({ raw_stage: "", normalized_stage: "qualifying", qualification_state: "unqualified", account_id: "", source_system: "crm" });
  const m = useMutation({ mutationFn: () => api.post("/api/v1/admin/stage-mappings", {}, { ...f, account_id: f.account_id || undefined }), onSuccess: () => qc.invalidateQueries({ queryKey: ["stage-mappings"] }) });
  return (
    <Card title="CRM stage mapping" subtitle="Maps raw CRM stages to normalized stages and qualification state. Imports keep the original stage value.">
      <Async q={q}>{(d) => <Table dense rows={d} columns={[{ key: "raw_stage", label: "Raw stage" }, { key: "normalized_stage", label: "Normalized" }, { key: "qualification_state", label: "Qualification", render: (r) => <Badge value={r.qualification_state} /> },
        { key: "a", label: "Scope", render: (r) => (r.account_id ? accounts.find((a) => a.id === r.account_id)?.name ?? "account" : "global") }, { key: "source_system", label: "Source" }]} />}</Async>
      <form className="mt-3 flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
        <Field label="Raw stage"><input required className={inputCls} value={f.raw_stage} onChange={(e) => setF({ ...f, raw_stage: e.target.value })} /></Field>
        <Field label="Normalized"><select className={inputCls} value={f.normalized_stage} onChange={(e) => setF({ ...f, normalized_stage: e.target.value })}>{STAGES.map((s) => <option key={s}>{s}</option>)}</select></Field>
        <Field label="Qualification"><select className={inputCls} value={f.qualification_state} onChange={(e) => setF({ ...f, qualification_state: e.target.value })}>{["qualified", "unqualified", "unknown"].map((s) => <option key={s}>{s}</option>)}</select></Field>
        <Field label="Account (optional)"><select className={inputCls} value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}><option value="">Global</option>{accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field>
        <Button type="submit">Save mapping</Button>
      </form>
      {m.error ? <ErrorView error={m.error} /> : null}
    </Card>
  );
}

function ValidationTemplates() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["vtemplates"], queryFn: () => api.get<any[]>("/api/v1/admin/validation-templates") });
  const [name, setName] = useState("custom");
  const [text, setText] = useState("");
  const m = useMutation({ mutationFn: () => api.post("/api/v1/admin/validation-templates", {}, { name, questions: text.split("\n").map((t) => t.trim()).filter(Boolean).map((t, i) => ({ key: `q${i + 1}`, text: t, required: true })) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["vtemplates"] }) });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Leadership validation templates"><Async q={q}>{(d) => <div className="space-y-3">{d.map((t) => <details key={t.id} className="text-[13px]"><summary className="cursor-pointer">{t.name} v{t.version} <span className="text-xs text-muted">{JSON.stringify(t.scope)}</span></summary>
        <ol className="mt-1 list-decimal pl-5 text-xs">{t.questions.map((x: any) => <li key={x.key}>{x.text}</li>)}</ol></details>)}</div>}</Async></Card>
      <Card title="New template version">
        <Field label="Name"><input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Questions (one per line)"><textarea className={inputCls} rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <Button onClick={() => m.mutate()} disabled={!text.trim() || m.isPending}>Save</Button>
        {m.error ? <ErrorView error={m.error} /> : null}
      </Card>
    </div>
  );
}

function Schedules({ accounts }: { accounts: any[] }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["schedules"], queryFn: () => api.get<any[]>("/api/v1/admin/schedules") });
  const cat = useQuery({ queryKey: ["agent-catalog"], queryFn: () => api.get("/api/v1/agents") });
  const [f, setF] = useState({ account_id: "", workflow: "reconcile_crm", interval_minutes: 1440 });
  const m = useMutation({ mutationFn: () => api.post("/api/v1/admin/schedules", {}, f), onSuccess: () => qc.invalidateQueries({ queryKey: ["schedules"] }) });
  return (
    <Card title="Continuous intelligence schedules" subtitle="Scheduled runs execute only while the backend worker is running and use the requester's current permissions.">
      <Async q={q}>{(d) => <Table dense rows={d} columns={[{ key: "a", label: "Account", render: (r) => accounts.find((a) => a.id === r.account_id)?.name ?? r.account_id }, { key: "workflow", label: "Workflow", render: (r) => label(r.workflow) },
        { key: "interval_minutes", label: "Every (min)", align: "right" }, { key: "e", label: "Enabled", render: (r) => (r.enabled ? "yes" : "no") }, { key: "n", label: "Last run", render: (r) => (r.last_run_at ? date(r.last_run_at) : "never") }]} />}</Async>
      <form className="mt-3 flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
        <Field label="Account"><select required className={inputCls} value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}><option value="">—</option>{accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field>
        <Field label="Workflow"><select className={inputCls} value={f.workflow} onChange={(e) => setF({ ...f, workflow: e.target.value })}>{(cat.data?.workflows ?? []).map((w: any) => <option key={w.name} value={w.name}>{label(w.name)}</option>)}</select></Field>
        <Field label="Interval (min, ≥ 15)"><input type="number" min={15} className={inputCls} value={f.interval_minutes} onChange={(e) => setF({ ...f, interval_minutes: Number(e.target.value) })} /></Field>
        <Button type="submit">Add schedule</Button>
      </form>
      {m.error ? <ErrorView error={m.error} /> : null}
    </Card>
  );
}

function Learning() {
  const qc = useQueryClient();
  const { accounts } = useApp();
  const [acct, setAcct] = useState(accounts[0]?.id ?? "");
  const q = useQuery({ queryKey: ["proposals", acct], enabled: !!acct, queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/learning-proposals", { account_id: acct }) });
  const review = useMutation({ mutationFn: ({ id, decision }: { id: string; decision: string }) => api.post("/api/v1/accounts/{account_id}/learning-proposals/{pid}/review", { account_id: acct, pid: id }, { decision }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["proposals", acct] }) });
  return (
    <Card title="Learning proposals" subtitle="Proposed by the Learning & Feedback agent. Nothing changes production rules until an authorized reviewer approves it."
      actions={<select aria-label="Account" className={inputCls} value={acct} onChange={(e) => setAcct(e.target.value)}>{accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}>
      <Async q={q} empty={(d) => !d.length && <div className="text-xs text-muted">No proposals. Run the learning_review workflow after feedback is captured.</div>}>{(d) => <Table rows={d} columns={[
        { key: "type", label: "Type", render: (r) => label(r.type) }, { key: "payload", label: "Proposal", render: (r) => <span className="font-mono text-[11px]">{JSON.stringify(r.payload)}</span> },
        { key: "rationale", label: "Rationale", render: (r) => <span className="text-xs">{r.rationale}</span> }, { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
        { key: "a", label: "", render: (r) => r.status === "proposed" && <div className="flex gap-1"><Button size="sm" onClick={() => review.mutate({ id: r.id, decision: "approved" })}>Approve</Button><Button size="sm" variant="ghost" onClick={() => review.mutate({ id: r.id, decision: "rejected" })}>Reject</Button></div> }]} />}</Async>
      {review.error ? <ErrorView error={review.error} /> : null}
    </Card>
  );
}

function Audit() {
  const [action, setAction] = useState("");
  const q = useQuery({ queryKey: ["audit", action], queryFn: () => api.get<any[]>("/api/v1/admin/audit", {}, { action: action || undefined, limit: 300 }) });
  return (
    <Card title="Audit log (append-only)" actions={<input aria-label="Filter action" className={inputCls} placeholder="Filter by action, e.g. hypothesis.transition" value={action} onChange={(e) => setAction(e.target.value)} />}>
      <Async q={q}>{(d) => <Table dense rows={d} columns={[{ key: "occurred_at", label: "When", render: (r) => new Date(r.occurred_at).toLocaleString() }, { key: "action", label: "Action", render: (r) => <span className="font-mono text-[11px]">{r.action}</span> },
        { key: "actor_type", label: "Actor" }, { key: "entity", label: "Entity", render: (r) => `${r.entity_type ?? ""} ${r.entity_id?.slice(0, 8) ?? ""}` }, { key: "p", label: "Payload", render: (r) => <span className="font-mono text-[10px]">{JSON.stringify(r.payload ?? {}).slice(0, 160)}</span> }]} />}</Async>
    </Card>
  );
}
