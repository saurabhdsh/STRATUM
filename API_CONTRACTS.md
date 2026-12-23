# STRATUM AI — API Contracts

- **Base path:** `/api/v1`. The OpenAPI document is at `/api/v1/openapi.json` and interactive docs at `/api/v1/docs` (hidden in production unless enabled).
- **Frontend types** are generated from this schema (`npm run gen:api` → `frontend/src/api/schema.d.ts`). The TypeScript build fails if the UI calls a path that does not exist.

## Conventions

- **Auth:** `POST /auth/login` returns a bearer JWT. Send `Authorization: Bearer <token>` on all other calls.
- **Account scoping:** account resources live under `/accounts/{account_id}/…`. With no grant the API returns **404**, not 403, so it does not reveal that the account exists. An insufficient access level returns 403. Financial endpoints without `financial_access` return 403 `forbidden` ("Financial data access is not granted for this account").
- **Errors:** every error uses a consistent envelope:
  ```json
  {"error": {"code": "snake_case_code", "message": "human readable", "details": {}, "correlation_id": "uuid"}}
  ```
  Examples: `validation_error` (422), `not_found`, `forbidden`, `transition_blocked` (409), `approval_blocked` (409), `data_policy_violation` (403), `rate_limited` (429), `internal_error` (500, no internals).
- **Correlation:** send or receive `x-correlation-id`. The same ID appears in audit rows.
- **Pagination:** list endpoints that can grow accept `limit`/`offset` and return `{total, items, …}` (e.g. hypotheses, ingestion issues, pipeline opportunities). Hard caps are enforced server-side.
- **Idempotency:**
  - Committing an identical file with an identical mapping is an idempotent replay (`idempotent_replay: true`).
  - Re-running whitespace discovery updates existing records with a version bump instead of duplicating them.
  - Graph sync is keyed by `(class, ref_id)`.
- **As-of:** pipeline endpoints accept `as_of=YYYY-MM-DD` and echo the snapshot `scope` used.
- **Labelling:** hypothesis payloads carry `record_type` and `label: "AI hypothesis - not CRM pipeline"`. Financial payloads carry currency maps and are never summed across currencies. Scores carry `note: not a calibrated win probability`.
- **Async:** `POST /accounts/{id}/agents/runs` returns **202** with the run. Progress is available from `GET …/runs/{run_id}` or the SSE stream `GET …/runs/{run_id}/events` (events `progress`, `done`).
- **Exports:** require the `export` permission, apply UI-equivalent filtering and are audited.

## Endpoints

<!-- GENERATED:START -->
_146 operations, generated from the live OpenAPI schema (`/api/v1/openapi.json`)._

### ASK STRATUM

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/ask` | Ask |
| GET | `/api/v1/ask/sessions` | Sessions |
| GET | `/api/v1/ask/sessions/{session_id}` | Session |
| GET | `/api/v1/ask/tools` | Tools |

### account presence

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/presence/competitors` | Competitor presence records for this account (see /accounts/{id}/competitors/landscape for the full view). |
| POST | `/api/v1/accounts/{account_id}/presence/competitors` | Add Competitor |
| GET | `/api/v1/accounts/{account_id}/presence/coverage` | Coverage |
| GET | `/api/v1/accounts/{account_id}/presence/engagements` | Engagements |
| POST | `/api/v1/accounts/{account_id}/presence/engagements` | Create Engagement |
| GET | `/api/v1/accounts/{account_id}/presence/revenue` | Revenue |
| POST | `/api/v1/accounts/{account_id}/presence/validate` | Validate |

### accounts

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts` | List Accounts |
| POST | `/api/v1/accounts` | Create a customer account (e.g. Humana, Pfizer). The creating user is granted lead + financial access so the |
| GET | `/api/v1/accounts/{account_id}` | Get Account |
| PATCH | `/api/v1/accounts/{account_id}` | Patch Account |
| GET | `/api/v1/accounts/{account_id}/business-units` | List Bus |
| POST | `/api/v1/accounts/{account_id}/business-units` | Create Bu |
| PATCH | `/api/v1/accounts/{account_id}/business-units/{bu_id}` | Update Bu |
| GET | `/api/v1/accounts/{account_id}/permissions` | List Permissions |
| PUT | `/api/v1/accounts/{account_id}/permissions` | Grant Permission |
| DELETE | `/api/v1/accounts/{account_id}/permissions/{user_id}` | Revoke Permission |

### administration

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/admin/audit` | Audit Log |
| GET | `/api/v1/admin/integrations` | Integrations |
| POST | `/api/v1/admin/integrations/{name}/test` | Tests LLM providers with a tiny non-confidential call. Other integrations report not_testable until contracts exist. |
| GET | `/api/v1/admin/schedules` | Schedules |
| POST | `/api/v1/admin/schedules` | Continuous intelligence schedules. Runs only when the worker is enabled; LLM steps still require a configured provider. |
| GET | `/api/v1/admin/stage-mappings` | Stage Mappings |
| POST | `/api/v1/admin/stage-mappings` | Upsert Stage Mapping |
| GET | `/api/v1/admin/validation-templates` | Templates |
| POST | `/api/v1/admin/validation-templates` | New template version (configurable by account, industry, BU and stage). Earlier versions remain for audit. |
| GET | `/api/v1/users` | List Users |
| POST | `/api/v1/users` | Create User |
| GET | `/api/v1/users/roles` | Roles |
| PATCH | `/api/v1/users/{user_id}` | Update User |

### agents

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/agents/runs` | List Runs |
| POST | `/api/v1/accounts/{account_id}/agents/runs` | Start |
| GET | `/api/v1/accounts/{account_id}/agents/runs/{run_id}` | Get Run |
| POST | `/api/v1/accounts/{account_id}/agents/runs/{run_id}/cancel` | Cancel |
| GET | `/api/v1/accounts/{account_id}/agents/runs/{run_id}/events` | Server-Sent Events: step status snapshots until the run reaches a terminal state. |
| POST | `/api/v1/accounts/{account_id}/agents/runs/{run_id}/resume` | Resume |
| GET | `/api/v1/accounts/{account_id}/agents/usage` | Usage |
| GET | `/api/v1/agents` | Agent Catalog |

### authentication

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/auth/login` | Login |
| GET | `/api/v1/auth/me` | Me |

### capability catalog

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/catalog/capabilities` | Capabilities |
| POST | `/api/v1/catalog/capabilities` | Create Capability |
| POST | `/api/v1/catalog/import` | Import an approved catalog: {"version": "...", "replace_illustrative": bool, "practices": [{name, code, category, aliases, |
| GET | `/api/v1/catalog/offerings` | TCS offerings: platforms/IP, accelerators, solutions and engagement formats (e.g. Immersion Day). |
| POST | `/api/v1/catalog/offerings` | Create Offering |
| PATCH | `/api/v1/catalog/offerings/{offering_id}` | Update Offering |
| GET | `/api/v1/catalog/practices` | Practices |
| PATCH | `/api/v1/catalog/practices/{practice_id}` | Update Practice |

### competitive intelligence

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/competitors/landscape` | Landscape |
| POST | `/api/v1/accounts/{account_id}/competitors/presence` | Add Presence |
| DELETE | `/api/v1/accounts/{account_id}/competitors/presence/{pid}` | Delete Presence |
| PATCH | `/api/v1/accounts/{account_id}/competitors/presence/{pid}` | Update Presence |
| GET | `/api/v1/accounts/{account_id}/offerings/coverage` | Where each TCS offering is positioned in this account: AI opportunity hypotheses (not CRM pipeline) matched to the offering, |
| GET | `/api/v1/competitors` | Competitor registry: names and aliases only (no facts asserted). origin: reference_list / crm_import / user. |
| POST | `/api/v1/competitors` | Add To Registry |

### crm ingestion

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/ingestion/fields` | Canonical Fields |
| GET | `/api/v1/accounts/{account_id}/ingestion/issues` | Issues |
| POST | `/api/v1/accounts/{account_id}/ingestion/issues/{issue_id}/resolve` | Resolve |
| GET | `/api/v1/accounts/{account_id}/ingestion/jobs` | List Jobs |
| GET | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}` | Get Job |
| POST | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/commit` | Commit |
| PUT | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/mappings/{sheet_name}` | Update Mapping |
| POST | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/preview` | Preview |
| GET | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/quarantine` | Quarantine |
| POST | `/api/v1/accounts/{account_id}/ingestion/jobs/{job_id}/rollback` | Rollback |
| POST | `/api/v1/accounts/{account_id}/ingestion/uploads` | Upload |

### customer intelligence

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/intelligence/{kind}` | List Kind |
| POST | `/api/v1/accounts/{account_id}/intelligence/{kind}` | Create Kind |
| PATCH | `/api/v1/accounts/{account_id}/intelligence/{kind}/{item_id}` | Update Kind |

### evidence & documents

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/documents` | List Documents |
| POST | `/api/v1/accounts/{account_id}/documents` | Upload Document |
| POST | `/api/v1/accounts/{account_id}/documents/from-url` | Fetch an approved public URL (SSRF-hardened) and register it as an external source document. |
| GET | `/api/v1/accounts/{account_id}/documents/{document_id}/passages` | Passages |
| GET | `/api/v1/accounts/{account_id}/evidence` | List Evidence |
| POST | `/api/v1/accounts/{account_id}/evidence` | Create Evidence |
| GET | `/api/v1/accounts/{account_id}/evidence-conflicts` | Conflicts |
| POST | `/api/v1/accounts/{account_id}/evidence-conflicts/{conflict_id}/resolve` | Resolve Conflict |
| GET | `/api/v1/accounts/{account_id}/evidence/{evidence_id}` | Get Evidence |
| GET | `/api/v1/accounts/{account_id}/search` | Search |

### health

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/health` | Health |
| GET | `/api/v1/health/ready` | Ready |

### ingestion samples

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/accounts/{account_id}/ingestion/samples/{sample_id}` | Profile a labelled synthetic sample onto the selected account. Preview and commit remain explicit. |
| GET | `/api/v1/ingestion/samples` | Samples |
| GET | `/api/v1/ingestion/samples/{sample_id}` | Download Sample |

### knowledge graph & context

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/knowledge/context` | Context |
| GET | `/api/v1/accounts/{account_id}/knowledge/graph` | Graph |
| GET | `/api/v1/accounts/{account_id}/knowledge/graph/duplicates` | Duplicates |
| POST | `/api/v1/accounts/{account_id}/knowledge/graph/edges` | Create Edge |
| POST | `/api/v1/accounts/{account_id}/knowledge/graph/merge` | Merge |
| GET | `/api/v1/accounts/{account_id}/knowledge/graph/nodes/{node_id}` | Node |
| GET | `/api/v1/accounts/{account_id}/knowledge/graph/paths` | Paths |
| POST | `/api/v1/accounts/{account_id}/knowledge/graph/sync` | Sync |
| GET | `/api/v1/accounts/{account_id}/knowledge/ontology` | Ontology |

### pilot

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/reports/whitespace-pipeline` | Five-stage Whitespace → Pipeline workspace computed from live account records. |
| POST | `/api/v1/pilot/humana` | Create or refresh the Humana reference account: payer taxonomy and labelled story inputs. Does not fabricate CRM rows. |

### pipeline & financial metrics

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/pipeline/baselines` | Baselines |
| GET | `/api/v1/accounts/{account_id}/pipeline/by/{dimension}` | By Dimension |
| GET | `/api/v1/accounts/{account_id}/pipeline/export.csv` | Row-level reconciliation export (one row per opportunity x practice mapping) with lineage. |
| GET | `/api/v1/accounts/{account_id}/pipeline/matrix` | Matrix |
| GET | `/api/v1/accounts/{account_id}/pipeline/movement` | Movement |
| GET | `/api/v1/accounts/{account_id}/pipeline/opportunities` | Opportunities |
| POST | `/api/v1/accounts/{account_id}/pipeline/reconcile` | Body: {"baseline_id": "<fixture id>"} or {"baseline": {...}}. |
| GET | `/api/v1/accounts/{account_id}/pipeline/snapshots` | Snapshots |
| GET | `/api/v1/accounts/{account_id}/pipeline/summary` | Summary |

### pursuits & governance

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/feedback` | List Feedback |
| POST | `/api/v1/accounts/{account_id}/feedback` | Feedback |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/crm-links` | Link Crm |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/leadership-validations` | Leadership Validation |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/plans` | Create Plan |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/transition` | Transition |
| GET | `/api/v1/accounts/{account_id}/hypotheses/{hid}/transitions/allowed` | Allowed |
| GET | `/api/v1/accounts/{account_id}/hypotheses/{hid}/validation-template` | Template |
| GET | `/api/v1/accounts/{account_id}/learning-proposals` | Proposals |
| POST | `/api/v1/accounts/{account_id}/learning-proposals/{pid}/review` | Authorized human review. Only approved bu_alias proposals change data; other proposal types are advisory. |
| GET | `/api/v1/accounts/{account_id}/plans` | List Plans |
| GET | `/api/v1/accounts/{account_id}/plans/{pid}` | Get Plan |
| PATCH | `/api/v1/accounts/{account_id}/plans/{pid}` | Update Plan |
| POST | `/api/v1/accounts/{account_id}/plans/{pid}/actions` | Add Action |
| PATCH | `/api/v1/accounts/{account_id}/plans/{pid}/actions/{aid}` | Update Action |

### reports & exports

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/reports/briefs/{hid}.{fmt}` | Executive pursuit brief retaining evidence references, assumptions and validation status. Built deterministically from records. |
| GET | `/api/v1/accounts/{account_id}/reports/cp-readiness` | CP/PMO data contract checklist: pre-filled vs automated vs required, with live account state. |
| GET | `/api/v1/accounts/{account_id}/reports/hypotheses.{fmt}` | Export Hypotheses |
| GET | `/api/v1/accounts/{account_id}/reports/kpis` | Kpis |
| GET | `/api/v1/accounts/{account_id}/reports/kpis.json` | Export Kpis |

### whitespace & opportunities

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/accounts/{account_id}/hypotheses` | List Hypotheses |
| POST | `/api/v1/accounts/{account_id}/hypotheses` | Human-authored hypothesis (origin=human). Still subject to evidence review and lifecycle gates. |
| GET | `/api/v1/accounts/{account_id}/hypotheses/compare` | Compare |
| GET | `/api/v1/accounts/{account_id}/hypotheses/{hid}` | Get Hypothesis |
| PATCH | `/api/v1/accounts/{account_id}/hypotheses/{hid}` | Update Hypothesis |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/merge` | Merge |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/score` | Score One |
| GET | `/api/v1/accounts/{account_id}/hypotheses/{hid}/scores` | Score History |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/split` | Undo a duplicate marking (human split control). |
| POST | `/api/v1/accounts/{account_id}/hypotheses/{hid}/validate` | Validate One |
| POST | `/api/v1/accounts/{account_id}/scores/recompute` | Recompute |
| POST | `/api/v1/accounts/{account_id}/scores/scenario` | Scenario |
| GET | `/api/v1/accounts/{account_id}/whitespace/candidates` | Candidates |
| POST | `/api/v1/accounts/{account_id}/whitespace/candidates/{cid}/status` | Candidate Status |
| POST | `/api/v1/accounts/{account_id}/whitespace/discover` | Discover |
| GET | `/api/v1/scoring/policies` | Policies |
| POST | `/api/v1/scoring/policies` | Propose |
| POST | `/api/v1/scoring/policies/{pid}/approve` | Approve |
<!-- GENERATED:END -->
