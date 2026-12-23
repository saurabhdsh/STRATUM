import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useApp, useAcct } from "../components/AppContext";
import { Async, Badge, Button, Card, Drawer, Empty, ErrorView, Field, Notice, PageHeader, Table, Tabs, cx, inputCls } from "../components/ui";
import { byCurrency, date, label } from "../lib/format";

type Sample = { id: string; filename: string; source_system: string; title: string; detail: string; classification: string };

export function DataStudio() {
  const { accountId, p } = useAcct();
  const { can } = useApp();
  const qc = useQueryClient();
  const [tab, setTab] = useState("imports");
  const [jobId, setJobId] = useState<string>();
  const [file, setFile] = useState<File>();
  const [source, setSource] = useState("crm");
  const [snap, setSnap] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const jobs = useQuery({ queryKey: ["jobs", accountId], queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/ingestion/jobs", p) });
  const samples = useQuery({ queryKey: ["ingestion-samples"], enabled: can("ingest"), queryFn: () => api.get<Sample[]>("/api/v1/ingestion/samples") });
  const upload = useMutation({
    mutationFn: () => { const fd = new FormData(); fd.append("file", file!); fd.append("source_system", source); if (snap) fd.append("snapshot_date", snap); return api.post("/api/v1/accounts/{account_id}/ingestion/uploads", p, fd); },
    onSuccess: (j) => { qc.invalidateQueries({ queryKey: ["jobs"] }); setJobId(j.id); setFile(undefined); if (fileRef.current) fileRef.current.value = ""; } });
  const uploadSample = useMutation({
    mutationFn: (sample_id: string) => api.post("/api/v1/accounts/{account_id}/ingestion/samples/{sample_id}", { ...p, sample_id }),
    onSuccess: (j) => { qc.invalidateQueries({ queryKey: ["jobs"] }); setJobId(j.id); } });
  // documents
  const docs = useQuery({ queryKey: ["docs", accountId], enabled: tab === "documents", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/documents", p) });
  const [doc, setDoc] = useState<File>();
  const [docUrl, setDocUrl] = useState("");
  const [scope, setScope] = useState("account");
  const [docDrag, setDocDrag] = useState(false);
  const docRef = useRef<HTMLInputElement>(null);
  const upDoc = useMutation({ mutationFn: () => { const fd = new FormData(); fd.append("file", doc!); fd.append("access_scope", scope); return api.post("/api/v1/accounts/{account_id}/documents", p, fd); },
    onSuccess: () => { setDoc(undefined); if (docRef.current) docRef.current.value = ""; qc.invalidateQueries({ queryKey: ["docs"] }); } });
  const fromUrl = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/documents/from-url", p, { url: docUrl, access_scope: scope }), onSuccess: () => { setDocUrl(""); qc.invalidateQueries({ queryKey: ["docs"] }); } });
  const bus = useQuery({ queryKey: ["bus", accountId], enabled: tab === "review", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/business-units", p) });
  const issues = useQuery({ queryKey: ["issues", accountId], enabled: tab === "review", queryFn: () => api.get("/api/v1/accounts/{account_id}/ingestion/issues", p, { review_only: true, limit: 200 }) });
  const resolve = useMutation({ mutationFn: ({ id, body }: { id: string; body: any }) => api.post("/api/v1/accounts/{account_id}/ingestion/issues/{issue_id}/resolve", { ...p, issue_id: id }, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["issues"] }) });
  const baselines = useQuery({ queryKey: ["baselines", accountId], enabled: tab === "reconcile", queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/pipeline/baselines", p) });
  const reconcile = useMutation({ mutationFn: (baseline_id: string) => api.post("/api/v1/accounts/{account_id}/pipeline/reconcile", p, { baseline_id }) });

  const takeFile = (f?: File) => {
    if (!f) return;
    setFile(f);
    const n = f.name.toLowerCase();
    if (n.includes("revenue")) setSource("revenue");
    else if (n.includes("engagement")) setSource("engagements");
    else setSource("crm");
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Data Studio" subtitle="Upload workbooks, CRM exports and documents. Review the proposed mapping, preview, commit or roll back. Every record keeps lineage to file, sheet, row and column." />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "imports", label: "Structured imports" }, { id: "review", label: "Review queue" }, { id: "documents", label: "Documents & URLs" }, { id: "reconcile", label: "Baseline reconciliation" }]} />
      {tab === "imports" && (<>
        {can("ingest") ? (
          <>
            <Card title="Upload workbook / CSV / CRM export">
              <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); upload.mutate(); }}>
                <button type="button" aria-label="Choose a workbook to upload"
                  onClick={() => fileRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => { e.preventDefault(); setDragOver(false); takeFile(e.dataTransfer.files?.[0]); }}
                  className={cx("flex w-full flex-col items-center justify-center rounded-lg border border-dashed px-4 py-8 text-center",
                    dragOver ? "border-accent bg-accent-soft" : "border-line bg-canvas hover:border-accent")}>
                  <div className="text-sm font-medium text-ink">{file ? file.name : "Click to choose a file, or drop it here"}</div>
                  <div className="mt-1 text-xs text-muted">.xlsx, .xlsm or .csv · CRM, revenue or engagements</div>
                </button>
                <input ref={fileRef} aria-label="Upload file" type="file" accept=".xlsx,.xlsm,.csv,.xls" className="sr-only"
                  onChange={(e) => takeFile(e.target.files?.[0])} />
                <div className="flex flex-wrap items-end gap-3">
                  <Field label="Source system"><select className={inputCls} value={source} onChange={(e) => setSource(e.target.value)}>{["crm", "revenue", "engagements", "account_plan", "other"].map((s) => <option key={s}>{s}</option>)}</select></Field>
                  <Field label="Snapshot date" hint="Leave blank to detect from the file"><input aria-label="Snapshot date" type="date" className={inputCls} value={snap} onChange={(e) => setSnap(e.target.value)} /></Field>
                  <Button type="submit" variant="primary" disabled={!file || upload.isPending}>{upload.isPending ? "Profiling…" : "Upload & profile"}</Button>
                </div>
              </form>
              {upload.error ? <div className="mt-2"><ErrorView error={upload.error} /></div> : null}
              {upload.data && (jobs.data ?? []).some((j) => j.id !== upload.data.id && j.file_sha256 === upload.data.file_sha256 && j.status === "committed") &&
                <Notice tone="warn">An identical file was already committed. Committing it again with the same mapping is an idempotent no-op; changing the mapping creates a new import.</Notice>}
            </Card>
            <Card title="Sample files you can click" subtitle="Labelled SYNTHETIC workbooks for trying the upload flow. They are not Humana CRM, not the QP Dashboard, and must not be treated as real account pipeline.">
              <Notice tone="warn">Click Upload sample to profile a file onto the selected account. Nothing is committed until you preview and commit in the import drawer. Download if you want to inspect or edit the file first.</Notice>
              <div className="mt-3">
                <Async q={samples} empty={(d) => !d.length && <Empty title="No samples available" />}>{(d) => (
                  <div className="grid gap-3 md:grid-cols-2">
                    {d.map((s) => (
                      <div key={s.id} className="rounded-lg border border-line bg-panel px-4 py-3">
                        <div className="flex items-start justify-between gap-2">
                          <div className="text-[13px] font-semibold text-ink">{s.title}</div>
                          <Badge value={s.classification} />
                        </div>
                        <p className="mt-1 text-xs text-muted">{s.detail}</p>
                        <div className="mt-2 font-mono text-[11px] text-muted">{s.filename} · {label(s.source_system)}</div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button size="sm" variant="primary" disabled={uploadSample.isPending} onClick={() => uploadSample.mutate(s.id)}>
                            {uploadSample.isPending && uploadSample.variables === s.id ? "Profiling…" : "Upload sample"}
                          </Button>
                          <Button size="sm" onClick={() => api.download("/api/v1/ingestion/samples/{sample_id}", { sample_id: s.id }, s.filename)}>Download</Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}</Async>
              </div>
              {uploadSample.error ? <div className="mt-2"><ErrorView error={uploadSample.error} /></div> : null}
            </Card>
          </>
        ) : <Notice>Your role cannot upload data.</Notice>}
        <Card title="Import history">
          <Async q={jobs} empty={(d) => !d.length && <Empty title="No imports yet">Click a sample file above, or choose your own workbook.</Empty>}>{(d) => <Table rows={d} onRow={(r) => setJobId(r.id)} columns={[
            { key: "filename", label: "File" }, { key: "source_system", label: "Source" }, { key: "status", label: "Status", render: (r) => <Badge value={r.status} /> },
            { key: "snapshot_date", label: "Snapshot", render: (r) => date(r.snapshot_date) }, { key: "created_at", label: "Uploaded", render: (r) => date(r.created_at) },
            { key: "s", label: "Summary", render: (r) => <span className="text-xs text-muted">{r.summary ? Object.entries(r.summary).filter(([, v]) => typeof v === "number").slice(0, 4).map(([k, v]) => `${label(k)} ${v}`).join(" · ") : r.error ?? ""}</span> }]} />}</Async>
        </Card>
      </>)}
      {tab === "review" && <Card title="Low-confidence mappings & data-quality issues" subtitle="Corrections are audited and reused as organizational knowledge.">
        <Async q={issues} empty={(d: any) => !d.items.length && <Empty title="Review queue is empty" />}>{(d: any) => <Table rows={d.items} columns={[
          { key: "issue_type", label: "Issue", render: (r) => label(r.issue_type) }, { key: "severity", label: "Severity", render: (r) => <Badge value={r.severity} /> },
          { key: "message", label: "Detail", render: (r) => <span className="text-xs">{r.message}</span> }, { key: "loc", label: "Lineage", render: (r) => <span className="font-mono text-[10px]">{r.lineage ? [r.lineage.sheet, r.lineage.row && `r${r.lineage.row}`, r.lineage.column].filter(Boolean).join(" ") : "—"}</span> },
          { key: "a", label: "", render: (r) => <div className="flex flex-wrap gap-1">
            {r.entity_type === "crm_opportunity" && <select aria-label="Reassign BU" className="rounded border border-line px-1 text-[11px]" defaultValue="" onChange={(e) => e.target.value && resolve.mutate({ id: r.id, body: { action: "reassign_bu", business_unit_id: e.target.value } })}>
              <option value="">Reassign BU…</option>{(bus.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>}
            <Button size="sm" onClick={() => resolve.mutate({ id: r.id, body: { action: r.entity_type === "crm_opportunity" ? "approve_mapping" : "resolve" } })}>{r.entity_type === "crm_opportunity" ? "Approve mapping" : "Resolve"}</Button>
            <Button size="sm" variant="ghost" onClick={() => resolve.mutate({ id: r.id, body: { action: "dismiss" } })}>Dismiss</Button></div> }]} />}</Async>
        {resolve.error ? <ErrorView error={resolve.error} /> : null}
      </Card>}
      {tab === "documents" && (<>
        <Card title="Add source documents" subtitle="PDF, Word, PowerPoint, text, JSON. Macros are never executed. URL fetching is SSRF-protected.">
          <div className="space-y-3">
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); upDoc.mutate(); }}>
              <button type="button" aria-label="Choose a document to upload"
                onClick={() => docRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDocDrag(true); }}
                onDragLeave={() => setDocDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDocDrag(false); setDoc(e.dataTransfer.files?.[0]); }}
                className={cx("flex w-full flex-col items-center justify-center rounded-lg border border-dashed px-4 py-8 text-center",
                  docDrag ? "border-accent bg-accent-soft" : "border-line bg-canvas hover:border-accent")}>
                <div className="text-sm font-medium text-ink">{doc ? doc.name : "Click to choose a document, or drop it here"}</div>
                <div className="mt-1 text-xs text-muted">PDF, Word, PowerPoint, text or JSON</div>
              </button>
              <input ref={docRef} aria-label="Upload document" type="file" className="sr-only" onChange={(e) => setDoc(e.target.files?.[0])} />
              <div className="flex flex-wrap items-end gap-3">
                <Field label="Access scope"><select className={inputCls} value={scope} onChange={(e) => setScope(e.target.value)}><option value="account">account</option><option value="restricted">restricted</option></select></Field>
                <Button type="submit" disabled={!doc || upDoc.isPending}>Upload</Button>
              </div>
            </form>
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); fromUrl.mutate(); }}>
              <Field label="Public URL"><input className={`${inputCls} w-96`} type="url" value={docUrl} onChange={(e) => setDocUrl(e.target.value)} placeholder="https://…" /></Field>
              <Button type="submit" disabled={!docUrl || fromUrl.isPending}>{fromUrl.isPending ? "Fetching…" : "Fetch"}</Button></form>
            {[upDoc.error, fromUrl.error].filter(Boolean).map((e, i) => <ErrorView key={i} error={e} />)}
          </div>
        </Card>
        <Card title="Documents"><Async q={docs} empty={(d) => !d.length && <Empty title="No documents" />}>{(d) => <Table rows={d} columns={[
          { key: "title", label: "Title" }, { key: "source_type", label: "Type" }, { key: "origin", label: "Origin" }, { key: "access_scope", label: "Scope", render: (r) => <Badge value={r.access_scope} /> },
          { key: "parse_status", label: "Parse", render: (r) => <Badge value={r.parse_status} /> }, { key: "d", label: "Published", render: (r) => date(r.publication_date) },
          { key: "s", label: "", render: (r) => (r.is_synthetic ? <Badge value="synthetic" /> : null) }]} />}</Async></Card>
      </>)}
      {tab === "reconcile" && <Card title="Reference baselines" subtitle="Labeled reference figures (e.g. the pilot baseline) are compared to dynamically computed totals. They are never used as data.">
        <Async q={baselines} empty={(d) => !d.length && <Empty title="No baselines registered" />}>{(d) => <Table rows={d} columns={[
          { key: "label", label: "Baseline" }, { key: "account_name", label: "Account" }, { key: "as_of", label: "Snapshot", render: (r) => date(r.snapshot_date) }, { key: "c", label: "Class", render: (r) => <Badge value={r.classification ?? "illustrative"} /> },
          { key: "a", label: "", render: (r) => <Button size="sm" onClick={() => reconcile.mutate(r.id)}>Reconcile</Button> }]} />}</Async>
        {reconcile.error ? <ErrorView error={reconcile.error} /> : null}
        {reconcile.data && <pre className="mt-3 max-h-96 overflow-auto rounded bg-canvas p-3 text-[11px]">{JSON.stringify(reconcile.data, null, 2)}</pre>}
      </Card>}
      <JobDrawer jobId={jobId} onClose={() => setJobId(undefined)} />
    </div>
  );
}

function JobDrawer({ jobId, onClose }: { jobId?: string; onClose: () => void }) {
  const { accountId, p } = useAcct();
  const qc = useQueryClient();
  const jp = { ...p, job_id: jobId ?? "" };
  const job = useQuery({ queryKey: ["job", accountId, jobId], enabled: !!jobId, queryFn: () => api.get("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}", jp) });
  const fields = useQuery({ queryKey: ["fields", accountId], enabled: !!jobId, queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/ingestion/fields", p) });
  const after = () => { qc.invalidateQueries({ queryKey: ["job", accountId, jobId] }); qc.invalidateQueries({ queryKey: ["jobs"] }); qc.invalidateQueries({ queryKey: ["snapshots"] }); };
  const preview = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/preview", jp, {}), onSuccess: after });
  const commit = useMutation({ mutationFn: (replace: boolean) => api.post("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/commit", jp, {}, { replace_existing: replace }), onSuccess: () => { after(); qc.invalidateQueries(); } });
  const rollback = useMutation({ mutationFn: () => api.post("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/rollback", jp, {}), onSuccess: () => { after(); qc.invalidateQueries(); } });
  const mapCol = useMutation({ mutationFn: ({ sheet, body }: { sheet: string; body: any }) => api.put("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/mappings/{sheet_name}", { ...jp, sheet_name: sheet }, body), onSuccess: after });
  const quarantine = useQuery({ queryKey: ["quarantine", jobId], enabled: !!jobId && ["previewed", "committed"].includes(job.data?.status), queryFn: () => api.get<any[]>("/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/quarantine", jp) });
  useEffect(() => { preview.reset(); commit.reset(); rollback.reset(); mapCol.reset(); }, [jobId]);
  if (!jobId) return null;
  return (
    <Drawer open wide onClose={onClose} title={job.data ? `Import: ${job.data.filename}` : "Import"}>
      <Async q={job}>{(j: any) => {
        const editable = !["committed", "rolled_back", "duplicate"].includes(j.status);
        const pv = j.preview?.summary ?? preview.data?.summary;
        return (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2"><Badge value={j.status} /><span className="font-mono text-[11px] text-muted">sha256 {j.file_sha256?.slice(0, 16)}…</span>
              {j.supersedes_job_id && <span className="text-xs text-muted">supersedes an earlier import</span>}</div>
            <div className="flex flex-wrap gap-2">
              {editable && <Button onClick={() => preview.mutate()} disabled={preview.isPending}>{preview.isPending ? "Validating…" : "Preview & validate"}</Button>}
              {j.status === "previewed" && <><Button variant="primary" onClick={() => commit.mutate(false)} disabled={commit.isPending}>Commit</Button>
                <Button onClick={() => commit.mutate(true)} disabled={commit.isPending} title="Replace an existing snapshot with the same date">Commit (replace same-date snapshot)</Button></>}
              {j.status === "committed" && <Button variant="danger" onClick={() => confirm("Roll back this import? Its records are removed atomically; history is kept.") && rollback.mutate()} disabled={rollback.isPending}>Roll back</Button>}
            </div>
            {[preview.error, commit.error, rollback.error, mapCol.error].filter(Boolean).map((e, i) => <ErrorView key={i} error={e} />)}
            {commit.data?.idempotent_replay && <Notice tone="warn">Idempotent replay: identical file and mapping were already committed{commit.data.replayed_job_id ? ` (job ${commit.data.replayed_job_id.slice(0, 8)})` : ""}. Nothing was imported twice.</Notice>}
            {commit.data && !commit.data.idempotent_replay && <Notice>Committed: {Object.entries(commit.data.counts ?? commit.data).filter(([, v]) => typeof v === "number").map(([k, v]) => `${label(k)} ${v}`).join(" · ")}</Notice>}
            {pv && <Card title="Validation summary">
              <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-[13px]">
                {Object.entries(pv.stats ?? {}).map(([k, v]: any) => <div key={k} className="flex justify-between"><span className="text-muted">{label(k)}</span><span className="num">{typeof v === "object" ? JSON.stringify(v) : v}</span></div>)}
                <div className="flex justify-between"><span className="text-muted">Quarantined rows</span><span className="num">{pv.quarantined}</span></div>
                <div className="flex justify-between"><span className="text-muted">Snapshot date</span><span>{pv.snapshot_date ?? "—"}</span></div>
              </div>
              {Object.keys(pv.issues_by_type ?? {}).length > 0 && <div className="mt-2 text-xs">Issues: {Object.entries(pv.issues_by_type).map(([k, v]) => `${label(k)} ${v}`).join(" · ")}</div>}
              {pv.new_business_units?.length > 0 && <div className="mt-1 text-xs text-whitespace">New BUs proposed (need review): {pv.new_business_units.join(", ")}</div>}
              {pv.totals_preview && <div className="mt-2 text-xs">Totals preview (distinct opportunities): {Object.entries(pv.totals_preview).map(([k, v]: any) => `${label(k)}: ${typeof v === "object" ? byCurrency(v.amount_by_currency ?? v) : v}`).join(" · ")}</div>}
            </Card>}
            {(j.profile?.sheets ?? []).map((sh: any) => {
              const m = j.mappings?.find((x: any) => x.sheet_name === sh.sheet_name);
              const cols = m?.columns ?? sh.columns;
              return (
                <Card key={sh.sheet_name} title={`Sheet: ${sh.sheet_name}`} subtitle={`role ${label(m?.sheet_role ?? sh.sheet_role)} (${Math.round((sh.role_confidence ?? 0) * 100)}%) · header rows ${sh.header_rows?.join(",") || "—"} · data from row ${m?.data_start_row ?? sh.data_start_row} · ${sh.row_count} rows · ${sh.merged_ranges ?? 0} merged ranges · ${sh.formula_cells ?? 0} formulas`}
                  actions={editable && <select aria-label={`Role for ${sh.sheet_name}`} className={inputCls} value={m?.sheet_role ?? sh.sheet_role} onChange={(e) => mapCol.mutate({ sheet: sh.sheet_name, body: { sheet_role: e.target.value } })}>
                    {["crm_opportunities", "revenue", "engagements", "business_units", "ignore"].map((r) => <option key={r} value={r}>{label(r)}</option>)}</select>}>
                  <Table dense rows={cols} rowKey={(c) => String(c.index)} columns={[
                    { key: "header", label: "Source column", render: (c) => <span className="font-mono text-[11px]">{c.header || `col ${c.index + 1}`}</span> },
                    { key: "field", label: "Canonical field", render: (c) => editable ? <select aria-label={`Field for ${c.header}`} className="rounded border border-line px-1 py-0.5 text-[12px]" value={c.field ?? ""}
                      onChange={(e) => mapCol.mutate({ sheet: sh.sheet_name, body: { columns: [{ index: c.index, field: e.target.value || null }] } })}>
                      <option value="">(unmapped)</option>{(fields.data ?? []).map((f) => <option key={f.field} value={f.field}>{f.field}</option>)}</select> : c.field ?? "—" },
                    { key: "confidence", label: "Confidence", align: "right", render: (c) => <span className={c.confidence < 0.6 ? "text-whitespace" : ""}>{Math.round((c.confidence ?? 0) * 100)}%</span> },
                    { key: "reason", label: "Why", render: (c) => <span className="text-[11px] text-muted">{c.reason}</span> },
                    { key: "sample", label: "Samples", render: (c) => <span className="text-[11px] text-muted">{(c.sample_values ?? []).slice(0, 3).join(" | ")}</span> }]} />
                </Card>);
            })}
            {quarantine.data && quarantine.data.length > 0 && <Card title={`Quarantined rows (${quarantine.data.length})`} subtitle="Never silently discarded.">
              <Table dense rows={quarantine.data.slice(0, 100)} columns={[{ key: "loc", label: "Location", render: (r) => `${r.sheet_name} r${r.row_number}` },
                { key: "reasons", label: "Reasons", render: (r) => r.reasons.join("; ") }, { key: "raw", label: "Raw", render: (r) => <span className="font-mono text-[10px]">{JSON.stringify(r.raw).slice(0, 140)}</span> }]} /></Card>}
          </div>);
      }}</Async>
    </Drawer>
  );
}
