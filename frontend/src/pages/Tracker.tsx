import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { Async, Badge, Button, Card, Empty, ErrorView, PageHeader, cx, inputCls } from "../components/ui";
import { date, label } from "../lib/format";

const PHASES = [
  { id: "first_engagement", label: "Days 0–30 · First engagement" },
  { id: "opportunity_creation", label: "Days 31–45 · Opportunity creation" },
  { id: "qualification", label: "Days 46–60 · Qualification" },
];

export function Tracker() {
  const { accountId, p } = useAcct();
  const [params, setParams] = useSearchParams();
  const plans = useQuery({ queryKey: ["plans", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/plans", p) });
  const selected = params.get("plan") ?? plans.data?.[0]?.plan_id;
  return (
    <div className="space-y-4">
      <PageHeader title="30-45-60 Pipeline Conversion Tracker" subtitle="Generated actions stay proposed until an owner accepts them. Qualification follows the configured CRM criteria." />
      <Async q={plans} empty={(d) => !d.length && <Empty title="No pursuit plans">Open an opportunity hypothesis and generate a 30-45-60 plan.</Empty>}>{(d) => (
        <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
          <Card title="Plans">
            <ul className="space-y-1">{d.map((pl: any) => (
              <li key={pl.plan_id}><button onClick={() => setParams({ plan: pl.plan_id })} className={cx("w-full rounded px-2 py-1.5 text-left text-[13px]", selected === pl.plan_id ? "bg-accent-soft" : "hover:bg-canvas")}>
                <div className="font-mono text-[11px] text-muted">{pl.hypothesis.code} · v{pl.version}</div><div className="truncate">{pl.hypothesis.title}</div>
                <div className="mt-1 h-1.5 rounded bg-canvas"><div className="h-1.5 rounded bg-verified" style={{ width: `${pl.progress_pct}%` }} /></div>
                <div className="mt-0.5 flex justify-between text-[11px] text-muted"><span>{pl.progress_pct}% done</span><Badge value={pl.status} /></div></button></li>))}</ul>
          </Card>
          {selected && <PlanBoard planId={selected} hyp={d.find((x: any) => x.plan_id === selected)?.hypothesis} p={p} />}
        </div>)}</Async>
    </div>
  );
}

function PlanBoard({ planId, hyp, p }: { planId: string; hyp?: any; p: Record<string, string> }) {
  const { accountId } = useAcct();
  const { me } = useApp();
  const qc = useQueryClient();
  const pp = { ...p, pid: planId };
  const plan = useQuery({ queryKey: ["plan", accountId, planId], queryFn: () => api.get("/api/v1/accounts/{account_id}/plans/{pid}", pp) });
  const done = (d: any) => { qc.setQueryData(["plan", accountId, planId], d); qc.invalidateQueries({ queryKey: ["plans"] }); };
  const upd = useMutation({ mutationFn: ({ aid, body }: { aid: string; body: any }) => api.patch("/api/v1/accounts/{account_id}/plans/{pid}/actions/{aid}", { ...pp, aid }, body), onSuccess: done });
  const add = useMutation({ mutationFn: (body: any) => api.post("/api/v1/accounts/{account_id}/plans/{pid}/actions", pp, body), onSuccess: done });
  const review = useMutation({ mutationFn: (notes: string) => api.patch("/api/v1/accounts/{account_id}/plans/{pid}", pp, { leadership_review_notes: notes }), onSuccess: done });
  const [newTitle, setNewTitle] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState("");
  const setStatus = (a: any, status: string) => {
    if (status === "blocked") {
      const blocker = prompt("Describe the blocker");
      if (!blocker) return;
      upd.mutate({ aid: a.id, body: { status, blocker } });
    } else upd.mutate({ aid: a.id, body: { status } });
  };
  return (
    <Async q={plan}>{(pl: any) => (
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div><Link to={`/opportunities/${hyp?.id}`} className="text-[14px] font-medium hover:underline">{hyp?.code} · {hyp?.title}</Link>
            <div className="text-xs text-muted">Plan status <Badge value={pl.status} /> · {pl.progress_pct}% complete · hypothesis state <Badge value={hyp?.lifecycle_state} /></div></div>
        </div>
        {upd.error ? <ErrorView error={upd.error} /> : null}
        <div className="grid gap-3 xl:grid-cols-3">
          {PHASES.map((ph) => {
            const acts = pl.actions.filter((a: any) => a.phase === ph.id);
            const st = pl.phases[ph.id];
            return (
              <Card key={ph.id} title={ph.label} subtitle={`${st.done}/${st.total} done · ${st.blocked} blocked · ${st.overdue} overdue`}>
                <ul className="space-y-2">{acts.map((a: any) => (
                  <li key={a.id} className={cx("rounded border p-2 text-[13px]", a.status === "blocked" ? "border-absent/40" : "border-line")}>
                    <div className="flex items-start justify-between gap-2"><span className={cx(a.status === "done" && "text-muted line-through")}>{a.title}</span><Badge value={a.status} /></div>
                    <div className="mt-1 text-[11px] text-muted">{a.stakeholder_role ? `Stakeholder: ${a.stakeholder_role} · ` : ""}Due {date(a.due_date)}{a.is_qualification_criterion ? " · qualification criterion" : ""}{a.depends_on?.length ? ` · ${a.depends_on.length} dependencies` : ""}</div>
                    <div className="mt-1 text-[11px]">Owner: {a.owner_user_id ? (a.owner_user_id === me?.user.id ? "you" : `user ${a.owner_user_id.slice(0, 8)}`) : "unassigned"} <Badge value={a.owner_status} /></div>
                    {a.blocker && <div className="mt-1 text-[11px] text-absent">Blocker: {a.blocker}{a.escalated ? " (escalated)" : ""}</div>}
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {a.status === "proposed" && <Button size="sm" onClick={() => setStatus(a, "accepted")}>Accept</Button>}
                      {["proposed", "accepted", "blocked"].includes(a.status) && <Button size="sm" onClick={() => setStatus(a, "in_progress")}>Start</Button>}
                      {a.status !== "done" && <Button size="sm" onClick={() => setStatus(a, "done")}>Done</Button>}
                      {a.status !== "blocked" && a.status !== "done" && <Button size="sm" variant="ghost" onClick={() => setStatus(a, "blocked")}>Block</Button>}
                      {a.status === "blocked" && !a.escalated && <Button size="sm" variant="danger" onClick={() => upd.mutate({ aid: a.id, body: { escalated: true } })}>Escalate</Button>}
                      {!a.owner_user_id && me && <Button size="sm" variant="ghost" onClick={() => upd.mutate({ aid: a.id, body: { owner_user_id: me.user.id } })}>Assign me</Button>}
                      {a.owner_user_id === me?.user.id && a.owner_status === "proposed" && <Button size="sm" variant="ghost" onClick={() => upd.mutate({ aid: a.id, body: { accept_owner: true } })}>Accept ownership</Button>}
                      <input type="date" aria-label="Due date" className="rounded border border-line px-1 text-[11px]" value={a.due_date ?? ""} onChange={(e) => e.target.value && upd.mutate({ aid: a.id, body: { due_date: e.target.value } })} />
                    </div>
                  </li>))}</ul>
                <form className="mt-2 flex gap-1" onSubmit={(e) => { e.preventDefault(); if (newTitle[ph.id]) { add.mutate({ phase: ph.id, title: newTitle[ph.id] }); setNewTitle({ ...newTitle, [ph.id]: "" }); } }}>
                  <input aria-label={`New action for ${ph.label}`} className={inputCls} placeholder="Add action…" value={newTitle[ph.id] ?? ""} onChange={(e) => setNewTitle({ ...newTitle, [ph.id]: e.target.value })} />
                  <Button type="submit" size="sm">Add</Button></form>
              </Card>);
          })}
        </div>
        <Card title="Leadership review">
          <div className="flex gap-2"><input aria-label="Leadership review notes" className={inputCls} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Review notes (account leaders)" />
            <Button onClick={() => review.mutate(notes)} disabled={!notes || review.isPending}>Record review</Button></div>
          {review.error ? <div className="mt-2"><ErrorView error={review.error} /></div> : review.isSuccess ? <div className="mt-1 text-xs text-verified">Recorded in the audit trail.</div> : null}
          <p className="mt-2 text-[11px] text-muted">{label("qualification")} actions mirror your configured CRM qualification criteria; completing them does not mark the CRM record qualified.</p>
        </Card>
      </div>)}</Async>
  );
}
