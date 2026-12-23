import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useAcct } from "../components/AppContext";
import { Async, Badge, Button, Card, Empty, ErrorView, Field, Kpi, Notice, PageHeader, Table, inputCls } from "../components/ui";
import { byCurrency, date, money } from "../lib/format";

export function Presence() {
  const { accountId, p } = useAcct();
  const qc = useQueryClient();
  const bus = useQuery({ queryKey: ["bus", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const practices = useQuery({ queryKey: ["practices"], queryFn: () => api.get<any[]>("/api/v1/catalog/practices") });
  const revenue = useQuery({ queryKey: ["revenue", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/presence/revenue", p), retry: false });
  const coverage = useQuery({ queryKey: ["coverage", accountId], queryFn: () => api.get("/api/v1/accounts/{account_id}/presence/coverage", p) });
  const eng = useQuery({ queryKey: ["engagements", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/presence/engagements", p) });
  const comp = useQuery({ queryKey: ["competitors", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/presence/competitors", p) });
  const metrics = useQuery({ queryKey: ["financial-metrics", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/intelligence/{kind}", { ...p, kind: "financial-metrics" }) });
  const buName = (id?: string) => bus.data?.find((b) => b.id === id)?.name ?? "—";
  const prName = (id?: string) => practices.data?.find((x) => x.id === id)?.name ?? "—";
  const [e, setE] = useState<any>({ name: "", classification: "unverified", status: "active" });
  const addEng = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/presence/engagements", p, { ...e, tcv: e.tcv || undefined, currency: e.currency || undefined }),
    onSuccess: () => { setE({ name: "", classification: "unverified", status: "active" }); qc.invalidateQueries({ queryKey: ["engagements"] }); qc.invalidateQueries({ queryKey: ["coverage"] }); } });
  const [c, setC] = useState<any>({ competitor: "", classification: "unverified" });
  const addComp = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/presence/competitors", p, c), onSuccess: () => { setC({ competitor: "", classification: "unverified" }); qc.invalidateQueries({ queryKey: ["competitors"] }); } });

  const states: Record<string, number> = {};
  (coverage.data?.cells ?? []).forEach((x: any) => { states[x.state] = (states[x.state] ?? 0) + 1; });
  const totalCells = (bus.data?.length ?? 0) * (practices.data?.length ?? 0);
  const known = Object.values(states).reduce((a, b) => a + b, 0);
  return (
    <div className="space-y-4">
      <PageHeader title="Account Presence & Spend Intelligence" subtitle="Actuals, estimates and unknowns are kept distinct. Penetration ratios are shown only where numerator and denominator are defensible." />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi tone={revenue.data?.status === "actual" ? "verified" : "unknown"} label="Verified TCS revenue"
          value={revenue.error ? "Withheld" : revenue.data?.status === "actual" ? byCurrency(revenue.data.amount_by_currency) : "Unknown"} note={revenue.error ? "No financial access" : revenue.data?.note} />
        <Kpi tone="verified" label="Engagements on record" value={eng.data?.length ?? "—"} note={`${eng.data?.filter((x) => x.classification === "actual").length ?? 0} actual / verified`} />
        <Kpi tone="unknown" label="BU × practice cells with presence data" value={totalCells ? `${known} / ${totalCells}` : "—"} note="The rest are unknown coverage, not zero" />
        <Kpi tone="unknown" label="Addressable spend"
          value={(() => { const m = metrics.data?.find((x) => x.metric_name === "addressable_spend"); return m?.value != null ? money(m.value, m.currency) : "Not estimated"; })()}
          note={(() => { const m = metrics.data?.find((x) => x.metric_name === "addressable_spend"); return m ? `${m.classification} — not verified spend` : "No defensible spend source supplied. STRATUM does not invent spend."; })()} />
      </div>
      {revenue.error ? <ErrorView error={revenue.error} /> : null}
      {!coverage.data?.data_availability?.revenue && !coverage.data?.data_availability?.engagements && <Notice tone="warn">No revenue or engagement data has been supplied for this account. Load an engagement/revenue workbook in Data Studio or record engagements below. Until then presence is unknown, which is different from absent.</Notice>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Practice coverage states" subtitle={coverage.data?.rules?.join(" ")}>
          <Async q={coverage}>{() => (Object.keys(states).length === 0 ? <div className="text-xs text-muted">All cells unknown.</div> :
            <div className="space-y-1.5 text-[13px]">{Object.entries(states).map(([s, n]) => <div key={s} className="flex justify-between"><Badge value={s} /><span className="num">{n}</span></div>)}</div>)}</Async>
        </Card>
        <Card title="Customer financial metrics" subtitle="Each metric keeps its classification. Illustrative spend is not verified.">
          <Async q={metrics} empty={(d) => !d.length && <div className="text-xs text-muted">No financial metrics recorded.</div>}>{(d) => <Table dense rows={d} columns={[
            { key: "metric_name", label: "Metric" }, { key: "v", label: "Value", align: "right", render: (r) => (r.value != null ? `${r.currency ?? ""} ${r.value} ${r.unit ?? ""}` : r.range_low ? `${r.range_low}–${r.range_high}` : "—") },
            { key: "period", label: "Period" }, { key: "c", label: "Class", render: (r) => <Badge value={r.classification} /> }]} />}</Async>
        </Card>
      </div>
      <Card title="Engagements">
        <Async q={eng} empty={(d) => !d.length && <Empty title="No engagements recorded" />}>{(d) => <Table rows={d} columns={[
          { key: "name", label: "Engagement" }, { key: "bu", label: "BU", render: (r) => buName(r.business_unit_id) }, { key: "pr", label: "Practice", render: (r) => prName(r.practice_id) },
          { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> }, { key: "d", label: "Term", render: (r) => `${date(r.start_date)} – ${date(r.end_date)}` },
          { key: "tcv", label: "TCV", align: "right", render: (r) => (r.tcv === "withheld" ? "withheld" : money(r.tcv, r.currency)) }, { key: "c", label: "Class", render: (r) => <Badge value={r.classification} /> }]} />}</Async>
        <form className="mt-3 grid grid-cols-2 gap-2 border-t border-line pt-3 lg:grid-cols-7" onSubmit={(ev) => { ev.preventDefault(); addEng.mutate(); }}>
          <input aria-label="Engagement name" className={inputCls} required placeholder="Engagement name" value={e.name} onChange={(x) => setE({ ...e, name: x.target.value })} />
          <select aria-label="Engagement BU" className={inputCls} value={e.business_unit_id ?? ""} onChange={(x) => setE({ ...e, business_unit_id: x.target.value || undefined })}><option value="">BU…</option>{(bus.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          <select aria-label="Engagement practice" className={inputCls} value={e.practice_id ?? ""} onChange={(x) => setE({ ...e, practice_id: x.target.value || undefined })}><option value="">Practice…</option>{(practices.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          <input aria-label="TCV" className={inputCls} placeholder="TCV (optional)" inputMode="decimal" value={e.tcv ?? ""} onChange={(x) => setE({ ...e, tcv: x.target.value })} />
          <input aria-label="Currency" className={inputCls} placeholder="Currency" maxLength={3} value={e.currency ?? ""} onChange={(x) => setE({ ...e, currency: x.target.value.toUpperCase() })} />
          <select aria-label="Classification" className={inputCls} value={e.classification} onChange={(x) => setE({ ...e, classification: x.target.value })}>{["unverified", "actual", "source_backed", "human_validated"].map((v) => <option key={v}>{v}</option>)}</select>
          <Button type="submit" variant="primary" disabled={addEng.isPending}>Add engagement</Button>
        </form>
        {addEng.error ? <div className="mt-2"><ErrorView error={addEng.error} /></div> : null}
      </Card>
      <Card title="Competitor presence" subtitle="Recorded incumbents only. Market upper hands for Accenture, Cognizant and peers are on Whitespace → Competitors. STRATUM never invents competitor revenue or share.">
        <Async q={comp} empty={(d) => !d.length && <div className="text-xs text-muted">No competitor presence recorded.</div>}>{(d) => <Table dense rows={d} columns={[
          { key: "competitor", label: "Competitor" }, { key: "bu", label: "BU", render: (r) => buName(r.business_unit_id) }, { key: "pr", label: "Practice", render: (r) => prName(r.practice_id) },
          { key: "description", label: "Notes" }, { key: "e", label: "Contract end", render: (r) => date(r.contract_end) }, { key: "c", label: "Class", render: (r) => <Badge value={r.classification} /> }]} />}</Async>
        <form className="mt-3 flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(ev) => { ev.preventDefault(); addComp.mutate(); }}>
          <Field label="Competitor"><input className={inputCls} required value={c.competitor} onChange={(x) => setC({ ...c, competitor: x.target.value })} /></Field>
          <Field label="BU"><select className={inputCls} value={c.business_unit_id ?? ""} onChange={(x) => setC({ ...c, business_unit_id: x.target.value || undefined })}><option value="">—</option>{(bus.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Contract end"><input type="date" className={inputCls} value={c.contract_end ?? ""} onChange={(x) => setC({ ...c, contract_end: x.target.value || undefined })} /></Field>
          <Button type="submit" disabled={addComp.isPending}>Add</Button>
          {addComp.error ? <span className="text-xs text-absent">{(addComp.error as Error).message}</span> : null}
        </form>
      </Card>
    </div>
  );
}
