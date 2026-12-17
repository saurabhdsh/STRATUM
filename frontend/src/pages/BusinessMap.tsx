import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useAcct } from "../components/AppContext";
import { GraphView } from "../components/GraphView";
import { Async, Badge, Button, Card, Empty, ErrorView, Field, PageHeader, Tabs, inputCls } from "../components/ui";
import { date, label } from "../lib/format";
import { NodePanel } from "./Knowledge";

const MAP_CLASSES = ["Customer", "BusinessUnit", "BusinessFunction", "CustomerExecutive", "StrategicPriority", "BusinessProblem", "BusinessTrigger", "Opportunity", "ExistingEngagement", "Capability"];

export function BusinessMap() {
  const { accountId, p } = useAcct();
  const qc = useQueryClient();
  const [tab, setTab] = useState("hierarchy");
  const [node, setNode] = useState<any>();
  const [filter, setFilter] = useState("");
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const kinds = ["priorities", "problems", "signals", "executives", "functions"] as const;
  const intel = Object.fromEntries(kinds.map((k) => [k, useQuery({ queryKey: [k, accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/intelligence/{kind}", { ...p, kind: k }) })]));
  const graph = useQuery({ queryKey: ["map-graph", accountId], enabled: tab === "graph", queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/graph", p) });
  const review = useMutation({ mutationFn: ({ id, status }: { id: string; status: string }) => api.patch("/api/v1/accounts/{account_id}/business-units/{bu_id}", { ...p, bu_id: id }, { review_status: status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["bus"] }) });
  const [newBu, setNewBu] = useState({ name: "", unit_type: "business_unit" });
  const add = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/business-units", p, newBu), onSuccess: () => { setNewBu({ name: "", unit_type: "business_unit" }); qc.invalidateQueries({ queryKey: ["bus"] }); } });
  const by = (k: string, buId: string | null) => (intel[k].data ?? []).filter((x: any) => (x.business_unit_id ?? null) === buId && (!filter || JSON.stringify(x).toLowerCase().includes(filter.toLowerCase())));
  const graphData = graph.data && { nodes: graph.data.nodes.filter((n: any) => MAP_CLASSES.includes(n.class)), edges: graph.data.edges };

  return (
    <div className="space-y-4">
      <PageHeader title="Customer Business Map" subtitle="BUs, functions, executives, priorities, problems and signals, each with classification and provenance." />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "hierarchy", label: "Business hierarchy" }, { id: "graph", label: "Knowledge graph" }]} />
      {tab === "hierarchy" ? (<>
        <div className="flex items-end gap-3"><Field label="Filter"><input className={inputCls} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Search priorities, problems…" /></Field></div>
        <Async q={bus} empty={(d) => !d.length && <Empty title="No business units yet">Add BUs below, import them from a workbook, or run the Business Mapping agent.</Empty>}>{(list) => (
          <div className="space-y-3">{[...list.filter((b) => b.review_status !== "rejected"), { id: null, name: "Account-wide (no BU)", unit_type: "account", classification: "", review_status: "" }].map((b: any) => {
            const counts = kinds.map((k) => [k, by(k, b.id)] as const);
            if (filter && counts.every(([, v]) => !v.length)) return null;
            return (
              <Card key={b.id ?? "none"} title={<span className="flex items-center gap-2">{b.name}<span className="text-[11px] font-normal text-muted">{label(b.unit_type)}</span>{b.classification && <Badge value={b.classification} />}{b.review_status && <Badge value={b.review_status} />}</span>}
                subtitle={b.aliases?.length ? `Aliases: ${b.aliases.join(", ")}` : undefined}
                actions={b.review_status === "needs_review" && <><Button size="sm" onClick={() => review.mutate({ id: b.id, status: "approved" })}>Approve mapping</Button><Button size="sm" variant="danger" onClick={() => review.mutate({ id: b.id, status: "rejected" })}>Reject</Button></>}>
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">{counts.map(([k, items]) => (
                  <div key={k}><div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted">{label(k)} ({items.length})</div>
                    {items.length === 0 ? <div className="text-xs text-muted/70">None recorded</div> : <ul className="space-y-1.5 text-[12px]">{items.slice(0, 8).map((x: any) => (
                      <li key={x.id}><div>{x.title ?? x.full_name ?? x.name}{x.full_name && x.title ? <span className="text-muted"> · {x.title}</span> : null}</div>
                        <div className="flex items-center gap-1 text-[10px] text-muted"><Badge value={x.classification} />{x.signal_date && date(x.signal_date)}{x.evidence_count !== undefined && ` · ${x.evidence_count} evidence`}</div></li>))}</ul>}
                  </div>))}</div>
              </Card>);
          })}</div>)}</Async>
        {review.error ? <ErrorView error={review.error} /> : null}
        <Card title="Add business unit or function">
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
            <Field label="Name"><input className={inputCls} required value={newBu.name} onChange={(e) => setNewBu({ ...newBu, name: e.target.value })} /></Field>
            <Field label="Type"><select className={inputCls} value={newBu.unit_type} onChange={(e) => setNewBu({ ...newBu, unit_type: e.target.value })}>{["business_unit", "horizontal_function", "segment", "subsidiary"].map((t) => <option key={t} value={t}>{label(t)}</option>)}</select></Field>
            <Button type="submit" variant="primary" disabled={add.isPending}>Add</Button>
            {add.error ? <span className="text-xs text-absent">{(add.error as Error).message}</span> : null}
          </form>
        </Card>
      </>) : (
        <Async q={graph} empty={(d: any) => !d.nodes.length && <Empty title="Graph is empty">Sync the graph in Knowledge Explorer.</Empty>}>{() => <GraphView data={graphData} onSelect={setNode} height={620} />}</Async>
      )}
      <NodePanel node={node} onClose={() => setNode(undefined)} />
    </div>
  );
}
