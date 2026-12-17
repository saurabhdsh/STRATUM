import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { date } from "../lib/format";
import { useApp, useAcct } from "./AppContext";
import { Async, Badge, Drawer } from "./ui";

/** Opens the provenance of any evidence record: source, location, excerpt, dates, credibility vs extraction confidence, links. */
export function EvidenceInspector() {
  const { evidenceId, openEvidence } = useApp();
  const { p } = useAcct();
  const q = useQuery({ queryKey: ["evidence", evidenceId], enabled: !!evidenceId,
    queryFn: () => api.get("/api/v1/accounts/{account_id}/evidence/{evidence_id}", { ...p, evidence_id: evidenceId! }) });
  return (
    <Drawer open={!!evidenceId} onClose={() => openEvidence(undefined)} title="Evidence Inspector">
      <Async q={q}>{(e: any) => (
        <div className="space-y-3 text-[13px]">
          <div className="flex flex-wrap gap-1.5"><Badge value={e.classification} /><Badge value={e.verification_state} />{e.conflict_group && <Badge value="conflicting" />}</div>
          <dl className="grid grid-cols-[140px_1fr] gap-x-3 gap-y-1.5">
            <dt className="text-muted">Source</dt><dd>{e.source_name} <span className="text-muted">({e.source_type})</span></dd>
            {e.source_ref && <><dt className="text-muted">Reference</dt><dd className="break-all">{e.source_ref}</dd></>}
            <dt className="text-muted">Location</dt><dd>{e.location ? Object.entries(e.location).map(([k, v]) => `${k} ${v}`).join(", ") : "—"}</dd>
            <dt className="text-muted">Published</dt><dd>{date(e.publication_date)}</dd>
            <dt className="text-muted">Retrieved</dt><dd>{date(e.retrieved_at)}</dd>
            <dt className="text-muted">Effective</dt><dd>{date(e.effective_date)}</dd>
            <dt className="text-muted">Source credibility</dt><dd>{e.source_credibility ?? "not assessed"}</dd>
            <dt className="text-muted">Extraction confidence</dt><dd>{e.extraction_confidence ?? "—"} <span className="text-muted">({e.extraction_method})</span></dd>
            <dt className="text-muted">Access scope</dt><dd>{e.access_scope}</dd>
          </dl>
          {e.assertion && <div><div className="text-xs font-medium text-muted">Assertion</div><div>{e.assertion}{e.assertion_value ? ` = ${e.assertion_value}` : ""}</div></div>}
          {e.excerpt && <blockquote className="border-l-2 border-accent bg-canvas px-3 py-2 text-[13px] italic">{e.excerpt}</blockquote>}
          {e.structured_field && <pre className="overflow-x-auto rounded bg-canvas p-2 text-xs">{JSON.stringify(e.structured_field, null, 2)}</pre>}
          {e.links?.length > 0 && <div><div className="text-xs font-medium text-muted">Linked entities</div>
            <ul className="mt-1 space-y-0.5">{e.links.map((l: any) => <li key={l.id ?? l.entity_id + l.relation}><Badge value={l.relation} /> {l.entity_type} · <span className="font-mono text-xs">{l.entity_id}</span></li>)}</ul></div>}
        </div>
      )}</Async>
    </Drawer>
  );
}

export function EvidenceLinks({ ids }: { ids?: string[] }) {
  const { openEvidence } = useApp();
  if (!ids?.length) return <span className="text-xs text-absent">No supporting evidence</span>;
  return (
    <span className="flex flex-wrap gap-1">
      {ids.map((id, i) => <button key={id} onClick={() => openEvidence(id)} className="rounded bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent hover:underline">evidence {i + 1}</button>)}
    </span>
  );
}
