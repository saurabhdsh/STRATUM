import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auth } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { Async, Badge, Button, Card, Drawer, Empty, ErrorView, Field, Notice, PageHeader, Table, Tabs, inputCls } from "../components/ui";
import { date, label } from "../lib/format";

const ACTIVE = ["pending", "running"];

export function Agents() {
  const { accountId, p } = useAcct();
  const { can } = useApp();
  const qc = useQueryClient();
  const [tab, setTab] = useState("runs");
  const [runId, setRunId] = useState<string>();
  const [wf, setWf] = useState("full_refresh");
  const [budget, setBudget] = useState("");
  const [bu, setBu] = useState("");
  const [urls, setUrls] = useState("");
  const cat = useQuery({ queryKey: ["agent-catalog"], queryFn: () => api.get("/api/v1/agents") });
  const runs = useQuery({ queryKey: ["runs", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/agents/runs", p),
    refetchInterval: (q) => ((q.state.data as any[] | undefined)?.some((r) => ACTIVE.includes(r.status)) ? 3000 : false) });
  const usage = useQuery({ queryKey: ["usage", accountId], enabled: tab === "usage", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/agents/usage", p) });
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const start = useMutation({
    mutationFn: () => api.post("/api/v1/accounts/{account_id}/agents/runs", p, { workflow: wf, budget_usd: budget ? Number(budget) : undefined,
      params: { business_unit_id: bu || undefined, urls: urls ? urls.split(/\s+/).filter(Boolean) : undefined } }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["runs"] }); setRunId(r.id); } });
  const selWf = cat.data?.workflows.find((w: any) => w.name === wf);
  return (
    <div className="space-y-4">
      <PageHeader title="Agent Command Center" subtitle="Observable execution traces and structured outputs. Hidden model reasoning is never shown. Agent output is untrusted until validated." />
      {cat.data && !cat.data.llm.configured && <Notice tone="warn">No LLM provider is configured. LLM-dependent steps (e.g. customer research) are recorded as skipped, never simulated. Deterministic agents run normally. Configure a provider in Administration.</Notice>}
      {cat.data?.llm.configured && <Notice>LLM provider: {cat.data.llm.provider}. Confidential data is sent only when the data-handling policy allows it.</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "runs", label: "Runs" }, { id: "agents", label: "Agents" }, { id: "workflows", label: "Workflows" }, { id: "usage", label: "Tokens & cost" }]} />
      {tab === "runs" && (<>
        {can("agents:run") && <Card title="Start a workflow">
          <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
            <Field label="Workflow"><select className={inputCls} value={wf} onChange={(e) => setWf(e.target.value)}>{(cat.data?.workflows ?? []).map((w: any) => <option key={w.name} value={w.name}>{label(w.name)}</option>)}</select></Field>
            {(selWf?.requires ?? []).includes("business_unit_id") || wf === "analyze_bu" ? <Field label="Business unit"><select className={inputCls} value={bu} onChange={(e) => setBu(e.target.value)}><option value="">—</option>{(bus.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field> : null}
            {["research_customer", "full_refresh"].includes(wf) && <Field label="Source URLs (optional)" hint="Public URLs; SSRF-protected"><input className={`${inputCls} w-80`} value={urls} onChange={(e) => setUrls(e.target.value)} placeholder="https://…" /></Field>}
            <Field label="Budget cap (USD)"><input className={`${inputCls} w-28`} inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="default" /></Field>
            <Button type="submit" variant="primary" disabled={start.isPending}>Start</Button>
          </form>
          {selWf && <p className="mt-2 text-xs text-muted">{selWf.description}</p>}
          {start.error ? <div className="mt-2"><ErrorView error={start.error} /></div> : null}
        </Card>}
        <Card title="Runs"><Async q={runs} empty={(d) => !d.length && <Empty title="No runs yet" />}>{(d) => <Table rows={d} onRow={(r) => setRunId(r.id)} columns={[
          { key: "workflow", label: "Workflow", render: (r) => label(r.workflow) }, { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
          { key: "created_at", label: "Started", render: (r) => date(r.created_at) }, { key: "tokens", label: "Tokens", align: "right", render: (r) => (r.tokens_in ?? 0) + (r.tokens_out ?? 0) },
          { key: "cost_usd", label: "Cost (USD)", align: "right", render: (r) => Number(r.cost_usd ?? 0).toFixed(4) }, { key: "error", label: "Error", render: (r) => <span className="text-xs text-absent">{r.error}</span> }]} />}</Async></Card>
      </>)}
      {tab === "agents" && <Async q={cat}>{(c: any) => <Card><Table rows={c.agents} rowKey={(r) => r.name} columns={[
        { key: "name", label: "Agent", render: (r) => <span className="font-medium">{label(r.name)}</span> }, { key: "version", label: "Version" },
        { key: "description", label: "Purpose", render: (r) => <span className="text-xs">{r.description}</span> },
        { key: "m", label: "Mode", render: (r) => <Badge value={r.uses_llm ? "llm" : "deterministic"} /> }, { key: "tools", label: "Tools", render: (r) => <span className="text-[11px] text-muted">{r.tools?.join(", ")}</span> },
        { key: "lim", label: "Limits", render: (r) => <span className="text-[11px] text-muted">{r.max_attempts} attempts · {r.timeout_seconds}s</span> }]} /></Card>}</Async>}
      {tab === "workflows" && <Async q={cat}>{(c: any) => <div className="grid gap-3 lg:grid-cols-2">{c.workflows.map((w: any) => (
        <Card key={w.name} title={label(w.name)} subtitle={w.description}><ol className="space-y-1 text-[12px]">{w.steps.map((s: any) => (
          <li key={s.key}><span className="font-medium">{s.key}</span> <span className="text-muted">({s.agent}){s.depends_on.length ? ` ← ${s.depends_on.join(", ")}` : ""}{s.optional ? " · optional" : ""}</span></li>))}</ol></Card>))}</div>}</Async>}
      {tab === "usage" && <Card title="Model usage" subtitle="Cost is estimated from configured per-token pricing."><Async q={usage} empty={(d) => !d.length && <Empty title="No model calls recorded" />}>{(d) => <Table rows={d} rowKey={(r, i) => `${r.model}${r.purpose}${i}`} columns={[
        { key: "provider", label: "Provider" }, { key: "model", label: "Model" }, { key: "purpose", label: "Purpose" }, { key: "calls", label: "Calls", align: "right" },
        { key: "tokens_in", label: "Tokens in", align: "right" }, { key: "tokens_out", label: "Tokens out", align: "right" }, { key: "cost_usd", label: "USD", align: "right" }, { key: "failures", label: "Failures", align: "right" }]} />}</Async></Card>}
      <RunDrawer runId={runId} onClose={() => setRunId(undefined)} />
    </div>
  );
}

function RunDrawer({ runId, onClose }: { runId?: string; onClose: () => void }) {
  const { accountId, p } = useAcct();
  const qc = useQueryClient();
  const rp = { ...p, run_id: runId ?? "" };
  // Polling is a fallback for proxies that buffer Server-Sent Events; SSE gives step-level progress when available.
  const run = useQuery({ queryKey: ["run", accountId, runId], enabled: !!runId, queryFn: () => api.get("/api/v1/accounts/{account_id}/agents/runs/{run_id}", rp),
    refetchInterval: (q) => (ACTIVE.includes((q.state.data as any)?.status) ? 2000 : false) });
  const [live, setLive] = useState<any>();
  // Server-Sent Events progress stream (fetch-based so the bearer token is sent as a header, not in the URL).
  useEffect(() => {
    if (!runId || !run.data || !ACTIVE.includes(run.data.status)) return;
    const ctl = new AbortController();
    (async () => {
      try {
        const res = await fetch(`/api/v1/accounts/${accountId}/agents/runs/${runId}/events`, { headers: { Authorization: `Bearer ${auth.get()}` }, signal: ctl.signal });
        const reader = res.body!.getReader();
        const dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const parts = buf.split("\n\n");
          buf = parts.pop() ?? "";
          for (const part of parts) {
            const ev = /event: (\w+)/.exec(part)?.[1];
            const data = /data: (.*)/.exec(part)?.[1];
            if (ev === "progress" && data) setLive(JSON.parse(data));
            if (ev === "done") { qc.invalidateQueries({ queryKey: ["run", accountId, runId] }); qc.invalidateQueries({ queryKey: ["runs"] }); }
          }
        }
      } catch { /* aborted or stream closed */ }
    })();
    return () => ctl.abort();
  }, [runId, run.data?.status, accountId, qc]);
  const cancel = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/agents/runs/{run_id}/cancel", rp, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["run", accountId, runId] }) });
  const resume = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/agents/runs/{run_id}/resume", rp, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["run", accountId, runId] }) });
  if (!runId) return null;
  return (
    <Drawer open wide onClose={() => { setLive(undefined); onClose(); }} title="Run detail">
      <Async q={run}>{(r: any) => {
        const liveStatus = Object.fromEntries((live?.steps ?? []).map((s: any) => [s.step_key, s.status]));
        return (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{label(r.workflow)}</span><Badge value={live?.run_status ?? r.status} />
              <span className="text-xs text-muted">v{r.workflow_version} · {(r.tokens_in ?? 0) + (r.tokens_out ?? 0)} tokens · USD {Number(r.cost_usd ?? 0).toFixed(4)}{r.budget_usd != null ? ` of ${r.budget_usd} budget` : ""}</span>
              <div className="flex-1" />
              {ACTIVE.includes(r.status) && <Button size="sm" variant="danger" onClick={() => cancel.mutate()}>Cancel</Button>}
              {["failed", "partial", "cancelled"].includes(r.status) && <Button size="sm" onClick={() => resume.mutate()}>Resume unfinished steps</Button>}
            </div>
            {r.error && <ErrorView error={{ message: r.error }} />}
            {r.status === "awaiting_review" && <Notice>Outputs await human review. Hypotheses stay at "hypothesis generated" until account leaders review them.</Notice>}
            <Table rows={r.steps} rowKey={(s) => s.id} columns={[
              { key: "step_key", label: "Step", render: (s) => <span className="font-medium">{s.step_key}</span> }, { key: "agent", label: "Agent", render: (s) => `${s.agent} v${s.agent_version}` },
              { key: "status", label: "Status", render: (s) => <Badge value={liveStatus[s.step_key] ?? s.status} /> }, { key: "attempt", label: "Attempt", render: (s) => `${s.attempt}/${s.max_attempts}` },
              { key: "duration_ms", label: "ms", align: "right" }, { key: "tok", label: "Tokens", align: "right", render: (s) => (s.tokens_in ?? 0) + (s.tokens_out ?? 0) },
              { key: "v", label: "Validation", render: (s) => (s.validation && Object.keys(s.validation).length ? <Badge value={s.validation.valid === true ? "passed" : s.validation.valid === false ? "failed" : "recorded"} title={JSON.stringify(s.validation)} /> : "—") }]} />
            {r.steps.map((s: any) => (
              <details key={s.id} className="rounded border border-line p-2 text-xs"><summary className="cursor-pointer"><span className="font-medium">{s.step_key}</span>: output, trace and errors</summary>
                {s.error && <div className="mt-1 text-absent">{s.error}</div>}
                {s.trace && <><div className="mt-2 font-medium">Observable trace (tool calls, sources)</div><pre className="max-h-60 overflow-auto rounded bg-canvas p-2 text-[10px]">{JSON.stringify(s.trace, null, 2)}</pre></>}
                {s.output && <><div className="mt-2 font-medium">Structured output</div><pre className="max-h-72 overflow-auto rounded bg-canvas p-2 text-[10px]">{JSON.stringify(s.output, null, 2)}</pre></>}
                {s.validation && <><div className="mt-2 font-medium">Validation</div><pre className="max-h-40 overflow-auto rounded bg-canvas p-2 text-[10px]">{JSON.stringify(s.validation, null, 2)}</pre></>}
              </details>))}
            {r.result && <details className="text-xs"><summary className="cursor-pointer">Run result</summary><pre className="max-h-72 overflow-auto rounded bg-canvas p-2 text-[10px]">{JSON.stringify(r.result, null, 2)}</pre></details>}
          </div>);
      }}</Async>
    </Drawer>
  );
}
