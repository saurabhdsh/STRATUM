import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { EvidenceLinks } from "../components/EvidenceInspector";
import { GraphView } from "../components/GraphView";
import { Async, Badge, Button, Card, Drawer, Empty, Field, PageHeader, Table, Tabs, inputCls } from "../components/ui";
import { date, label } from "../lib/format";

export function NodePanel({ node, onClose }: { node?: any; onClose: () => void }) {
  const { accountId, p } = useAcct();
  const [toClass, setToClass] = useState("Capability");
  const nb = useQuery({ queryKey: ["node", accountId, node?.id], enabled: !!node, queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/graph/nodes/{node_id}", { ...p, node_id: node.id }) });
  const paths = useQuery({ queryKey: ["paths", accountId, node?.id, toClass], enabled: !!node,
    queryFn: () => api.get<any[][]>("/api/v1/accounts/{account_id}/knowledge/graph/paths", p, { from_node: node.id, to_class: toClass }) });
  if (!node) return null;
  return (
    <Drawer open onClose={onClose} title={`${node.class}: ${node.label}`} wide>
      <div className="flex flex-wrap gap-1.5"><Badge value={node.classification} />{node.global && <Badge value="global catalog" />}<span className="text-xs text-muted">confidence {node.confidence ?? "—"}</span></div>
      {node.aliases?.length > 0 && <div className="text-xs text-muted">Aliases: {node.aliases.join(", ")}</div>}
      <Card title="Relationships (with provenance)"><Async q={nb}>{(d: any) => {
        const names = Object.fromEntries(d.nodes.map((n: any) => [n.id, n]));
        return <Table dense rows={d.edges} columns={[
          { key: "s", label: "From", render: (e) => names[e.source]?.label ?? "—" }, { key: "type", label: "Edge", render: (e) => <span className="font-mono text-[11px]">{e.type}</span> },
          { key: "t", label: "To", render: (e) => names[e.target]?.label ?? "—" }, { key: "c", label: "Class", render: (e) => <Badge value={e.classification} /> },
          { key: "d", label: "Effective", render: (e) => date(e.effective_date) }, { key: "p", label: "Provenance", render: (e) => <span className="text-[11px]">{e.provenance?.method ?? e.provenance?.source ?? JSON.stringify(e.provenance ?? {}).slice(0, 60)}</span> },
          { key: "ev", label: "Evidence", render: (e) => <EvidenceLinks ids={e.evidence_ids} /> }]} />;
      }}</Async></Card>
      <Card title="Typed paths" actions={<select aria-label="Path target class" className={inputCls} value={toClass} onChange={(e) => setToClass(e.target.value)}>
        {["Capability", "ServicePractice", "BusinessProblem", "StrategicPriority", "Opportunity", "CrmOpportunity", "BusinessUnit"].map((c) => <option key={c}>{c}</option>)}</select>}>
        <Async q={paths} empty={(d) => !d.length && <div className="text-xs text-muted">No path to {toClass} within 5 hops.</div>}>{(d) => (
          <ol className="space-y-2 text-[12px]">{d.map((path, i) => <li key={i} className="rounded bg-canvas p-2">{path.map((s: any, j: number) => (
            <span key={j}>{s.edge && <span className="mx-1 font-mono text-[10px] text-muted">{s.edge.direction === "forward" ? "—" : "←"}{s.edge.type}{s.edge.direction === "forward" ? "→" : "—"}</span>}
              <span className={s.node.classification === "ai_inferred" ? "italic text-hypothesis" : ""}>{s.node.label}</span></span>))}</li>)}</ol>)}</Async>
      </Card>
    </Drawer>
  );
}

export function Knowledge() {
  const { accountId, p } = useAcct();
  const { openEvidence } = useApp();
  const qc = useQueryClient();
  const [tab, setTab] = useState("graph");
  const [search, setSearch] = useState("");
  const [classes, setClasses] = useState<string[]>([]);
  const [node, setNode] = useState<any>();
  const [q, setQ] = useState("");
  const [ctxBu, setCtxBu] = useState("");
  const [ctxQ, setCtxQ] = useState("");
  const onto = useQuery({ queryKey: ["ontology", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/ontology", p) });
  const graph = useQuery({ queryKey: ["graph", accountId, search, classes], enabled: tab === "graph",
    queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/graph", p, { search: search || undefined, classes: classes.length === 1 ? classes[0] : undefined }) });
  const sync = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/knowledge/graph/sync", p, {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["graph"] }) });
  const results = useQuery({ queryKey: ["search", accountId, q], enabled: tab === "search" && q.length > 2, queryFn: () => api.get("/api/v1/accounts/{account_id}/search", p, { q }) });
  const evidence = useQuery({ queryKey: ["evidence-list", accountId], enabled: tab === "evidence", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/evidence", p, { limit: 300 }) });
  const conflicts = useQuery({ queryKey: ["conflicts", accountId], enabled: tab === "evidence", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/evidence-conflicts", p) });
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const ctx = useQuery({ queryKey: ["envelope", accountId, ctxBu, ctxQ], enabled: tab === "context", queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/context", p, { business_unit_id: ctxBu || undefined, query: ctxQ || undefined }) });
  const allClasses: string[] = onto.data?.classes?.map((c: any) => c.name) ?? [];
  const shown = graph.data && classes.length > 1 ? { nodes: graph.data.nodes.filter((n: any) => classes.includes(n.class)), edges: graph.data.edges } : graph.data;

  return (
    <div className="space-y-4">
      <PageHeader title="Account Knowledge Explorer" subtitle="Ontology-backed knowledge graph, evidence registry, hybrid search and context envelopes."
        actions={<Button onClick={() => sync.mutate()} disabled={sync.isPending}>{sync.isPending ? "Syncing…" : "Sync graph from records"}</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "graph", label: "Graph" }, { id: "search", label: "Hybrid search" }, { id: "evidence", label: "Evidence registry" }, { id: "context", label: "Context envelope" }, { id: "ontology", label: "Ontology" }]} />
      {tab === "graph" && (<>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Search nodes"><input className={inputCls} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="e.g. claims" /></Field>
          <div className="flex flex-wrap gap-1">{allClasses.map((c) => <button key={c} onClick={() => setClasses((s) => (s.includes(c) ? s.filter((x) => x !== c) : [...s, c]))}
            className={`rounded border px-2 py-0.5 text-[11px] ${classes.includes(c) ? "border-accent bg-accent-soft text-accent" : "border-line text-muted"}`}>{c}</button>)}</div>
        </div>
        <Async q={graph} empty={(d: any) => !d.nodes.length && <Empty title="Graph is empty">Sync the graph after adding business units, intelligence, CRM data or engagements.</Empty>}>{() => (
          <div className="grid gap-4 xl:grid-cols-[1fr_280px]">
            <GraphView data={shown} onSelect={setNode} />
            <Card title={`Nodes (${shown.nodes.length})`}><ul className="max-h-[500px] space-y-0.5 overflow-y-auto text-[12px]">{shown.nodes.map((n: any) => (
              <li key={n.id}><button className="w-full text-left hover:underline" onClick={() => setNode(n)}><span className="text-muted">{n.class}</span> · {n.label}</button></li>))}</ul></Card>
          </div>)}</Async>
        <p className="text-[11px] text-muted">Dashed borders and edges are AI-inferred. Solid ones are source-backed or human-validated.</p>
      </>)}
      {tab === "search" && (<>
        <input aria-label="Search passages" className={inputCls} placeholder="Search documents (keyword + semantic)…" value={q} onChange={(e) => setQ(e.target.value)} />
        {q.length > 2 && <Async q={results} empty={(d: any) => !d.results.length && <Empty title="No matching passages" />}>{(d: any) => (
          <div className="space-y-2">{d.results.map((r: any) => <Card key={r.passage_id} title={r.document_title} subtitle={`${JSON.stringify(r.location)} · RRF ${r.scores.rrf} (keyword ${r.scores.fts ?? "—"}, vector ${r.scores.vector ?? "—"}) · ${r.retrieval.semantic ? "semantic" : "lexical-hash"} embeddings${r.is_synthetic ? " · SYNTHETIC" : ""}`}>
            <p className="text-[13px]">{r.text}</p></Card>)}</div>)}</Async>}
      </>)}
      {tab === "evidence" && (<div className="space-y-4">
        <Card title="Open evidence conflicts" subtitle="Conflicting assertions are preserved and resolved explicitly, never silently replaced.">
          <Async q={conflicts} empty={(d) => !d.length && <div className="text-xs text-muted">No open conflicts.</div>}>{(d) => <Table dense rows={d} columns={[
            { key: "assertion_key", label: "Assertion" }, { key: "vals", label: "Conflicting values", render: (r) => r.evidence.map((e: any) => e.assertion_value ?? "—").join(" vs ") }, { key: "n", label: "Evidence", render: (r) => <EvidenceLinks ids={r.evidence.map((e: any) => e.id)} /> }, { key: "status", label: "Status", render: () => <Badge value="conflicting" /> }]} />}</Async>
        </Card>
        <Card title="Evidence registry"><Async q={evidence} empty={(d) => !d.length && <Empty title="No evidence yet" />}>{(d) => <Table dense rows={d} onRow={(r) => openEvidence(r.id)} columns={[
          { key: "source_name", label: "Source" }, { key: "assertion", label: "Assertion", render: (r) => <span className="line-clamp-2">{r.assertion ?? r.excerpt?.slice(0, 120)}</span> },
          { key: "c", label: "Class", render: (r) => <Badge value={r.classification} /> }, { key: "v", label: "Verification", render: (r) => <Badge value={r.verification_state} /> },
          { key: "cred", label: "Credibility", align: "right", render: (r) => r.source_credibility ?? "—" }, { key: "d", label: "Published", render: (r) => date(r.publication_date) }]} />}</Async></Card>
      </div>)}
      {tab === "context" && (<div className="space-y-3">
        <div className="flex gap-3"><Field label="Business unit"><select className={inputCls} value={ctxBu} onChange={(e) => setCtxBu(e.target.value)}><option value="">Whole account</option>{(bus.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Focus query"><input className={inputCls} value={ctxQ} onChange={(e) => setCtxQ(e.target.value)} placeholder="optional" /></Field></div>
        <Async q={ctx}>{(c: any) => (<Card title="Context envelope supplied to agents" subtitle={c.provenance_note}>
          <div className="mb-2 grid grid-cols-3 gap-2 text-xs lg:grid-cols-6">{["priorities", "problems", "signals", "passages", "capabilities", "validated_recommendations"].map((k) => (
            <div key={k} className="rounded bg-canvas p-2 text-center"><div className="num text-base font-semibold">{c[k]?.length ?? 0}</div><div className="text-muted">{label(k)}</div></div>))}</div>
          <pre className="max-h-[480px] overflow-auto rounded bg-canvas p-3 text-[11px]">{JSON.stringify(c, null, 2)}</pre></Card>)}</Async>
      </div>)}
      {tab === "ontology" && <Async q={onto}>{(o: any) => (<div className="grid gap-4 lg:grid-cols-2">
        <Card title="Entity classes"><Table dense rows={o.classes} rowKey={(r) => r.name} columns={[{ key: "name", label: "Class" }, { key: "description", label: "Description" }]} /></Card>
        <Card title="Relationship types"><Table dense rows={o.relationships} rowKey={(r, i) => `${r.edge_type}${i}`} columns={[{ key: "edge_type", label: "Edge", render: (r) => <span className="font-mono text-[11px]">{r.edge_type}</span> }, { key: "s", label: "Source → Target", render: (r) => `${r.source} → ${r.target}` }]} /></Card>
      </div>)}</Async>}
      <NodePanel node={node} onClose={() => setNode(undefined)} />
    </div>
  );
}
