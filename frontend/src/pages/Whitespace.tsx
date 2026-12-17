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
  const [f, setF] = useState<{ whitespace_class?: string; business_unit_id?: string; practice_id?: string; lifecycle_state?: string; offering_id?: string; sort: string }>({ sort: "priority" });
  const [sel, setSel] = useState<string[]>([]);
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => api.get<any[]>("/api/v1/catalog/practices") });
  const offerings = useQuery({ queryKey: ["offerings"], queryFn: () => api.get<any[]>("/api/v1/catalog/offerings") });
  const coverage = useQuery({ queryKey: ["offering-coverage", accountId], enabled: view === "offerings",
    queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/offerings/coverage", p) });
  const landscape = useQuery({ queryKey: ["competitor-landscape", accountId], enabled: view === "competitors",
    queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/competitors/landscape", p) });
  const apiView = { ranked: undefined, incomplete: "incomplete", low_confidence: "low_confidence", unresolved_coverage: "unresolved_coverage" }[view];
  const hyps = useQuery({ queryKey: ["hyps", accountId, f, apiView],
    enabled: !["candidates", "policy", "offerings", "competitors"].includes(view),
    queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses", p, { ...f, view: apiView, limit: 300 }) });
  const cands = useQuery({ queryKey: ["candidates", accountId], enabled: view === "candidates", queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/whitespace/candidates", p) });
  const discover = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/whitespace/discover", p, {}),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["hyps"] }); qc.invalidateQueries({ queryKey: ["candidates"] });
      qc.invalidateQueries({ queryKey: ["offering-coverage"] }); qc.invalidateQueries({ queryKey: ["competitor-landscape"] }); } });
  const rescore = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/scores/recompute", p, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["hyps"] }) });
  const compare = useQuery({ queryKey: ["compare", accountId, sel], enabled: view === "compare" && sel.length > 1,
    queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/hypotheses/compare", p, { ids: sel.join(",") }) });
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length < 6 ? [...s, id] : s));
  const items: any[] = hyps.data?.items ?? [];
  const platformOfferings = (offerings.data ?? []).filter((o) => o.offering_type !== "engagement_format");

  return (
    <div className="space-y-4">
      <PageHeader title="Whitespace Discovery & Prioritization" subtitle={hyps.data?.label}
        actions={<><Button onClick={() => rescore.mutate()} disabled={rescore.isPending}>{rescore.isPending ? "Scoring…" : "Recompute scores"}</Button>
          <Button variant="primary" onClick={() => discover.mutate()} disabled={discover.isPending}>{discover.isPending ? "Discovering…" : "Run whitespace discovery"}</Button></>} />
      {discover.data && <Notice>Discovery: {discover.data.hypotheses_created} hypotheses created, {discover.data.hypotheses_updated} updated, {discover.data.hypotheses_semantic_duplicates} semantic duplicates detected; {discover.data.candidates_created} new candidates.
        {discover.data.offerings_matched && Object.keys(discover.data.offerings_matched).length > 0 && <> Offerings mapped: {Object.entries(discover.data.offerings_matched).map(([k, v]) => `${k} (${v})`).join(", ")}.</>}
        {discover.data.immersion_days_suggested != null && <> Immersion Days suggested: {discover.data.immersion_days_suggested}.</>}
        Classes: {Object.entries(discover.data.by_class ?? {}).map(([k, v]) => `${label(k)} ${v}`).join(", ") || "none"}. Whitespace requires evidenced demand; blank cells are never treated as whitespace.</Notice>}
      {(discover.error || rescore.error) && <ErrorView error={discover.error ?? rescore.error} />}
      <div className="flex flex-wrap gap-2">
        <Sel label="Type" value={f.whitespace_class} onChange={(v) => setF({ ...f, whitespace_class: v })} options={CLASSES.map((c) => [c, label(c)])} />
        <Sel label="BU" value={f.business_unit_id} onChange={(v) => setF({ ...f, business_unit_id: v })} options={(bus.data ?? []).map((b) => [b.id, b.name])} />
        <Sel label="Practice" value={f.practice_id} onChange={(v) => setF({ ...f, practice_id: v })} options={(practices.data ?? []).map((x) => [x.id, x.name])} />
        <Sel label="Offering" value={f.offering_id} onChange={(v) => setF({ ...f, offering_id: v })} options={platformOfferings.map((o) => [o.id, o.name])} />
        <Sel label="Sort" value={f.sort} onChange={(v) => setF({ ...f, sort: v ?? "priority" })} options={[["priority", "Effective priority"], ["right_to_win", "Right to win"], ["recent", "Most recent"]]} noAll />
      </div>
      <Tabs value={view} onChange={setView} tabs={[{ id: "ranked", label: "Ranked" }, { id: "offerings", label: "TCS offerings" }, { id: "competitors", label: "Competitors" },
        { id: "matrix", label: "Value vs right-to-win" }, { id: "incomplete", label: "Incomplete scoring" },
        { id: "low_confidence", label: "Low confidence" }, { id: "unresolved_coverage", label: "Unresolved coverage" }, { id: "candidates", label: "Raw candidates" },
        { id: "compare", label: `Compare (${sel.length})` }, ...(can("policy:propose") || can("policy:approve") ? [{ id: "policy", label: "Scoring policy" }] : [])]} />
      {view === "policy" && <Scoring />}
      {view === "offerings" ? (
        <OfferingsCoverage q={coverage} onOpen={(id) => nav(`/opportunities/${id}`)} />
      ) : view === "competitors" ? (
        <CompetitorLandscape q={landscape} />
      ) : view === "policy" ? null : view === "matrix" ? (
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
              <div className="text-xs">Offerings: {(h.offerings ?? []).map((o: any) => o.name).join(", ") || "—"}</div>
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
              {(h.offerings?.length > 0 || h.engagement_formats?.length > 0) && (
                <div className="mt-2 space-y-1 text-[11px]">
                  {h.offerings?.length > 0 && <div className="flex flex-wrap items-center gap-1"><span className="text-muted">TCS offerings:</span>
                    {h.offerings.map((o: any) => <Badge key={o.id} value={o.name} title={`${o.offering_type} · fit ${num((o.score ?? 0) * 100, 0)}`} />)}</div>}
                  {h.engagement_formats?.length > 0 && <div className="text-muted">Immersion / engagement: {h.engagement_formats.join("; ")}</div>}
                </div>
              )}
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

function OfferingsCoverage({ q, onOpen }: { q: any; onOpen: (id: string) => void }) {
  return (
    <Async q={q}>{(d: any) => (
      <div className="space-y-3">
        <Notice>{d.note} {d.label}</Notice>
        <div className="grid gap-3 lg:grid-cols-2">
          {(d.offerings ?? []).map((o: any) => (
            <Card key={o.id} title={o.name} subtitle={`${label(o.offering_type)} · ${o.classification}`}>
              <div className="mb-2 flex flex-wrap gap-1.5">
                <Badge value={o.status} />
                <Badge value={o.approved ? "approved" : "pending"} />
                {o.offering_type === "engagement_format" ? <Badge value={`${o.recommended_sessions} suggested`} /> :
                  <Badge value={`${o.total_hypotheses} hypotheses`} />}
              </div>
              {!o.matchable && <p className="mb-2 text-xs text-muted">Not matchable yet — supply an approved description before whitespace can map this offering.</p>}
              {o.offering_type !== "engagement_format" && (
                <ul className="space-y-1.5 text-[13px]">
                  {(o.business_units ?? []).filter((b: any) => b.count > 0).map((b: any) => (
                    <li key={b.business_unit_id} className="rounded border border-line px-2 py-1.5">
                      <div className="flex justify-between gap-2"><span className="font-medium">{b.business_unit}</span><span className="num text-xs text-muted">{b.count}</span></div>
                      <ul className="mt-1 space-y-0.5 text-xs text-muted">
                        {b.hypotheses.slice(0, 3).map((h: any) => (
                          <li key={h.hypothesis_id}><button className="text-left text-accent hover:underline" onClick={() => onOpen(h.hypothesis_id)}>{h.code}: {h.title}</button></li>
                        ))}
                      </ul>
                    </li>
                  ))}
                  {(o.business_units ?? []).every((b: any) => b.count === 0) && <li className="text-xs text-muted">No hypotheses mapped yet. Run whitespace discovery after demand signals exist.</li>}
                </ul>
              )}
            </Card>
          ))}
        </div>
      </div>
    )}</Async>
  );
}

function CompetitorLandscape({ q }: { q: any }) {
  return (
    <Async q={q}>{(d: any) => (
      <div className="space-y-4">
        <Notice tone="warn">{(d.notes ?? []).join(" ")}</Notice>
        <Card title="Key competitors — market upper hands" subtitle="Illustrative market briefing for Accenture, Cognizant and peers. Not account evidence, revenue or share.">
          <div className="grid gap-3 lg:grid-cols-2">
            {(d.key_competitors ?? []).map((c: any) => (
              <div key={c.name} className="rounded border border-line p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium">{c.name}</div>
                  <Badge value={c.status === "data_recorded" ? "account data" : "market note only"} />
                </div>
                {c.typical_battlegrounds?.length > 0 && <div className="mt-1 text-[11px] text-muted">Battlegrounds: {c.typical_battlegrounds.join(" · ")}</div>}
                <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[13px]">
                  {(c.upper_hands ?? []).map((u: string, i: number) => <li key={i}>{u}</li>)}
                </ul>
                {c.account_presence_count > 0 && <div className="mt-2 text-[11px] text-muted">{c.account_presence_count} presence record(s) on this account</div>}
              </div>
            ))}
          </div>
        </Card>
        <Card title="Account competitive landscape" subtitle={`${d.summary?.competitors_with_data ?? 0} competitors with recorded account data · ${d.summary?.renewal_windows ?? 0} renewal windows`}>
          <Table dense rows={(d.competitors ?? []).filter((c: any) => c.status === "data_recorded")} columns={[
            { key: "name", label: "Competitor" },
            { key: "bus", label: "BUs", render: (r) => (r.business_units ?? []).join(", ") || "—" },
            { key: "pres", label: "Presence", align: "right", render: (r) => r.presence?.length ?? 0 },
            { key: "crm", label: "CRM named", align: "right", render: (r) => r.crm?.opportunities ?? 0 },
            { key: "uh", label: "Upper hands", render: (r) => <span className="text-xs text-muted">{(r.upper_hands ?? []).slice(0, 2).join("; ") || "—"}</span> },
          ]} />
          {(d.competitors ?? []).every((c: any) => c.status !== "data_recorded") && (
            <Empty title="No account-level competitor data">Record incumbents on Presence, or import CRM with a competitor column. Market upper hands above still apply as briefing notes.</Empty>
          )}
        </Card>
      </div>
    )}</Async>
  );
}

function Sel({ label: l, value, onChange, options, noAll }: { label: string; value?: string; onChange: (v?: string) => void; options: string[][]; noAll?: boolean }) {
  return <label className="text-xs text-muted">{l} <select aria-label={l} className={cx(inputCls, "ml-1 w-44")} value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
    {!noAll && <option value="">All</option>}{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>;
}
