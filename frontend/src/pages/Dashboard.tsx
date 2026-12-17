import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { EChart } from "../components/Chart";
import { CpReadiness } from "../components/CpReadiness";
import { Async, Badge, Card, Empty, Kpi, Notice, PageHeader, Table } from "../components/ui";
import { byCurrency, date, label, num } from "../lib/format";

export function Dashboard() {
  const { account, asOf } = useApp();
  const { accountId, p } = useAcct();
  const nav = useNavigate();
  const kpis = useQuery({ queryKey: ["kpis", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/reports/kpis", p) });
  const summary = useQuery({ queryKey: ["pipeline-summary", accountId, asOf], queryFn: () => api.get("/api/v1/accounts/{account_id}/pipeline/summary", p, { as_of: asOf }) });
  const top = useQuery({ queryKey: ["hyp-top", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses", p, { sort: "priority", limit: 6 }) });
  const priorities = useQuery({ queryKey: ["priorities", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/intelligence/{kind}", { ...p, kind: "priorities" }) });
  const signals = useQuery({ queryKey: ["signals", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/intelligence/{kind}", { ...p, kind: "signals" }) });
  const presence = useQuery({ queryKey: ["coverage", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/presence/coverage", p) });
  const revenue = useQuery({ queryKey: ["revenue", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/presence/revenue", p), retry: false });
  const snaps = useQuery({ queryKey: ["snapshots", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/pipeline/snapshots", p) });
  const dates = Array.from(new Set((snaps.data ?? []).map((s) => s.snapshot_date))).sort();
  const movement = useQuery({ queryKey: ["movement", accountId, dates.join()], enabled: dates.length >= 2,
    queryFn: () => api.get("/api/v1/accounts/{account_id}/pipeline/movement", p, { from_date: dates[dates.length - 2], to_date: dates[dates.length - 1] }) });
  const actions = useQuery({ queryKey: ["plans", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/plans", p) });

  const s = summary.data;
  const k = kpis.data;
  return (
    <div className="space-y-4">
      <PageHeader title={account?.name ?? "Executive Account Intelligence"} subtitle="Verified CRM pipeline and AI opportunity hypotheses are shown separately and never combined." />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi tone="verified" label="Qualified pipeline (CRM)" onClick={() => nav("/heatmap")}
          value={s?.withheld ? "Withheld" : s?.has_data ? byCurrency(s.qualified.amount_by_currency) : "No CRM data"}
          note={s?.has_data ? `${s.qualified.opportunity_count} distinct opportunities` : "Upload a CRM export in Data Studio"} />
        <Kpi tone="verified" label="Unqualified pipeline (CRM)" onClick={() => nav("/heatmap")}
          value={s?.has_data ? byCurrency(s.unqualified.amount_by_currency) : "—"}
          note={s?.has_data ? `${s.unqualified.opportunity_count} opportunities · ${Object.values(s.unqualified.excluded ?? {}).reduce((a: number, b: any) => a + b, 0)} without usable amount` : undefined} />
        <Kpi tone="unknown" label="Verified TCS revenue" onClick={() => nav("/presence")}
          value={revenue.data?.status === "actual" ? byCurrency(revenue.data.amount_by_currency) : revenue.error ? "Withheld" : "Unknown"}
          note={revenue.data?.status === "unknown" ? "Not supplied — unknown, not zero" : undefined} />
        <Kpi tone="hypothesis" label="AI hypotheses (not pipeline)" onClick={() => nav("/whitespace")}
          value={k ? k.hypotheses.total : "—"} note={k ? `${k.validated_whitespace.count} leader-validated · ${k.approved_pursuits} approved pursuits` : undefined} />
      </div>

      <CpReadiness />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Top pursuit candidates" subtitle="Ranked by effective pursuit priority (explainable; not a win probability)">
          <Async q={top} empty={(d: any) => !d.items.length && <Empty title="No hypotheses yet">Add evidence-backed priorities, problems and signals, then run whitespace discovery.</Empty>}>
            {(d: any) => <Table rows={d.items} onRow={(r) => nav(`/opportunities/${r.id}`)} columns={[
              { key: "code", label: "ID", render: (r) => <span className="font-mono text-xs whitespace-nowrap">{r.code}</span> },
              { key: "title", label: "Opportunity hypothesis" },
              { key: "bu", label: "BU", render: (r) => r.business_unit?.name ?? "—" },
              { key: "cls", label: "Class", render: (r) => <Badge value={r.whitespace_class} /> },
              { key: "epp", label: "Priority", align: "right", render: (r) => num(r.score?.effective_priority, 1) },
              { key: "conf", label: "Confidence", align: "right", render: (r) => num(r.score?.evidence_confidence, 0) },
              { key: "state", label: "State", render: (r) => <Badge value={r.lifecycle_state} /> },
            ]} />}
          </Async>
        </Card>
        <Card title="Conversion performance" subtitle="Hypothesis → pursuit → CRM → qualification">
          <Async q={kpis}>{(k: any) => (
            <dl className="space-y-2 text-[13px]">
              {Object.entries(k.conversion).map(([key, v]: any) => (
                <div key={key} className="flex justify-between"><dt className="text-muted">{label(key)}</dt>
                  <dd className="num">{v.numerator}/{v.denominator}{v.value !== null ? ` (${(v.value * 100).toFixed(0)}%)` : ""}</dd></div>))}
              <div className="flex justify-between"><dt className="text-muted">Avg qualification cycle</dt><dd className="num">{k.avg_qualification_cycle_days.value ?? "—"} days</dd></div>
              <div className="flex justify-between"><dt className="text-muted">Evidence coverage</dt><dd className="num">{k.evidence_coverage.numerator}/{k.evidence_coverage.denominator}</dd></div>
              <div className="flex justify-between"><dt className="text-muted">Open data-quality issues</dt><dd className="num">{k.data_quality.open_issues}</dd></div>
              <p className="pt-1 text-[11px] text-muted">{k.pipeline_linked_to_ai_supported_pursuits.attribution}</p>
            </dl>)}
          </Async>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Customer priorities">
          <Async q={priorities} empty={(d) => !d.length && <Empty title="No priorities recorded">Run customer research or add priorities with evidence.</Empty>}>
            {(d) => <ul className="space-y-2 text-[13px]">{d.slice(0, 8).map((x: any) => (
              <li key={x.id} className="flex items-start justify-between gap-2"><span>{x.title}</span><Badge value={x.classification} /></li>))}</ul>}
          </Async>
        </Card>
        <Card title="Priority signals">
          <Async q={signals} empty={(d) => !d.length && <Empty title="No signals recorded" />}>
            {(d) => <ul className="space-y-2 text-[13px]">{[...d].sort((a, b) => (b.signal_date ?? "").localeCompare(a.signal_date ?? "")).slice(0, 8).map((x: any) => (
              <li key={x.id}><div className="flex justify-between gap-2"><span>{x.title}</span><Badge value={x.impact ?? "unclassified"} /></div>
                <div className="text-[11px] text-muted">{date(x.signal_date)} · {label(x.signal_type)} · {label(x.classification)}</div></li>))}</ul>}
          </Async>
        </Card>
        <Card title="BU coverage (verified presence)">
          <Async q={presence}>{(c: any) => {
            const states: Record<string, number> = {};
            c.cells.forEach((x: any) => { states[x.state] = (states[x.state] ?? 0) + 1; });
            return (<div className="space-y-2 text-[13px]">
              {Object.keys(states).length === 0 ? <Notice tone="warn">No presence data recorded. All BU × practice cells are unknown coverage.</Notice> :
                Object.entries(states).map(([st, n]) => <div key={st} className="flex justify-between"><Badge value={st} /><span className="num">{n} cells</span></div>)}
              <p className="text-[11px] text-muted">Cells without data are unknown, not absent.</p></div>);
          }}</Async>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Pipeline movement" subtitle={dates.length >= 2 ? `${date(dates[dates.length - 2])} → ${date(dates[dates.length - 1])}` : undefined}>
          {dates.length < 2 ? <Empty title="Movement needs two CRM snapshots">Commit a later CRM export to compare.</Empty> :
            <Async q={movement}>{(m: any) => (<div className="space-y-2">
              <EChart height={180} ariaLabel="Pipeline change counts" option={{ xAxis: { type: "category", data: Object.keys(m.counts) }, yAxis: { type: "value" },
                series: [{ type: "bar", data: Object.values(m.counts), barMaxWidth: 32 }] }} />
              <div className="text-xs text-muted">Qualified delta: {byCurrency(m.delta.qualified)} · Unqualified delta: {byCurrency(m.delta.unqualified)}</div></div>)}</Async>}
        </Card>
        <Card title="Recommended executive actions">
          <Async q={actions} empty={(d) => !d.length && <Empty title="No pursuit plans yet">Open a prioritized hypothesis and generate a 30-45-60 plan.</Empty>}>
            {(d) => <ul className="space-y-2 text-[13px]">{d.slice(0, 6).map((pl: any) => (
              <li key={pl.plan_id} className="flex items-center justify-between gap-2">
                <button className="text-left hover:underline" onClick={() => nav(`/opportunities/${pl.hypothesis.id}`)}>{pl.hypothesis.code} · {pl.hypothesis.title}</button>
                <span className="num text-xs text-muted">{pl.progress_pct}% · {Object.values(pl.phases).reduce((a: number, x: any) => a + x.blocked, 0)} blocked</span></li>))}</ul>}
          </Async>
        </Card>
      </div>
    </div>
  );
}
