import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { Async, Badge, Button, Card, Drawer, ErrorView, Notice, PageHeader, Table, cx, inputCls } from "../components/ui";
import { byCurrency, label, money, num } from "../lib/format";

const MEASURES = [
  { id: "qualified", label: "Qualified pipeline (CRM)" },
  { id: "unqualified", label: "Unqualified pipeline (CRM)" },
  { id: "presence", label: "Verified presence" },
  { id: "revenue", label: "Existing revenue" },
  { id: "whitespace", label: "Whitespace & hypotheses" },
  { id: "priority", label: "Commercial priority (max)" },
  { id: "rtw", label: "Right to win (max)" },
  { id: "confidence", label: "Evidence confidence (max)" },
];
const NONE = "__none__";

type CellInfo = { display: string; tone: string; sortVal: number; legend: string };

export function Heatmap() {
  const { asOf, can } = useApp();
  const { accountId, p } = useAcct();
  const [measure, setMeasure] = useState("qualified");
  const [currency, setCurrency] = useState<string>();
  const [cell, setCell] = useState<{ bu: string; pr: string }>();
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => api.get<any[]>("/api/v1/catalog/practices") });
  const matrix = useQuery({ queryKey: ["matrix", accountId, asOf], queryFn: () => api.get("/api/v1/accounts/{account_id}/pipeline/matrix", p, { as_of: asOf }), retry: false });
  const coverage = useQuery({ queryKey: ["coverage", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/presence/coverage", p) });
  const hyps = useQuery({ queryKey: ["hyps-all", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses", p, { limit: 500 }) });

  const currencies = useMemo(() => {
    const s = new Set<string>();
    (matrix.data?.cells ?? []).forEach((c: any) => ["qualified", "unqualified"].forEach((k) => Object.keys(c[k].amount_by_currency).forEach((x) => s.add(x))));
    return [...s].sort();
  }, [matrix.data]);
  const cur = currency ?? currencies[0];

  const lookup = useMemo(() => {
    const m: Record<string, { pipe?: any; pres?: any; hyps: any[] }> = {};
    const k = (b: string | null, pr: string | null) => `${b ?? NONE}|${pr ?? NONE}`;
    (matrix.data?.cells ?? []).forEach((c: any) => ((m[k(c.business_unit_id, c.practice_id)] ??= { hyps: [] }).pipe = c));
    (coverage.data?.cells ?? []).forEach((c: any) => ((m[k(c.business_unit_id, c.practice_id)] ??= { hyps: [] }).pres = c));
    (hyps.data?.items ?? []).forEach((h: any) => (m[k(h.business_unit?.id, h.practice?.id)] ??= { hyps: [] }).hyps.push(h));
    return m;
  }, [matrix.data, coverage.data, hyps.data]);

  if (bus.isLoading || practices.isLoading) return <div className="text-sm text-muted">Loading…</div>;
  if (bus.error) return <ErrorView error={bus.error} />;
  const rows = [...(bus.data ?? []).filter((b) => b.review_status !== "rejected"), { id: NONE, name: "Unmapped BU" }];
  const cols = [...(practices.data ?? []), { id: NONE, name: "Unmapped practice" }];
  const financialWithheld = (matrix.error as any)?.status === 403;

  const info = (bu: string, pr: string): CellInfo => {
    const c = lookup[`${bu}|${pr}`];
    const blank: CellInfo = { display: "", tone: "", sortVal: -1, legend: "" };
    switch (measure) {
      case "qualified": case "unqualified": {
        if (financialWithheld) return { ...blank, display: "withheld", tone: "hatch text-muted", legend: "withheld" };
        const b = c?.pipe?.[measure];
        if (!b || b.opportunity_count === 0) return { display: "No CRM", tone: "bg-canvas text-muted", sortVal: -1, legend: "no CRM records" };
        const amt = Number(b.amount_by_currency[cur] ?? 0);
        return { display: `${money(amt)} · ${b.opportunity_count}`, sortVal: amt, legend: "CRM", tone: measure === "qualified" ? "bg-verified-soft" : "bg-whitespace-soft" };
      }
      case "presence": case "revenue": {
        const st = c?.pres?.state ?? "unknown";
        if (measure === "revenue") {
          const r = c?.pres?.recent_revenue ?? {};
          if (!Object.keys(r).length) return { display: "unknown", tone: "hatch text-muted", sortVal: -1, legend: "unknown" };
          return { display: byCurrency(r), tone: "bg-verified-soft", sortVal: Number(Object.values(r)[0]), legend: "actual" };
        }
        const tone = { confirmed_presence: "bg-verified-soft text-verified", verified_absent: "bg-absent-soft text-absent", limited_presence: "bg-whitespace-soft text-whitespace" }[st as string] ?? "hatch text-muted";
        return { display: label(st), tone, sortVal: st === "confirmed_presence" ? 2 : st === "unknown" ? 0 : 1, legend: st };
      }
      case "whitespace": {
        const hs = c?.hyps ?? [];
        if (!hs.length) return { display: "None", tone: "bg-canvas text-muted", sortVal: -1, legend: "none identified" };
        const validated = hs.filter((h) => ["account_leader_review", "pursuit_approved", "customer_validated"].includes(h.lifecycle_state)).length;
        const unk = hs.filter((h) => h.whitespace_class === "unknown_coverage").length;
        return { display: `${hs.length} hyp${validated ? ` · ${validated} validated` : ""}${unk ? ` · ${unk} unknown cov.` : ""}`, sortVal: hs.length,
          tone: validated ? "bg-whitespace-soft text-whitespace" : "bg-hypothesis-soft text-hypothesis", legend: validated ? "validated whitespace" : "AI hypothesis" };
      }
      default: {
        const key = { priority: "effective_priority", rtw: "right_to_win", confidence: "evidence_confidence" }[measure]!;
        const vals = (c?.hyps ?? []).map((h) => h.score?.[key]).filter((v: any) => v !== null && v !== undefined);
        if (!vals.length) return c?.hyps.length ? { display: "not scored", tone: "hatch text-muted", sortVal: -1, legend: "incomplete" } : { display: "—", tone: "bg-canvas text-muted", sortVal: -1, legend: "none" };
        const v = Math.max(...vals);
        return { display: num(v, 0), sortVal: v, legend: "score", tone: v >= 60 ? "bg-accent text-white" : v >= 40 ? "bg-accent/60 text-white" : "bg-accent-soft text-accent" };
      }
    }
  };

  const exportXlsx = () => api.download("/api/v1/accounts/{account_id}/pipeline/export.csv", p, "pipeline-matrix.csv", { as_of: asOf });
  return (
    <div className="space-y-4">
      <PageHeader title="BU × Service Practice Opportunity Heatmap" subtitle="Rows: business units and functions. Columns: service practices. Click a cell for records, context and evidence."
        actions={can("export") && <Button onClick={exportXlsx}>Export pipeline (CSV)</Button>} />
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-xs text-muted">Measure <select aria-label="Measure" className={cx(inputCls, "ml-1 w-60")} value={measure} onChange={(e) => setMeasure(e.target.value)}>
          {MEASURES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
        {["qualified", "unqualified"].includes(measure) && currencies.length > 1 && (
          <label className="text-xs text-muted">Currency <select className={cx(inputCls, "ml-1 w-24")} value={cur} onChange={(e) => setCurrency(e.target.value)}>
            {currencies.map((c) => <option key={c}>{c}</option>)}</select></label>)}
        <Legend measure={measure} />
      </div>
      {["qualified", "unqualified"].includes(measure) && <Notice>Non-additive: an opportunity mapped to several practices appears in each cell. Row and column totals are recomputed over distinct opportunities ({matrix.data?.additivity ? "deterministic backend query" : "—"}). Cells show amount · distinct opportunity count{cur ? ` in ${cur}` : ""}.</Notice>}
      {["qualified", "unqualified"].includes(measure) && !matrix.isLoading && !(matrix.data?.cells ?? []).length && (
        <Notice tone="warn">No committed CRM snapshot is loaded, so pipeline cells stay empty. Upload a workbook in <Link className="underline" to="/data-studio">Data Studio</Link>, then Preview and Commit. Profiling a file does not fill this heatmap. A blank cell is not whitespace.</Notice>
      )}
      {measure === "presence" && !coverage.data?.data_availability?.engagements && !coverage.data?.data_availability?.revenue && <Notice tone="warn">No presence data has been supplied. Every cell is unknown coverage. Upload revenue or engagements in <Link className="underline" to="/data-studio">Data Studio</Link> and commit them. A blank or unknown cell is not whitespace.</Notice>}
      {measure === "revenue" && !coverage.data?.data_availability?.revenue && <Notice tone="warn">TCS revenue is unknown, not zero. Upload a revenue workbook in <Link className="underline" to="/data-studio">Data Studio</Link> and commit it.</Notice>}
      {measure === "whitespace" && !(hyps.data?.items ?? []).length && <Notice tone="warn">No whitespace hypotheses are on this account yet. Run discovery after customer priorities and signals are recorded. A blank CRM cell alone is not whitespace.</Notice>}
      {["priority", "rtw", "confidence"].includes(measure) && (hyps.data?.items ?? []).length > 0 && (hyps.data?.items ?? []).every((h: any) => h.score?.[({ priority: "effective_priority", rtw: "right_to_win", confidence: "evidence_confidence" } as any)[measure]] == null) && (
        <Notice tone="warn">Hypotheses exist but are not scored yet. Recompute scores from Whitespace Discovery. Missing scores stay incomplete; they are not zero.</Notice>
      )}
      <Card>
        <div className="overflow-x-auto">
          <table className="border-collapse text-xs" aria-label="BU by practice matrix">
            <thead><tr><th className="sticky left-0 bg-panel px-2 py-1 text-left font-medium text-muted">BU / Function</th>
              {cols.map((c) => <th key={c.id} scope="col" className="max-w-28 px-1 py-1 text-left align-bottom font-medium text-muted"><div className="w-28 leading-tight">{c.name}</div></th>)}
              {["qualified", "unqualified"].includes(measure) && <th className="px-2 font-medium text-muted">Row total (distinct)</th>}</tr></thead>
            <tbody>{rows.map((b) => (
              <tr key={b.id} className="border-t border-line/60">
                <th scope="row" className="sticky left-0 bg-panel px-2 py-1 text-left font-medium whitespace-nowrap">{b.name}{b.review_status === "needs_review" && <span className="ml-1"><Badge value="needs_review" /></span>}</th>
                {cols.map((c) => { const i = info(b.id, c.id); return (
                  <td key={c.id} className="p-0.5"><button onClick={() => setCell({ bu: b.id, pr: c.id })} aria-label={`${b.name} × ${c.name}: ${i.display || "no data"}`}
                    className={cx("num h-10 w-28 rounded px-1 text-[11px] leading-tight hover:ring-2 hover:ring-accent", i.tone || "bg-canvas text-muted")}>{i.display || "—"}</button></td>); })}
                {["qualified", "unqualified"].includes(measure) && <td className="num px-2 whitespace-nowrap">{(() => { const t = matrix.data?.row_totals?.[b.id]?.[measure]; return t ? `${money(t.amount_by_currency[cur] ?? 0)} · ${t.opportunity_count}` : "—"; })()}</td>}
              </tr>))}</tbody>
          </table>
        </div>
      </Card>
      <CellDrawer cell={cell} onClose={() => setCell(undefined)} data={cell ? lookup[`${cell.bu}|${cell.pr}`] : undefined}
        bu={rows.find((r) => r.id === cell?.bu)} pr={cols.find((c) => c.id === cell?.pr)} accountId={accountId} />
    </div>
  );
}

function Legend({ measure }: { measure: string }) {
  const items = ["qualified", "unqualified"].includes(measure)
    ? [["bg-verified-soft", "CRM qualified"], ["bg-whitespace-soft", "CRM unqualified"], ["bg-canvas", "No CRM records (not whitespace)"]]
    : measure === "presence" || measure === "revenue" ? [["bg-verified-soft", "Confirmed presence / actual"], ["bg-absent-soft", "Verified zero / absent"], ["bg-whitespace-soft", "Limited"], ["hatch", "Unknown coverage"]]
    : measure === "whitespace" ? [["bg-whitespace-soft", "Leader-validated whitespace"], ["bg-hypothesis-soft", "AI hypothesis (unvalidated)"], ["bg-canvas", "None identified"]]
    : [["bg-accent", "≥ 60"], ["bg-accent/60", "40–59"], ["bg-accent-soft", "< 40"], ["hatch", "Not scored"]];
  return <div className="flex flex-wrap gap-3 text-[11px] text-muted" aria-label="Legend">{items.map(([c, l]) => <span key={l} className="flex items-center gap-1"><span className={cx("inline-block h-3 w-4 rounded border border-line", c)} />{l}</span>)}</div>;
}

function CellDrawer({ cell, onClose, data, bu, pr, accountId }: { cell?: { bu: string; pr: string }; onClose: () => void; data?: any; bu?: any; pr?: any; accountId: string }) {
  const nav = useNavigate();
  const { asOf } = useApp();
  const qc = useQueryClient();
  const p = { account_id: accountId };
  const opps = useQuery({ queryKey: ["cell-opps", accountId, cell, asOf], enabled: !!cell, retry: false,
    queryFn: () => api.get("/api/v1/accounts/{account_id}/pipeline/opportunities", p, { business_unit_id: cell!.bu, practice_id: cell!.pr, as_of: asOf, limit: 200 }) });
  const ctx = useQuery({ queryKey: ["ctx", accountId, cell?.bu], enabled: !!cell && cell.bu !== NONE,
    queryFn: () => api.get("/api/v1/accounts/{account_id}/knowledge/context", p, { business_unit_id: cell!.bu }) });
  const validate = useMutation({ mutationFn: (value: string) => api.post("/api/v1/accounts/{account_id}/presence/validate", p, { business_unit_id: cell!.bu, practice_id: cell!.pr, value }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["coverage"] }) });
  if (!cell) return null;
  const pres = data?.pres;
  return (
    <Drawer open wide onClose={onClose} title={`${bu?.name ?? "—"} × ${pr?.name ?? "—"}`}>
      <div className="grid grid-cols-3 gap-3 text-[13px]">
        <div className="rounded border border-line p-3"><div className="text-[11px] text-muted">Qualified (CRM)</div><div className="num font-semibold">{byCurrency(data?.pipe?.qualified.amount_by_currency)}</div><div className="text-[11px] text-muted">{data?.pipe?.qualified.opportunity_count ?? 0} opps</div></div>
        <div className="rounded border border-line p-3"><div className="text-[11px] text-muted">Unqualified (CRM)</div><div className="num font-semibold">{byCurrency(data?.pipe?.unqualified.amount_by_currency)}</div><div className="text-[11px] text-muted">{data?.pipe?.unqualified.opportunity_count ?? 0} opps</div></div>
        <div className="rounded border border-line p-3"><div className="text-[11px] text-muted">TCS presence</div><Badge value={pres?.state ?? "unknown"} />
          <div className="mt-1 text-[11px] text-muted">{pres?.engagements?.length ?? 0} engagements</div></div>
      </div>
      {(data?.pipe?.low_confidence_mappings > 0 || data?.pipe?.needs_review > 0) && <Notice tone="warn">{data.pipe.low_confidence_mappings} low-confidence BU mappings, {data.pipe.needs_review} practice mappings awaiting review (Data Studio).</Notice>}
      {cell.bu !== NONE && cell.pr !== NONE && (
        <div className="flex items-center gap-2 text-xs"><span className="text-muted">Leader presence validation:</span>
          <Button size="sm" onClick={() => validate.mutate("present")}>Confirm presence</Button>
          <Button size="sm" onClick={() => validate.mutate("absent")}>Confirm verified absence</Button>
          {validate.error ? <span className="text-absent">{(validate.error as Error).message}</span> : validate.isSuccess ? <span className="text-verified">Recorded with evidence</span> : null}</div>)}
      <Card title="CRM records in this cell">
        <Async q={opps} empty={(d: any) => !d.items?.length && <div className="text-xs text-muted">No CRM records. This alone does not establish whitespace.</div>}>
          {(d: any) => <Table dense rows={d.items} rowKey={(r) => r.opportunity_id} columns={[
            { key: "crm_id", label: "CRM ID", render: (r) => <span className="font-mono text-[11px]">{r.crm_id}</span> },
            { key: "name", label: "Name" }, { key: "stage", label: "Stage", render: (r) => r.raw_stage ?? r.normalized_stage },
            { key: "q", label: "Qual.", render: (r) => <Badge value={r.qualification_state} /> },
            { key: "amt", label: "Amount", align: "right", render: (r) => money(r.amount, r.currency) },
            { key: "alloc", label: "Practice mapping / allocation", render: (r) => r.practices.map((m: any) => `${m.practice ?? m.raw ?? "unmapped"}${m.allocated_amount ? ` ${money(m.allocated_amount, r.currency)}` : ` (${label(m.allocation_method)})`}`).join("; ") || "unmapped" }]} />}
        </Async>
      </Card>
      <Card title="Opportunity hypotheses & whitespace">
        {!data?.hyps?.length ? <div className="text-xs text-muted">None identified for this cell.</div> :
          <Table dense rows={data.hyps} onRow={(r) => nav(`/opportunities/${r.id}`)} columns={[
            { key: "code", label: "ID", render: (r) => <span className="font-mono text-[11px]">{r.code}</span> }, { key: "title", label: "Hypothesis" },
            { key: "c", label: "Class", render: (r) => <Badge value={r.whitespace_class} /> }, { key: "s", label: "State", render: (r) => <Badge value={r.lifecycle_state} /> },
            { key: "e", label: "Priority", align: "right", render: (r) => num(r.score?.effective_priority, 1) }]} />}
      </Card>
      {cell.bu !== NONE && <Card title="BU context (priorities, problems, signals)"><Async q={ctx}>{(c: any) => (
        <div className="space-y-2 text-[13px]">
          {c.priorities?.slice(0, 6).map((x: any) => <div key={x.id} className="flex justify-between gap-2"><span>Priority: {x.title}</span><Badge value={x.classification} /></div>)}
          {c.problems?.slice(0, 6).map((x: any) => <div key={x.id} className="flex justify-between gap-2"><span>Problem: {x.title}</span><Badge value={x.classification} /></div>)}
          {c.signals?.slice(0, 6).map((x: any) => <div key={x.id} className="flex justify-between gap-2"><span>Signal: {x.title}</span><Badge value={x.classification} /></div>)}
          {c.passages?.length > 0 && <div className="text-xs text-muted">{c.passages.length} relevant source passages retrieved (see Knowledge Explorer → Context envelope).</div>}
          {!c.priorities?.length && !c.problems?.length && <div className="text-xs text-muted">No customer context recorded for this BU.</div>}
        </div>)}</Async></Card>}
    </Drawer>
  );
}
