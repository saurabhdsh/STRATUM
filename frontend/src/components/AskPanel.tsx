import { useState, useRef, useEffect } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";
import { useApp } from "./AppContext";
import { SpecChart } from "./Chart";
import { Badge, Button, ErrorView, Table, inputCls } from "./ui";

type Turn = { q: string; r?: any; error?: unknown };

export function AskPanel({ onClose }: { onClose: () => void }) {
  const { accountId, openEvidence } = useApp();
  const [session, setSession] = useState<string>();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const m = useMutation({
    mutationFn: (question: string) => api.post("/api/v1/ask", {}, { question, session_id: session, account_id: accountId }),
    onSuccess: (r, question) => { setSession(r.session_id); setTurns((t) => t.map((x) => (x.q === question && !x.r ? { ...x, r } : x))); },
    onError: (error, question) => setTurns((t) => t.map((x) => (x.q === question && !x.r ? { ...x, error } : x))),
  });
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [turns]);
  const submit = (text: string) => {
    if (!text.trim() || m.isPending) return;
    setTurns((t) => [...t, { q: text }]);
    setQ("");
    m.mutate(text);
  };
  return (
    <aside aria-label="Ask STRATUM" className="flex w-[460px] shrink-0 flex-col border-l border-line bg-panel">
      <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
        <div><div className="text-sm font-semibold">Ask STRATUM</div><div className="text-[11px] text-muted">Answers use permission-scoped analytical tools and cite sources.</div></div>
        <div className="flex gap-1"><Button size="sm" variant="ghost" onClick={() => { setTurns([]); setSession(undefined); }}>New</Button>
          <Button size="sm" variant="ghost" onClick={onClose}>Close</Button></div>
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
        {turns.length === 0 && (
          <div className="space-y-1.5 text-xs text-muted">
            <div>Try:</div>
            {["Where does TCS have the biggest whitespace?", "Show qualified and unqualified pipeline across practices", "Which unqualified opportunities can be accelerated?",
              "Which opportunities have high potential but low confidence?", "What should the account team do over the next 30 days?", "Where are our presence data gaps?"].map((s) => (
              <button key={s} onClick={() => submit(s)} className="block w-full rounded border border-line px-2 py-1.5 text-left text-ink hover:bg-canvas">{s}</button>
            ))}
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className="space-y-2">
            <div className="ml-8 rounded-lg bg-accent-soft px-3 py-2 text-[13px] text-ink">{t.q}</div>
            {!t.r && !t.error && <div className="text-xs text-muted">Planning and running tools…</div>}
            {t.error ? <ErrorView error={t.error} /> : null}
            {t.r && <Answer r={t.r} onEvidence={openEvidence} onFollow={submit} />}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); submit(q); }}>
        <input aria-label="Question" className={inputCls} placeholder="Ask about this account…" value={q} onChange={(e) => setQ(e.target.value)} maxLength={2000} />
        <Button type="submit" variant="primary" disabled={m.isPending || !q.trim()}>Ask</Button>
      </form>
    </aside>
  );
}

function Answer({ r, onEvidence, onFollow }: { r: any; onEvidence: (id: string) => void; onFollow: (q: string) => void }) {
  return (
    <div className="space-y-2 rounded-lg border border-line p-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-1.5"><Badge value={r.status} /><span className="text-[11px] text-muted">confidence: {r.confidence ?? "—"}</span>
        {r.plan && <span className="text-[11px] text-muted">· {r.plan.planner} · tools: {r.plan.steps.map((s: any) => s.tool).join(", ") || "none"}</span>}</div>
      <p className="leading-relaxed">{r.summary}</p>
      {r.tables?.map((t: any, i: number) => (
        <div key={i}>
          <div className="mb-1 text-[11px] font-medium text-muted">{t.title}{t.account ? ` — ${t.account}` : ""}</div>
          <Table dense columns={t.columns.map((c: string, j: number) => ({ key: String(j), label: c, render: (row: any[]) => (row[j] === null || row[j] === undefined ? "—" : String(row[j])) }))}
            rows={t.rows.slice(0, 12)} rowKey={(_, k) => String(k)} />
        </div>
      ))}
      {r.charts?.slice(0, 1).map((c: any, i: number) => <SpecChart key={i} spec={c} />)}
      {r.sources?.length > 0 && (
        <details><summary className="cursor-pointer text-xs text-muted">Sources ({r.sources.length})</summary>
          <ul className="mt-1 space-y-1 text-xs">{r.sources.slice(0, 15).map((s: any, i: number) => (
            <li key={i}>{s.type === "evidence" ? <button className="text-accent hover:underline" onClick={() => onEvidence(s.id)}>{s.source_name}</button> :
              <span>{s.type}{s.crm_id ? ` ${s.crm_id}` : ""}{s.code ? ` ${s.code}` : ""}{s.title ? ` — ${s.title}` : ""}{s.snapshot_date ? ` ${s.snapshot_date}` : ""}</span>}
              {s.excerpt && <div className="text-muted">“{s.excerpt.slice(0, 200)}”</div>}</li>))}</ul>
        </details>
      )}
      {(r.assumptions?.length > 0 || r.limitations?.length > 0) && (
        <details><summary className="cursor-pointer text-xs text-muted">Assumptions & limitations</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-muted">{[...(r.assumptions ?? []), ...(r.limitations ?? [])].map((a: string, i: number) => <li key={i}>{a}</li>)}</ul></details>
      )}
      {r.next_actions?.length > 0 && <div className="text-xs"><span className="font-medium">Next: </span>{r.next_actions.join(" · ")}</div>}
      {r.clarification && <div className="text-xs text-muted">Reply with the missing detail to continue.</div>}
      {r.status === "answered" && <div className="flex flex-wrap gap-1 pt-1">{["What about the whole account?", "Show the evidence"].map((f) => (
        <button key={f} onClick={() => onFollow(f)} className="rounded border border-line px-2 py-0.5 text-[11px] text-muted hover:bg-canvas">{f}</button>))}</div>}
    </div>
  );
}
