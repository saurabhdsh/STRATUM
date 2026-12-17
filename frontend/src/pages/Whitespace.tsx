import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAcct } from "../components/AppContext";
import { SpecChart } from "../components/Chart";
import { Async, Badge, Button, Card, Empty, ErrorView, Notice, PageHeader, Table, Tabs, cx, inputCls } from "../components/ui";
import { label, num } from "../lib/format";
import { useApp } from "../components/AppContext";
import { Scoring } from "./Admin";

const CLASSES = ["presence", "capability", "strategic", "competitive", "expansion", "pipeline", "conversion", "ai_transformation", "unknown_coverage"];

export function Whitespace() {
  const { accountId, p } = useAcct();
  const { can } = useApp();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [view, setView] = useState("ranked");
  const [f, setF] = useState<{ whitespace_class?: string; business_unit_id?: string; practice_id?: string; lifecycle_state?: string; sort: string }>({ sort: "priority" });
  const [sel, setSel] = useState<string[]>([]);
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => api.get<any[]>("/api/v1/catalog/practices") });
  const apiView = { ranked: undefined, incomplete: "incomplete", low_confidence: "low_confidence", unresolved_coverage: "unresolved_coverage" }[view];
  const hyps = useQuery({ queryKey: ["hyps", accountId, f, apiView], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses", p, { ...f, view: apiView, limit: 300 }) });
  const cands = useQuery({ queryKey: ["candidates", accountId], enabled: view === "candidates", queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/whitespace/candidates", p) });
  const discover = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/whitespace/discover", p, {}),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["hyps"] }); qc.invalidateQueries({ queryKey: ["candidates"] }); } });
  const rescore = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/scores/recompute", p, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["hyps"] }) });
  const compare = useQuery({ queryKey: ["compare", accountId, sel], enabled: view === "compare" && sel.length > 1,
    queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/hypotheses/compare", p, { ids: sel.join(",") }) });
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length < 6 ? [...s, id] : s));
  const items: any[] = hyps.data?.items ?? [];

  return (
    <div className="space-y-4">
      <PageHeader title="Whitespace Discovery & Prioritization" subtitle={hyps.data?.label}
        actions={<><Button onClick={() => rescore.mutate()} disabled={rescore.isPending}>{rescore.isPending ? "Scoring…" : "Recompute scores"}</Button>
          <Button variant="primary" onClick={() => discover.mutate()} disabled={discover.isPending}>{discover.isPending ? "Discovering…" : "Run whitespace discovery"}</Button></>} />
      {discover.data && <Notice>Discovery: {discover.data.hypotheses_created} hypotheses created, {discover.data.hypotheses_updated} updated, {discover.data.hypotheses_semantic_duplicates} semantic duplicates detected; {discover.data.candidates_created} new candidates. Classes: {Object.entries(discover.data.by_class ?? {}).map(([k, v]) => `${label(k)} ${v}`).join(", ") || "none"}. Whitespace requires evidenced demand; blank cells are never treated as whitespace.</Notice>}
      {(discover.error || rescore.error) && <ErrorView error={discover.error ?? rescore.error} />}
      <div className="flex flex-wrap gap-2">
        <Sel label="Type" value={f.whitespace_class} onChange={(v) => setF({ ...f, whitespace_class: v })} options={CLASSES.map((c) => [c, label(c)])} />
        <Sel label="BU" value={f.business_unit_id} onChange={(v) => setF({ ...f, business_unit_id: v })} options={(bus.data ?? []).map((b) => [b.id, b.name])} />
        <Sel label="Practice" value={f.practice_id} onChange={(v) => setF({ ...f, practice_id: v })} options={(practices.data ?? []).map((x) => [x.id, x.name])} />
        <Sel label="Sort" value={f.sort} onChange={(v) => setF({ ...f, sort: v ?? "priority" })} options={[["priority", "Effective priority"], ["right_to_win", "Right to win"], ["recent", "Most recent"]]} noAll />
      </div>
      <Tabs value={view} onChange={setView} tabs={[{ id: "ranked", label: "Ranked" }, { id: "matrix", label: "Value vs right-to-win" }, { id: "incomplete", label: "Incomplete scoring" },
        { id: "low_confidence", label: "Low confidence" }, { id: "unresolved_coverage", label: "Unresolved coverage" }, { id: "candidates", label: "Raw candidates" },
        { id: "compare", label: `Compare (${sel.length})` }, ...(can("policy:propose") || can("policy:approve") ? [{ id: "policy", label: "Scoring policy" }] : [])]} />
      {view === "policy" && <Scoring />}
      {view === "policy" ? null : view === "matrix" ? (
        <Card title="Commercial attractiveness vs right to win" subtitle="Scored hypotheses only; unscored factors are not plotted as zero.">
          <SpecChart spec={{ type: "scatter", title: "Commercial attractiveness vs right to win", points: items.filter((h) => h.score).map((h) => ({ x: h.score.commercial_attractiveness, y: h.score.right_to_win, label: h.code })) }} />
          <p className="text-xs text-muted">{items.filter((h) => h.score?.commercial_attractiveness != null && h.score?.right_to_win != null).length} of {items.length} hypotheses have both factors.</p>
        </Card>
      ) : view === "candidates" ? (
        <Async q={cands} empty={(d) => !d.length && <Empty title="No candidates" />}>{(d: any[]) => <Card><Table rows={d} columns={[
          { key: "title", label: "Candidate" }, { key: "c", label: "Class", render: (r) => <Badge value={r.whitespace_class} /> },
          { key: "cov", label: "Coverage", render: (r) => <Badge value={r.coverage_state} /> }, { key: "s", label: "Status", render: (r) => <Badge value={r.status} /> },
          { key: "r", label: "Rationale", render: (r) => <span className="text-xs text-muted">{r.rationale}</span> },
          { key: "v", label: "", render: (r) => r.requires_validation ? <Badge value="needs_validation" /> : null }]} /></Card>}</Async>
      ) : view === "compare" ? (
        sel.length < 2 ? <Empty title="Select 2–6 hypotheses">Tick hypotheses in the Ranked tab to compare them side by side.</Empty> :
          <Async q={compare}>{(d) => <Card><div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${d.length}, minmax(0,1fr))` }}>
            {d.map((h: any) => <div key={h.id} className="space-y-1.5 rounded border border-line p-3 text-[13px]">
              <div className="font-mono text-[11px] text-muted">{h.code}</div><div className="font-medium">{h.title}</div>
              <div className="flex gap-1"><Badge value={h.whitespace_class} /><Badge value={h.lifecycle_state} /></div>
              <dl className="space-y-0.5 text-xs">{h.score ? Object.entries({ "Effective priority": h.score.effective_priority, "Commercial attractiveness": h.score.commercial_attractiveness,
                "Right to win": h.score.right_to_win, "Evidence confidence": h.score.evidence_confidence, "Scoring coverage": h.score.scoring_coverage != null ? `${Math.round(h.score.scoring_coverage * 100)}%` : null })
                .map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-muted">{k}</dt><dd className="num">{typeof v === "number" ? num(v, 1) : v ?? "unknown"}</dd></div>) : <div className="text-muted">Not scored</div>}</dl>
              <div className="text-xs">Evidence: {h.evidence_count}{h.has_contradicting_evidence ? " · has contradicting evidence" : ""}</div>
              <div className="text-xs text-muted">{h.business_problem}</div></div>)}</div></Card>}</Async>
      ) : (
        <Async q={hyps} empty={(d: any) => !d.items.length && <Empty title="No hypotheses in this view">Whitespace discovery needs evidenced customer demand (priorities, problems or signals). Add intelligence or run the research workflow, then discover.</Empty>}>
          {() => <div className="grid gap-3 xl:grid-cols-2">{items.map((h) => (
            <article key={h.id} className={cx("rounded-lg border bg-panel p-4", sel.includes(h.id) ? "border-accent" : "border-line")}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-[11px] text-muted"><span className="font-mono">{h.code}</span><span>{h.business_unit?.name ?? "BU unmapped"} · {h.practice?.name ?? "practice unmapped"}</span></div>
                  <button onClick={() => nav(`/opportunities/${h.id}`)} className="mt-0.5 text-left text-[14px] font-medium hover:underline">{h.title}</button>
                </div>
                <label className="flex shrink-0 items-center gap-1 text-[11px] text-muted"><input type="checkbox" checked={sel.includes(h.id)} onChange={() => toggle(h.id)} />compare</label>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5"><Badge value={h.whitespace_class} /><Badge value={h.lifecycle_state} /><Badge value={h.classification} />
                <Badge value={`presence: ${h.tcs_presence}`} />{h.score && <Badge value={h.score.status} />}{h.has_contradicting_evidence && <Badge value="conflicting" title="Contradicting evidence exists" />}</div>
              <div className="mt-3 grid grid-cols-4 gap-2 text-center">
                {[["Priority", h.score?.effective_priority], ["Attractiveness", h.score?.commercial_attractiveness], ["Right to win", h.score?.right_to_win], ["Confidence", h.score?.evidence_confidence]].map(([l, v]) => (
                  <div key={l as string} className="rounded bg-canvas py-1.5"><div className="num text-[15px] font-semibold">{v == null ? "—" : num(v as number, 0)}</div><div className="text-[10px] text-muted">{l}</div></div>))}
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-muted"><span>{h.evidence_count} supporting evidence · value {h.value?.withheld ? "withheld" : h.value?.low ? `${h.value.currency} ${h.value.low}–${h.value.high} (${h.value.classification})` : "unknown"}</span>
                <span>{h.label}</span></div>
            </article>))}</div>}
        </Async>
      )}
    </div>
  );
}

function Sel({ label: l, value, onChange, options, noAll }: { label: string; value?: string; onChange: (v?: string) => void; options: string[][]; noAll?: boolean }) {
  return <label className="text-xs text-muted">{l} <select aria-label={l} className={cx(inputCls, "ml-1 w-44")} value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
    {!noAll && <option value="">All</option>}{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>;
}
