import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { EvidenceLinks } from "../components/EvidenceInspector";
import { Async, Badge, Button, Card, ErrorView, Field, Notice, Table, inputCls } from "../components/ui";
import { date, label, num } from "../lib/format";

const FEEDBACK = ["validated_recommendation", "irrelevant_recommendation", "incorrect_mapping", "interpretation", "duplicate", "missing_capability", "incorrect_prioritization", "rejection", "successful_conversion"];

export function Opportunity() {
  const { id = "" } = useParams();
  const { accountId, p } = useAcct();
  const { can } = useApp();
  const qc = useQueryClient();
  const hp = { ...p, hid: id };
  const h = useQuery({ queryKey: ["hyp", accountId, id], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses/{hid}", hp) });
  const allowed = useQuery({ queryKey: ["allowed", accountId, id, h.data?.lifecycle_state], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses/{hid}/transitions/allowed", hp) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["hyp", accountId, id] }); qc.invalidateQueries({ queryKey: ["hyps"] }); qc.invalidateQueries({ queryKey: ["plans"] }); };
  const validate = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/validate", hp, {}), onSuccess: refresh });
  const score = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/score", hp, {}), onSuccess: refresh });
  const plan = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/plans", hp, {}), onSuccess: refresh });
  const dl = (fmt: string) => api.download("/api/v1/accounts/{account_id}/reports/briefs/{hid}.{fmt}", { ...hp, fmt }, `${h.data?.code ?? "brief"}.${fmt}`);

  return (
    <Async q={h}>{(o: any) => (
      <div className="space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <Link to="/whitespace" className="text-xs text-muted hover:underline">← Whitespace</Link>
            <div className="mt-1 flex items-center gap-2 text-xs text-muted"><span className="font-mono">{o.code}</span><span>{o.business_unit?.name ?? "BU unmapped"} · {o.practice?.name ?? "practice unmapped"}</span></div>
            <h1 className="text-lg font-semibold tracking-tight">{o.title}</h1>
            <div className="mt-1.5 flex flex-wrap gap-1.5"><Badge value={o.lifecycle_state} /><Badge value={o.whitespace_class} /><Badge value={o.classification} /><Badge value={`validation: ${o.validation_status}`} />
              <span className="rounded bg-hypothesis-soft px-1.5 py-0.5 text-[11px] text-hypothesis">{o.label}</span></div>
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            <Button onClick={() => validate.mutate()} disabled={validate.isPending}>Run validation</Button>
            <Button onClick={() => score.mutate()} disabled={score.isPending}>Rescore</Button>
            {can("export") && <><Button onClick={() => dl("md")}>Brief (MD)</Button><Button onClick={() => dl("docx")}>Brief (Word)</Button><Button onClick={() => dl("pptx")}>Brief (PPT)</Button></>}
          </div>
        </div>
        {[validate.error, score.error, plan.error].filter(Boolean).map((e, i) => <ErrorView key={i} error={e} />)}

        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2" title="Opportunity">
            <dl className="space-y-3 text-[13px]">
              <Row k="Business problem">{o.business_problem || "—"}</Row>
              <Row k="Solution hypothesis">{o.solution_summary || "—"}</Row>
              <Row k="TCS presence"><Badge value={o.tcs_presence} /></Row>
              <Row k="Capabilities">{o.capabilities?.length ? o.capabilities.map((c: any) => <span key={c.id} className="mr-2">{c.name} <Badge value={c.classification} /></span>) : "None matched"}</Row>
              <Row k="TCS offerings">{o.offerings?.length ? o.offerings.map((x: any) => <span key={x.id} className="mr-2">{x.name} <Badge value={x.offering_type} /></span>) : "None matched yet"}</Row>
              <Row k="Immersion Days">{o.immersion_days?.length ? <ul className="list-disc pl-4">{o.immersion_days.map((r: any, i: number) => <li key={i}>{r.title}</li>)}</ul>
                : o.engagement_recommendations?.length ? <ul className="list-disc pl-4">{o.engagement_recommendations.map((r: any, i: number) => <li key={i}>{r.title}</li>)}</ul>
                : "None suggested yet"}</Row>
              <Row k="Expected outcomes">{o.expected_outcomes?.length ? <ul className="list-disc pl-4">{o.expected_outcomes.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul> : "—"}</Row>
              <Row k="Commercial potential">{o.value?.withheld ? "Withheld (no financial access)" : o.value?.low ? `${o.value.currency} ${o.value.low}–${o.value.high} ${o.value.period ?? ""} · ${label(o.value.classification)} · method: ${o.value.method}` : <span className="text-muted">Unknown. No defensible estimate has been recorded.</span>}</Row>
              <Row k="Assumptions">{o.assumptions?.length ? <ul className="list-disc pl-4">{o.assumptions.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul> : "—"}</Row>
              <Row k="Risks">{o.risks?.length ? <ul className="list-disc pl-4">{o.risks.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul> : "—"}</Row>
              <Row k="Supporting evidence"><EvidenceLinks ids={o.supporting_evidence_ids} /></Row>
              {o.contradicting_evidence_ids?.length > 0 && <Row k="Contradicting evidence"><span className="flex items-center gap-2"><Badge value="conflicting" /><EvidenceLinks ids={o.contradicting_evidence_ids} /></span></Row>}
              <Row k="Related CRM records">{o.related_crm_opportunity_ids?.length ?? 0}</Row>
              <Row k="Next action">{o.next_action || "—"}</Row>
              <Row k="Required validation">{o.required_validation?.length ? o.required_validation.join("; ") : "—"}</Row>
            </dl>
          </Card>
          <ScoreCard s={o.score} />
        </div>

        {o.validation_findings?.length > 0 && <Card title="Validation findings">
          <Table dense rows={o.validation_findings} rowKey={(_, i) => String(i)} columns={[{ key: "severity", label: "Severity", render: (r) => <Badge value={r.severity} /> },
            { key: "code", label: "Finding", render: (r) => label(r.code) }, { key: "message", label: "Detail" }]} /></Card>}

        <div className="grid gap-4 lg:grid-cols-2">
          <Lifecycle o={o} allowed={allowed.data?.allowed ?? []} hp={hp} onDone={refresh} />
          <Card title="Capability matches" subtitle="Approved catalog only; matches explain relevance and gaps.">
            {o.capability_matches?.length ? <Table dense rows={o.capability_matches} rowKey={(r) => r.capability_id} columns={[
              { key: "capability", label: "Capability" }, { key: "practice", label: "Practice" }, { key: "score", label: "Fit", align: "right", render: (r) => num(r.score * 100, 0) },
              { key: "explanation", label: "Why", render: (r) => <span className="text-xs">{r.explanation}{r.gaps?.length ? ` Gaps: ${r.gaps.join("; ")}` : ""}</span> },
              { key: "classification", label: "", render: (r) => <Badge value={r.classification} /> }]} /> : <div className="text-xs text-muted">No approved capability matched this problem.</div>}
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="TCS offerings & Immersion Days" subtitle="Mapped from the approved/illustrative offerings catalog (Weave, KEEL, ArchIQ, QEVAL, …).">
            {o.offering_matches?.length ? <Table dense rows={o.offering_matches} rowKey={(r) => r.offering_id} columns={[
              { key: "name", label: "Offering" }, { key: "offering_type", label: "Type", render: (r) => label(r.offering_type) },
              { key: "score", label: "Fit", align: "right", render: (r) => num(r.score * 100, 0) },
              { key: "explanation", label: "Why", render: (r) => <span className="text-xs">{r.explanation}{r.gaps?.length ? ` Gaps: ${r.gaps.join("; ")}` : ""}</span> },
            ]} /> : <div className="text-xs text-muted">No offerings matched. Re-run whitespace discovery after catalog updates.</div>}
            {(o.engagement_recommendations?.length > 0) && (
              <div className="mt-3 border-t border-line pt-3">
                <div className="mb-1 text-xs font-medium">Suggested Immersion / engagement formats</div>
                <ul className="list-disc space-y-1 pl-4 text-[13px]">{o.engagement_recommendations.map((r: any, i: number) => (
                  <li key={i}><span className="font-medium">{r.title}</span><div className="text-xs text-muted">{r.explanation}</div></li>))}</ul>
              </div>
            )}
          </Card>
          <Card title="Competitive context" subtitle="Account-recorded incumbents plus illustrative market upper hands for key rivals.">
            {o.competitive_context ? (
              <div className="space-y-3 text-[13px]">
                <div className="flex flex-wrap gap-1.5"><Badge value={o.competitive_context.status} />
                  {o.competitive_context.note && <span className="text-xs text-muted">{o.competitive_context.note}</span>}</div>
                {(o.competitive_context.same_cell?.length > 0 || o.competitive_context.same_business_unit?.length > 0) && (
                  <div>
                    <div className="mb-1 text-xs font-medium">Recorded at this account</div>
                    <ul className="list-disc pl-4 text-xs">
                      {[...(o.competitive_context.same_cell ?? []), ...(o.competitive_context.same_business_unit ?? [])].map((c: any) => (
                        <li key={c.id}>{c.competitor} · {label(c.relationship)} · {c.classification}{c.contract_end ? ` · ends ${c.contract_end}` : ""}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {o.competitive_context.crm_named?.length > 0 && (
                  <div>
                    <div className="mb-1 text-xs font-medium">Named on related CRM</div>
                    <ul className="list-disc pl-4 text-xs">{o.competitive_context.crm_named.map((c: any, i: number) => (
                      <li key={i}>{c.competitor} on {c.crm_id} ({c.stage})</li>))}</ul>
                  </div>
                )}
                <div>
                  <div className="mb-1 text-xs font-medium">Key competitor upper hands</div>
                  <ul className="space-y-2">
                    {(o.competitive_context.key_competitors ?? []).slice(0, 5).map((c: any) => (
                      <li key={c.name} className="rounded border border-line p-2">
                        <div className="flex items-center justify-between gap-2"><span className="font-medium">{c.name}</span>
                          <Badge value={c.account_recorded ? "on account" : "market note"} /></div>
                        <ul className="mt-1 list-disc pl-4 text-xs text-muted">{(c.upper_hands ?? []).slice(0, 3).map((u: string, i: number) => <li key={i}>{u}</li>)}</ul>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : <div className="text-xs text-muted">Competitive context unavailable.</div>}
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <LeadershipValidation o={o} hp={hp} onDone={refresh} />
          <Card title="30-45-60 pursuit plans" actions={<Button size="sm" variant="primary" onClick={() => plan.mutate()} disabled={plan.isPending}>Generate plan</Button>}>
            {o.plans?.length ? <ul className="space-y-1 text-[13px]">{o.plans.map((pl: any) => <li key={pl.id} className="flex justify-between"><Link className="text-accent hover:underline" to={`/tracker?plan=${pl.id}`}>Plan v{pl.version} from {date(pl.start_date)}</Link><Badge value={pl.status} /></li>)}</ul>
              : <div className="text-xs text-muted">No plan yet. Plans can be generated once evidence review has started. Owners and milestones stay proposed until accepted.</div>}
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Lifecycle history (append-only)">
            <Table dense rows={o.transitions} rowKey={(_, i) => String(i)} columns={[{ key: "at", label: "When", render: (r) => date(r.at) },
              { key: "t", label: "Transition", render: (r) => `${label(r.from) || "—"} → ${label(r.to)}` }, { key: "actor_type", label: "Actor" }, { key: "comment", label: "Comment" }]} />
          </Card>
          <Feedback entityId={o.id} />
        </div>
      </div>
    )}</Async>
  );
}

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return <div className="grid grid-cols-[170px_1fr] gap-3"><dt className="text-muted">{k}</dt><dd>{children}</dd></div>;
}

function ScoreCard({ s }: { s: any }) {
  if (!s) return <Card title="Prioritization"><div className="text-xs text-muted">Not scored yet.</div></Card>;
  const factors = Object.entries(s.factors ?? {}).filter(([k]) => !k.startsWith("_"));
  return (
    <Card title="Prioritization" subtitle={`Policy ${s.policy_version} · ${s.note}`}>
      <div className="mb-3 grid grid-cols-2 gap-2 text-center">
        {[["Effective priority", s.effective_priority], ["Commercial attractiveness", s.commercial_attractiveness], ["Evidence confidence", s.evidence_confidence], ["Right to win", s.right_to_win]].map(([l, v]) => (
          <div key={l} className="rounded bg-canvas py-2"><div className="num text-lg font-semibold">{v == null ? "—" : num(v, 1)}</div><div className="text-[10px] text-muted">{l}</div></div>))}
      </div>
      <div className="mb-2 flex items-center gap-2 text-xs"><Badge value={s.status} /><span className="text-muted">scoring coverage {Math.round((s.scoring_coverage ?? 0) * 100)}%</span></div>
      {(s.factors?._meta?.missing_required ?? []).length > 0 && <Notice tone="warn">Missing required inputs: {s.factors._meta.missing_required.map(label).join(", ")}. Unknown is not zero.</Notice>}
      <ul className="mt-2 space-y-2 text-xs">{factors.map(([k, f]: any) => (
        <li key={k}><div className="flex justify-between"><span className="font-medium">{label(k)}</span><span className="num">{f.score == null ? "unknown" : num(f.score, 0)}</span></div>
          <div className="text-muted">{f.explanation}</div></li>))}</ul>
      <details className="mt-2 text-xs"><summary className="cursor-pointer text-muted">Confidence components</summary>
        <ul className="mt-1">{Object.entries(s.confidence_components ?? {}).map(([k, v]: any) => <li key={k} className="flex justify-between"><span>{label(k)}</span><span className="num">{v ?? "unknown"}</span></li>)}</ul></details>
    </Card>
  );
}

function Lifecycle({ o, allowed, hp, onDone }: { o: any; allowed: string[]; hp: Record<string, string>; onDone: () => void }) {
  const [to, setTo] = useState("");
  const [comment, setComment] = useState("");
  const [crm, setCrm] = useState("");
  const t = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/transition", hp, { to_state: to, comment: comment || undefined }),
    onSuccess: () => { setComment(""); setTo(""); onDone(); } });
  const link = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/crm-links", hp, { crm_opportunity_id: crm }), onSuccess: () => { setCrm(""); onDone(); } });
  return (
    <Card title="Lifecycle & commercial governance" subtitle="Gated transitions. AI cannot skip human validation or create qualified pipeline.">
      <div className="space-y-3">
        <div className="text-[13px]">Current: <Badge value={o.lifecycle_state} /></div>
        {allowed.length === 0 ? <div className="text-xs text-muted">No further transitions.</div> : (
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <select aria-label="Next state" className={inputCls} value={to} onChange={(e) => setTo(e.target.value)}><option value="">Choose next state…</option>{allowed.map((a) => <option key={a} value={a}>{label(a)}</option>)}</select>
            <input aria-label="Transition comment" className={inputCls} placeholder="Comment (required for some gates)" value={comment} onChange={(e) => setComment(e.target.value)} />
            <Button variant="primary" disabled={!to || t.isPending} onClick={() => t.mutate()}>Apply</Button>
          </div>)}
        {t.error ? <ErrorView error={t.error} /> : null}
        <div className="border-t border-line pt-3">
          <Field label="Link existing CRM opportunity (CRM ID or internal ID)" hint="STRATUM does not write to CRM; it links to records imported from your CRM.">
            <div className="flex gap-2"><input className={inputCls} value={crm} onChange={(e) => setCrm(e.target.value)} /><Button disabled={!crm || link.isPending} onClick={() => link.mutate()}>Link</Button></div></Field>
          {link.error ? <ErrorView error={link.error} /> : link.data ? <div className="mt-1 text-xs text-verified">Linked ({link.data.qualification_at_link} at link time).</div> : null}
        </div>
      </div>
    </Card>
  );
}

function LeadershipValidation({ o, hp, onDone }: { o: any; hp: Record<string, string>; onDone: () => void }) {
  const tpl = useQuery({ queryKey: ["tpl", hp.hid], queryFn: () => api.get("/api/v1/accounts/{account_id}/hypotheses/{hid}/validation-template", hp) });
  const [answers, setAnswers] = useState<Record<string, { answer: string; comment?: string }>>({});
  const [outcome, setOutcome] = useState("needs_info");
  const [comments, setComments] = useState("");
  const m = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/hypotheses/{hid}/leadership-validations", hp,
    { answers: Object.entries(answers).map(([key, a]) => ({ key, ...a })), outcome, comments }), onSuccess: () => { setAnswers({}); onDone(); } });
  const last = o.leadership_validations?.[o.leadership_validations.length - 1];
  return (
    <Card title="Leadership validation" subtitle={tpl.data ? `${tpl.data.name} v${tpl.data.version} · account leaders only` : undefined}>
      {last && <div className="mb-3 text-xs">Last review: <Badge value={last.outcome} /> on {date(last.review_date)} (template v{last.template_version})</div>}
      <Async q={tpl}>{(t: any) => (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
          {t.questions.map((q: any, i: number) => (
            <div key={q.key} className="grid grid-cols-[1fr_120px] items-center gap-2 text-[13px]">
              <span>{i + 1}. {q.text}</span>
              <select aria-label={q.text} className={inputCls} value={answers[q.key]?.answer ?? ""} onChange={(e) => setAnswers({ ...answers, [q.key]: { answer: e.target.value } })}>
                <option value="">—</option>{["yes", "partial", "no", "unknown"].map((a) => <option key={a}>{a}</option>)}</select>
            </div>))}
          <div className="grid grid-cols-[1fr_160px_auto] gap-2 pt-2">
            <input aria-label="Review comments" className={inputCls} placeholder="Comments" value={comments} onChange={(e) => setComments(e.target.value)} />
            <select aria-label="Outcome" className={inputCls} value={outcome} onChange={(e) => setOutcome(e.target.value)}>{["needs_info", "approved", "rejected"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select>
            <Button type="submit" variant="primary" disabled={m.isPending}>Record</Button>
          </div>
          {m.error ? <ErrorView error={m.error} /> : m.isSuccess ? <div className="text-xs text-verified">Recorded.</div> : null}
        </form>)}</Async>
    </Card>
  );
}

export function Feedback({ entityId, entityType = "opportunity_hypothesis" }: { entityId: string; entityType?: string }) {
  const { p } = useAcct();
  const [category, setCategory] = useState(FEEDBACK[0]);
  const [comment, setComment] = useState("");
  const nav = useNavigate();
  const m = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/feedback", p, { entity_type: entityType, entity_id: entityId, category, comment }), onSuccess: () => setComment("") });
  return (
    <Card title="Feedback" subtitle="Feeds the Learning agent; never changes production rules without review.">
      <div className="space-y-2">
        <select aria-label="Feedback category" className={inputCls} value={category} onChange={(e) => setCategory(e.target.value)}>{FEEDBACK.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select>
        <textarea aria-label="Feedback comment" className={inputCls} rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="What should change?" />
        <div className="flex items-center gap-2"><Button onClick={() => m.mutate()} disabled={m.isPending}>Submit feedback</Button>
          {m.isSuccess && <span className="text-xs text-verified">Thanks, recorded. <button className="underline" onClick={() => nav("/agents")}>Run learning review</button></span>}
          {m.error ? <span className="text-xs text-absent">{(m.error as Error).message}</span> : null}</div>
      </div>
    </Card>
  );
}
