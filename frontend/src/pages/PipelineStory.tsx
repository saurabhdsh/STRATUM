import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { CpReadiness } from "../components/CpReadiness";
import { EChart } from "../components/Chart";
import { Async, Badge, Button, Card, Empty, Kpi, Notice, PageHeader, Table, Tabs } from "../components/ui";
import { byCurrency, label, money } from "../lib/format";

const TABS = [
  { id: "inputs", label: "Inputs" },
  { id: "s1", label: "1 · Business map" },
  { id: "s2", label: "2 · Presence & spend" },
  { id: "s3", label: "3 · Heatmap & pipeline" },
  { id: "s4", label: "4 · Whitespace & plays" },
  { id: "s5", label: "5 · 30-45-60" },
  { id: "lq", label: "Leadership questions" },
];

const AGENDA: Record<string, string> = {
  Grow: "bg-verified-soft text-verified",
  Comply: "bg-hypothesis-soft text-hypothesis",
  "Optimize cost": "bg-whitespace-soft text-whitespace",
  Transform: "bg-accent-soft text-accent",
  "Divest / separate": "bg-unknown-soft text-unknown",
  "To validate": "bg-unknown-soft text-unknown",
};

function usd(bucket?: { amount_by_currency?: Record<string, string> }) {
  return byCurrency(bucket?.amount_by_currency);
}

export function PipelineStory() {
  const { account, can } = useApp();
  const { accountId, p, ready } = useAcct();
  const [tab, setTab] = useState("inputs");
  const nav = useNavigate();
  const qc = useQueryClient();
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: () => api.get<any[]>("/api/v1/accounts") });
  const humana = accounts.data?.find((a) => a.name.toLowerCase() === "humana");
  const ws = useQuery({
    queryKey: ["whitespace-pipeline", accountId],
    enabled: ready,
    queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/reports/whitespace-pipeline", p),
  });
  const seed = useMutation({
    mutationFn: () => api.post<any>("/api/v1/pilot/humana", {}, {}),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["accounts"] });
      localStorage.setItem("stratum.account", r.account_id);
      location.assign("/whitespace-pipeline");
    },
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Whitespace → Pipeline"
        subtitle={`${account?.name ?? "Account"} · five-stage operating workspace. CRM pipeline, illustrative inputs and AI hypotheses stay separate.`}
        actions={
          can("accounts:create") && (
            <Button variant="primary" disabled={seed.isPending} onClick={() => seed.mutate()}>
              {humana ? "Refresh Humana pilot" : "Create Humana platform"}
            </Button>
          )
        }
      />
      {seed.error ? <Notice tone="warn">{(seed.error as Error).message}</Notice> : null}
      {!humana && (
        <Notice>Humana is the reference pilot. Create it to load the payer taxonomy, labelled research agendas and the CP/PMO input contract. CRM rows are not invented.</Notice>
      )}
      {humana && accountId !== humana.id && (
        <Notice>
          Humana is available in the account selector. This workspace follows the selected account and stays account-generic.
        </Notice>
      )}
      <Async q={ws}>
        {(d) => (
          <>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
              {d.inputs.framework.map((s: any) => (
                <button key={s.step} onClick={() => setTab(`s${s.step}`)} className="rounded-lg border border-line bg-panel px-3 py-2 text-left hover:bg-canvas">
                  <div className="text-[11px] font-medium text-accent">Stage {s.step}</div>
                  <div className="text-[13px] font-semibold">{s.title}</div>
                  <div className="mt-0.5 text-[11px] text-muted">{s.detail}</div>
                </button>
              ))}
            </div>
            <p className="text-xs text-muted">{d.inputs.then}</p>
            <Tabs value={tab} onChange={setTab} tabs={TABS} />
            {tab === "inputs" && <Inputs d={d} nav={nav} />}
            {tab === "s1" && <Stage1 d={d} />}
            {tab === "s2" && <Stage2 d={d} />}
            {tab === "s3" && <Stage3 d={d} />}
            {tab === "s4" && <Stage4 d={d} nav={nav} />}
            {tab === "s5" && <Stage5 d={d} />}
            {tab === "lq" && <Questions d={d} />}
            <p className="text-[11px] text-muted">{(d.sources ?? []).join(" · ")}</p>
          </>
        )}
      </Async>
    </div>
  );
}

function Inputs({ d, nav }: { d: any; nav: (p: string) => void }) {
  const live = d.stage3_pipeline.summary;
  const base = d.inputs.crm_baseline;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        {d.inputs.ownership.map((o: any) => (
          <Card key={o.source} title={o.source} subtitle={o.mode}><p className="text-[13px] text-muted">{o.items}</p></Card>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi tone="verified" label="Live qualified pipeline" value={live?.has_data ? usd(live.qualified) : "CRM not loaded"}
          note={live?.has_data ? `${live.qualified.opportunity_count} opportunities` : "Upload QP Dashboard"} onClick={() => nav("/data-studio")} />
        <Kpi tone="verified" label="Live unqualified pipeline" value={live?.has_data ? usd(live.unqualified) : "—"} />
        <Kpi tone="unknown" label="Reported baseline QP" value={base ? `USD ${base.metrics.qualified_pipeline}M` : "—"}
          note={base ? `${base.classification} · ${base.snapshot_date}` : "No Humana baseline on this account"} />
        <Kpi tone="unknown" label="Opportunity × SP records" value={live?.has_data ? live.opportunity_practice_records : (base ? `${base.metrics.opportunity_practice_records} reported` : "—")}
          note="Mapping records, not distinct opportunities" />
      </div>
      {base && !live?.has_data && (
        <Notice tone="warn">
          Baseline {base.metrics.qualified_pipeline}M QP / {base.metrics.unqualified_pipeline}M UQP / {base.metrics.opportunity_practice_records} practice lines / {base.metrics.low_confidence_bu_mappings} low-confidence BU mappings is a labelled reconciliation fixture. Upload the workbook to compute live totals. Existing TCS revenue remains unknown.
        </Notice>
      )}
      {d.inputs.mapping_confidence && !d.inputs.mapping_confidence.withheld && live?.has_data && (
        <Notice>BU mapping confidence: {d.inputs.mapping_confidence.high} high · {d.inputs.mapping_confidence.medium} medium · {d.inputs.mapping_confidence.low} low. CP corrects only what is wrong.</Notice>
      )}
      <CpReadiness />
    </div>
  );
}

function Stage1({ d }: { d: any }) {
  const lines = d.stage1_business_map.rows.filter((r: any) => r.unit_type === "business_unit");
  const horiz = d.stage1_business_map.rows.filter((r: any) => r.unit_type !== "business_unit");
  const Col = ({ title, rows }: { title: string; rows: any[] }) => (
    <Card title={title}>
      <Table dense rows={rows} columns={[
        { key: "name", label: "Unit" },
        { key: "agenda", label: "Agenda", render: (r) => r.agenda ? <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${AGENDA[r.agenda] ?? "bg-unknown-soft text-unknown"}`}>{r.agenda}</span> : "—" },
        { key: "evidence", label: "Evidence / agenda note" },
        { key: "classification", label: "Class", render: (r) => <Badge value={r.classification} /> },
      ]} />
    </Card>
  );
  return (
    <div className="space-y-3">
      <PageHeader title={d.stage1_business_map.title} subtitle={d.stage1_business_map.subtitle} />
      {d.stage1_business_map.rows.length === 0 ? <Empty title="No business units yet">Apply the payer taxonomy or add BUs on the Customer Business Map.</Empty> : (
        <div className="grid gap-4 lg:grid-cols-2"><Col title="Business lines" rows={lines} /><Col title="Corporate functions (horizontals)" rows={horiz} /></div>
      )}
    </div>
  );
}

function Stage2({ d }: { d: any }) {
  const rev = d.stage2_presence_spend.tcs_revenue;
  const spend = Object.fromEntries((d.stage2_presence_spend.spend_metrics ?? []).map((m: any) => [m.metric_name, m]));
  const addr = spend.addressable_spend;
  return (
    <div className="space-y-3">
      <PageHeader title={d.stage2_presence_spend.title} subtitle={d.stage2_presence_spend.note} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi tone={rev?.status === "actual" ? "verified" : "unknown"} label="Verified TCS revenue"
          value={rev?.status === "actual" ? byCurrency(rev.amount_by_currency) : "Unknown"} note={rev?.note} />
        <Kpi tone="unknown" label="Addressable spend" value={addr ? money(addr.value, addr.currency) : "Not estimated"}
          note={addr ? `${addr.classification} — CP must replace` : "No spend source supplied"} />
        <Kpi tone="unknown" label="Competitor-held / open" value={spend.competitor_held_spend ? `${money(spend.competitor_held_spend.value, "USD")} / ${money(spend.open_outsourcable_spend?.value, "USD")}` : "—"}
          note={spend.competitor_held_spend ? "Illustrative until CP estimate" : undefined} />
        <Kpi tone="hypothesis" label="Whitespace / yr" value={spend.whitespace_annual ? money(spend.whitespace_annual.value, spend.whitespace_annual.currency) : "Unknown"}
          note={spend.whitespace_annual ? "Illustrative; TCS revenue not in the numerator" : undefined} />
      </div>
      <Card title="Spend metrics on record" subtitle="Classification is explicit. Illustrative values are not verified spend.">
        {(d.stage2_presence_spend.spend_metrics ?? []).length === 0 ? <div className="text-xs text-muted">No spend metrics. STRATUM does not invent spend.</div> : (
          <Table dense rows={d.stage2_presence_spend.spend_metrics} columns={[
            { key: "metric_name", label: "Metric", render: (r) => label(r.metric_name) },
            { key: "v", label: "Value", align: "right", render: (r) => money(r.value, r.currency) },
            { key: "classification", label: "Class", render: (r) => <Badge value={r.classification} /> },
            { key: "method", label: "Method" },
          ]} />
        )}
      </Card>
    </div>
  );
}

function Stage3({ d }: { d: any }) {
  const live = d.stage3_pipeline;
  const bu = live.by_business_unit?.rows ?? [];
  const pr = live.by_practice?.rows ?? [];
  const buOption = useMemo(() => ({
    legend: { top: 0 },
    grid: { left: 140, right: 16, top: 28, bottom: 24 },
    xAxis: { type: "value" },
    yAxis: { type: "category", data: bu.map((r: any) => r.label).reverse() },
    series: [
      { name: "Qualified", type: "bar", stack: "p", data: bu.map((r: any) => Number(Object.values(r.qualified.amount_by_currency)[0] ?? 0) / 1e6).reverse() },
      { name: "Unqualified", type: "bar", stack: "p", data: bu.map((r: any) => Number(Object.values(r.unqualified.amount_by_currency)[0] ?? 0) / 1e6).reverse() },
    ],
  }), [bu]);
  const prOption = useMemo(() => ({
    legend: { top: 0 },
    xAxis: { type: "category", data: pr.map((r: any) => r.label), axisLabel: { interval: 0, rotate: 25 } },
    yAxis: { type: "value", name: "$M" },
    series: [
      { name: "Qualified", type: "bar", stack: "p", data: pr.map((r: any) => Number(Object.values(r.qualified.amount_by_currency)[0] ?? 0) / 1e6) },
      { name: "Unqualified", type: "bar", stack: "p", data: pr.map((r: any) => Number(Object.values(r.unqualified.amount_by_currency)[0] ?? 0) / 1e6) },
    ],
  }), [pr]);

  if (!live.has_crm) {
    return <Empty title="No CRM snapshot loaded">Upload the QP Dashboard in Data Studio. Heatmap and pipeline charts are computed from those records, never from the story baseline.</Empty>;
  }
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">{live.bu_insights.map((i: any) => <Kpi key={i.key} label={i.label} value={i.text} />)}</div>
      <Card title="Where pipeline sits by client BU" subtitle="QP vs UQP, $M TCV — live CRM. BU mapping remains suggested until CP validates.">
        <EChart ariaLabel="Pipeline by business unit" height={420} option={buOption} />
      </Card>
      <div className="grid gap-3 md:grid-cols-3">{live.practice_insights.map((i: any) => <Kpi key={i.key} label={i.label} value={i.text} />)}</div>
      <Card title="Pipeline by service practice" subtitle={live.by_practice?.additivity}>
        <EChart ariaLabel="Pipeline by service practice" height={320} option={prOption} />
      </Card>
      <Card title="BU × service practice heat map" subtitle="Each cell: QP | UQP ($M). Revenue joins each cell once CP/PMO supplies it. Cells count an opportunity in every mapped practice.">
        <Heat cells={live.matrix?.cells ?? []} bus={live.business_units} practices={live.practices} />
      </Card>
    </div>
  );
}

function Heat({ cells, bus, practices }: { cells: any[]; bus: any[]; practices: any[] }) {
  const map = new Map(cells.map((c) => [`${c.business_unit_id}|${c.practice_id}`, c]));
  const amt = (c: any, k: string) => {
    const v = Object.values(c?.[k]?.amount_by_currency ?? {})[0];
    return v ? (Number(v) / 1e6).toFixed(1) : "";
  };
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full border-collapse text-[11px]">
        <thead>
          <tr>
            <th className="sticky left-0 bg-panel px-2 py-1 text-left">Client BU</th>
            {practices.map((p) => <th key={p.id} className="px-1 py-1 font-medium text-muted">{p.code ?? p.name}</th>)}
          </tr>
        </thead>
        <tbody>
          {bus.map((b) => (
            <tr key={b.id} className="border-t border-line">
              <td className="sticky left-0 bg-panel px-2 py-1 font-medium">{b.name}</td>
              {practices.map((p) => {
                const c = map.get(`${b.id}|${p.id}`);
                const q = c ? amt(c, "qualified") : "";
                const u = c ? amt(c, "unqualified") : "";
                return <td key={p.id} className="px-1 py-1 text-center tabular-nums">{q || u ? `${q || "—"} | ${u || "—"}` : ""}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stage4({ d, nav }: { d: any; nav: (p: string) => void }) {
  const items = d.stage4_whitespace.items ?? [];
  return (
    <div className="space-y-3">
      <Notice>{d.stage4_whitespace.note}</Notice>
      {items.length === 0 ? (
        <Empty title="No whitespace hypotheses yet">Run whitespace discovery after priorities, problems and signals are on the account. A blank heatmap cell is not whitespace.</Empty>
      ) : (
        <Card title="Whitespace & plays" subtitle={d.stage4_whitespace.classification}>
          <Table rows={items} onRow={(r) => nav(`/opportunities/${r.id}`)} columns={[
            { key: "code", label: "ID", render: (r) => <span className="font-mono text-xs">{r.code}</span> },
            { key: "bu", label: "Client BU", render: (r) => r.business_unit?.name ?? "—" },
            { key: "play", label: "Play", render: (r) => <Badge value={r.play} /> },
            { key: "title", label: "Hypothesis" },
            { key: "pr", label: "Practice", render: (r) => r.practice?.name ?? "—" },
            { key: "presence", label: "TCS presence", render: (r) => <Badge value={r.tcs_presence} /> },
            { key: "pri", label: "Priority", align: "right", render: (r) => r.score?.effective_priority ?? "—" },
          ]} />
        </Card>
      )}
    </div>
  );
}

function Stage5({ d }: { d: any }) {
  const live = d.stage5_plan.live_plans ?? [];
  const illus = d.stage5_plan.illustrative_plans ?? [];
  const rows = live.length ? live : illus;
  return (
    <div className="space-y-3">
      <PageHeader title="5 · 30-45-60 action plan" subtitle={d.stage5_plan.scope} />
      {live.length === 0 && illus.length > 0 && <Notice tone="warn">No committed pursuit plans yet. Rows below are illustrative inputs from the story and stay proposed until CP with SP leads commits owners.</Notice>}
      {rows.length === 0 ? <Empty title="No 30-45-60 plans">Create plans from approved hypotheses in the tracker.</Empty> : (
        <Table rows={rows} columns={[
          { key: "business_unit", label: "Client BU", render: (r) => r.business_unit ?? r.bu },
          { key: "play", label: "Play", render: (r) => r.play ? <Badge value={r.play} /> : "—" },
          { key: "day30", label: "30 days: first motion" },
          { key: "day45", label: "45 days" },
          { key: "day60", label: "60 days" },
          { key: "anchor", label: "Anchor SPs", render: (r) => r.anchor ?? r.hypothesis ?? "—" },
          { key: "c", label: "Class", render: (r) => <Badge value={r.classification ?? r.status} /> },
        ]} />
      )}
    </div>
  );
}

function Questions({ d }: { d: any }) {
  return (
    <div className="space-y-3">
      <PageHeader title="Leadership validation questions" subtitle="What a BG reviewer should ask — grounded in the live pipeline when CRM is loaded." />
      <div className="grid gap-3 md:grid-cols-2">
        {d.leadership_questions.map((q: any) => (
          <Card key={q.business_unit} title={q.business_unit} subtitle={q.basis === "live_crm" ? "Live CRM" : "Waiting for CRM upload"}>
            <p className="text-[13px]">{q.question}</p>
          </Card>
        ))}
      </div>
      <p className="text-[11px] text-muted">Pipeline figures are actual CRM. BU attribution is suggested mapping. Revenue is not yet supplied. Spend, in-house/GCC %, competitor share, scores and plans remain illustrative until validated.</p>
    </div>
  );
}
