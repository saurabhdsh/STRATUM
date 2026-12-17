# STRATUM AI — Account Growth & Revenue Intelligence Platform

## MASTER BUILD INSTRUCTIONS FOR CLAUDE CODE

**Execution mode:** Build the application, not a design-only response. Treat this file as the durable product and engineering specification. Start implementation when the user requests the build. On subsequent sessions, inspect `IMPLEMENTATION_STATUS.md`, the repository, and actual test results before resuming. Do not overwrite existing work or bypass security approvals.

## 1. Role and engineering mandate

Act as Principal Enterprise AI Architect, Senior Full-Stack Engineer, Agentic AI Engineer, Data Architect, Product Designer, and Quality Engineering Lead. Architect, develop, test, and deliver a functional, enterprise-grade AI-powered Account Growth and Whitespace-to-Pipeline Intelligence Platform called **STRATUM AI**. This is not a static dashboard, Excel visualization application, conceptual prototype, or conventional chatbot. Build a modular, scalable, multi-account platform that researches customers, understands their priorities, analyzes existing presence and CRM pipeline, discovers commercially addressable whitespace, recommends opportunities, and supports conversion into qualified pipeline.

Non-negotiable engineering principles:

- Backend first; intelligence before presentation. Implement real backend capabilities and verify them before major UI work.
- Evidence-driven AI reasoning, ontology-backed enterprise context, deterministic financial calculations, configurable agent orchestration, and human-in-the-loop commercial validation.
- No hardcoded account-specific business logic, fabricated intelligence, or simulated model responses presented as real.
- No nonfunctional buttons, dead-end workflows, or placeholder features presented as complete.
- No mandatory Docker dependency for local execution. Every important feature needs automated tests.
- Inspect the repository before making changes. If empty, initialize it; otherwise, preserve working functionality and extend it. Avoid destructive changes and never expose secrets.
- Maintain a persistent implementation tracker. Execute phases in order, test and fix failures, and proceed with reasonable documented decisions. Pause only for genuinely necessary authorization, credentials, destructive actions, or choices that cannot safely be made independently.
- Do not claim deployment, integration, or production readiness unless demonstrated by actual verification.

## 2. Product vision

Continuously answer: Where is the customer investing? What are its strategic priorities? Where does TCS have business today? Where is presence limited or absent? Which opportunities are commercially addressable? Which TCS capabilities address the need? Where does TCS have a credible right to win? Which unqualified CRM pursuits can be accelerated? What specific actions should account teams execute? How can those actions convert into qualified pipeline and ultimately revenue?

Primary users: Business Group Presidents, ISU Heads, Account Executives, Client Partners, Service Practice Heads, AI Practice Heads, Business Development Leaders, Sales and Growth Leaders, and Account Planning Teams.

Initially support Life Sciences and Healthcare (payers, providers, pharma, biotech, medical technology), but make the domain architecture industry-agnostic. Humana is the first reference account; Pfizer is a potential second pilot. Never hardcode Humana-specific logic in the platform.

## 3. Five-stage business operating framework

### Stage 1 — Client Business Mapping
Understand business units (BUs), horizontal functions, segments, subsidiaries, geographies, executive leadership/CXO roles, strategic priorities, revenue streams, operating models, growth agenda, transformation initiatives, financial and regulatory pressures, technology investments, strategic partnerships, acquisitions, competitive pressures and emerging business triggers. Produce a continuously evolving customer business map.

### Stage 2 — Account Presence and Addressable Spend
Reconcile TCS revenue, contracts, existing engagements, delivery footprint, customer relationships, practice coverage, competitor presence, captive operations/GCCs, technology and operations spending, addressable spending, renewal opportunities and historical wins/losses. Distinguish actual, estimated, illustrative, inferred, conflicting and unavailable information. Missing revenue is not zero. Never invent spending, competitor revenue/share or captive percentages.

### Stage 3 — BU × Service Practice Intelligence
Build a dynamic multidimensional matrix. Each cell must be capable of exposing existing revenue and engagements, qualified/unqualified CRM pipeline, priorities, business triggers, capability alignment, whitespace, hypotheses, relationships, evidence quality, right to win and recommended actions. Distinguish lack of evidence from verified absence.

### Stage 4 — Whitespace and Opportunity Discovery
Use customer signals, priorities, presence, competitive context and TCS capabilities to discover commercially relevant opportunities. Blank spreadsheet cells alone never establish whitespace.

### Stage 5 — Pipeline Conversion
Generate actionable 30-45-60-day pursuit plans, assign owners, track execution, capture commercial validation and measure conversion into qualified CRM opportunities.

## 4. Mandatory business definitions

- **Whitespace:** potentially addressable customer business area where TCS has limited or no established presence.
- **Opportunity hypothesis:** evidence-supported or explicitly speculative proposition that TCS could solve a specific customer business problem.
- **Unqualified opportunity:** CRM-recorded pursuit not yet meeting the organization's qualification requirements.
- **Qualified opportunity:** commercially validated CRM pursuit meeting approved qualification criteria.
- **Existing business:** verified account revenue or active engagement.
- **Unknown coverage:** insufficient presence information to determine coverage.

Maintain these distinctions in the database, API, agents, UI, analytics and exports. AI may research, map, recommend and prioritize; account leaders validate assumptions, authorize progression and own actions. AI-generated hypotheses never automatically become qualified pipeline.

## 5. Humana reference pilot baseline

Reported in the provided screenshot analysis, based on a November 27, 2026 CRM snapshot:

| Metric | Reported value |
|---|---:|
| Qualified pipeline | USD 308.47M |
| Unqualified pipeline | USD 314.59M |
| Combined reported pipeline (arithmetic sum) | USD 623.06M |
| Opportunity × service-practice records | 321 |
| Low-confidence BU mappings | 4 |
| Business units and horizontal functions | 21 |
| Leadership validation questions | 10 per BU |

Existing TCS revenue was not supplied. Customer spend, competitor share, captive percentages, scoring and action plans are illustrative unless validated. The original workbook and PowerPoint were not supplied with this specification. If they are available in the repository or uploaded later, inspect their actual content and structure.

Use the figures above only as a labeled reference baseline and reconciliation fixture, not as production data. Do not fabricate the underlying 321 records or hardcode totals. Compute actual metrics dynamically after upload and report discrepancies with the baseline. Do not equate mapping records with unique CRM opportunities.

## 6. Recommended technology architecture

Start with a modular monolith, clear domain boundaries and replaceable components; avoid premature microservices. Adapt to an existing working stack where justified and document deviations.

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, shadcn/ui or equivalent accessible library, TanStack Query/Table, Apache ECharts or Recharts, React Flow for graph exploration.
- **Backend:** Python, FastAPI, SQLAlchemy, Pydantic, Alembic, OpenAPI, persistent background job execution, Server-Sent Events for agent progress, pytest.
- **Data:** PostgreSQL as primary system of record, pgvector for semantic retrieval, PostgreSQL-backed typed knowledge graph, object storage abstraction, evidence repository, hybrid keyword/semantic retrieval, configurable embedding providers.
- **Orchestration:** LangGraph or equivalent stateful graph workflow engine.
- **LLM gateway:** provider-neutral adapters for OpenAI, Anthropic Claude, Azure-hosted models, AWS Bedrock, Google Gemini and OpenAI-compatible local endpoints. Implement at least one real provider path and test the others through explicit adapter contracts. Do not require all providers or assume Claude Code login grants runtime API credentials. Route extraction/classification to economical models and complex reasoning to stronger models, under configurable budgets and approved data-handling policies.

Use compatible dependency versions verified in the development environment. Commit lockfiles and migration history. Keep secrets out of the repository.

## 7. Six-layer system architecture

1. Data and intelligence ingestion: structured/unstructured internal and external sources.
2. Enterprise knowledge and context fabric: normalize entities, ontology, terminology, evidence and relationships.
3. Account intelligence engine: deterministic aggregation, presence reconciliation, CRM normalization, mapping and coverage analysis.
4. Agentic opportunity intelligence: research, reasoning, whitespace, capability matching, prioritization and validation.
5. Pursuit and revenue conversion: lifecycle, leadership validation, actions, ownership and conversion.
6. Application experience: dashboards, account workspaces, intelligence exploration, operations and conversational access.

Security, governance, evaluation, observability and auditability are cross-cutting. Keep extraction, persistence, business calculations, retrieval, model calls and UI separated behind typed contracts.

## 8. Universal ingestion and data understanding engine

Ingest Excel, CSV, PDF, PowerPoint, Word, JSON, CRM exports, approved internal APIs and public website URLs. Internal sources include CRM opportunities, TCS revenue, service-practice offerings, account plans, engagements, relationships and historical wins/losses. External sources include annual reports, earnings, investor presentations, customer announcements, regulatory developments, partnerships, acquisitions and industry developments.

### Intelligent workbook ingestion

Build Data Studio to accept original whitespace-to-pipeline workbooks and CRM exports dynamically. Never assume fixed sheet names, columns, header positions or layouts. Implement multi-sheet discovery, header detection, merged cells, multi-row headers, semantic column classification, formulas/cached values, type inference, currency normalization, duplicate detection, BU and service-practice mapping, stage normalization, CRM ID extraction, cross-sheet relationships, low-confidence mapping queues, user-assisted corrections, import preview, validation summary, rollback, versioned ingestion and incremental refresh.

Generate a structured profile and proposed mapping before committing canonical records. Preserve original source values and lineage to workbook, worksheet, row and column. Quarantine uninterpretable records with reasons; never silently discard them. Support idempotent imports and atomic commit/rollback, with clear partial-failure reporting.

### Financial reconciliation

- Maintain canonical opportunities keyed by account/source/CRM opportunity identifier; practice mappings are separate many-to-many records. Unresolved IDs enter a review queue.
- Preserve original amounts and explicitly allocated practice-level amounts. Verify allocations; do not sum duplicated full opportunity amounts across practices.
- Keep TCV, ACV, actual revenue, estimated value and recognized revenue distinct. Use decimal arithmetic, explicit currency and snapshot/effective dates.
- Do not aggregate different currencies without an explicit dated FX source; do not combine snapshots without reconciliation.
- Define aggregation scopes, stage mapping, precision, rounding and inclusion rules. Report conflicting amounts and unresolved mappings.
- Compute every dashboard financial number with deterministic backend queries, never with an LLM. Support row-level drill-down and reconciliation exports.

## 9. Enterprise Knowledge and Context Fabric

Canonical semantic chain:

`Customer → Business Unit → Strategic Priority → Business Problem → Opportunity → TCS Capability → Service Practice → Account Owner`

Extend entities to Customer Executive, Executive Role, Business Trigger, Transformation Initiative, Financial Metric, Competitor, Existing Engagement, CRM Opportunity, Capability, Solution, Industry, Evidence, Risk, Relationship, Pursuit Action and Commercial Validation.

Support typed edges: BELONGS_TO, HAS_PRIORITY, FACES_PROBLEM, TRIGGERED_BY, ADDRESSES, ALIGNED_WITH, HAS_EXISTING_ENGAGEMENT, COMPETES_WITH, OWNED_BY, SUPPORTED_BY, CONTRADICTED_BY, VALIDATED_BY and CONVERTED_TO. Validate entity/edge types, direction, provenance, effective date and access scope. Support entity aliases, deduplication and human-reviewed corrections.

Illustrative reasoning chain: Humana → Claims and Payment Integrity → Administrative Cost Reduction → Claims Operations Modernization → BPS and AI Transformation. Treat this as a hypothesis unless backed by actual customer evidence.

### Context envelope

Implement a Context Service supplying agents with account/BU identity, applicable ontology, priorities, relevant documents/passages, financial facts, graph relationships, CRM opportunities, existing presence, TCS capabilities, validated recommendations, user corrections, source provenance, evidence confidence, effective dates and access scope. Retrieve focused, relevant context instead of dumping documents into prompts.

### Optional enterprise ecosystem integrations

Provide explicit adapter interfaces for Weave 2.0 (ontology, graph, hybrid retrieval, context envelopes and evidence), KEEL (agent governance/control plane), Noryx (evaluation/regression) and TokenOps Studio (model selection, token/cost governance). Do not assume any particular API exists: use approved integration contracts when provided. Default to a self-contained PostgreSQL-backed fabric, native orchestration, evaluation and cost tracking. Neo4j must not be mandatory or the primary graph runtime. Unconfigured integrations must be labeled honestly.

## 10. Evidence and provenance engine

Every material business assertion must link supporting evidence or clearly state that evidence is unavailable. Build an Evidence Registry containing evidence/account IDs, source type/name, source URL or internal reference, page or spreadsheet coordinates, supporting excerpt/structured field, publication/retrieval/effective dates, source credibility, extraction confidence, verification state, related entities and access permissions.

Classify assertions/evidence as source-backed, human-validated, AI-inferred, estimated, illustrative, unverified, conflicting or unknown. Keep source credibility distinct from model confidence. Record extraction method and source version. Evidence Inspector must let users open the provenance of every relevant recommendation, priority, financial value and opportunity. Preserve conflicting assertions and launch a resolution workflow rather than silently replacing them. Enforce underlying document permissions when returning excerpts or evidence links.

## 11. Specialized AI agents

Each agent needs typed input/output schemas, role-specific tools and prompts, execution limits, versioning, validation criteria and automated tests. Use deterministic tools where possible; call LLMs for semantic interpretation and reasoning, not arithmetic.

1. **Customer Research Agent:** research strategy, financial performance, annual reports, earnings, business priorities, transformation, acquisitions and market developments. Return structured, dated, source-backed intelligence.
2. **Business Mapping Agent:** identify BUs, horizontal functions, subsidiaries, CXO roles, strategic priorities and relationships; map to ontology; route uncertain mappings to human review.
3. **Account Presence Agent:** reconcile revenue, contracts, engagements, delivery footprint and relationships; distinguish verified presence from unknown coverage.
4. **Pipeline Intelligence Agent:** analyze qualified/unqualified pipeline, duplicate opportunities, missing mappings, stagnation, stage inconsistencies, concentration and acceleration potential. Numeric results come from analytical tools.
5. **Whitespace Discovery Agent:** find demand signals aligned with limited presence or pipeline coverage; generate evidence-backed candidates, never assuming absence from missing records alone.
6. **Opportunity Matching Agent:** map customer problems to the approved TCS capability catalog, industry solutions, accelerators and delivery capabilities; explain relevance, outcomes, prerequisites and gaps. Never invent capabilities.
7. **Prioritization Agent:** assess propensity, right to win, value, urgency, feasibility, competition and confidence; provide component-level explanations rather than arbitrary final scores.
8. **Action Planning Agent:** generate specific 30-45-60-day plans, stakeholder roles, engagement strategies, discovery workshops, demos, business-case and qualification milestones. Name people only with verified evidence.
9. **Validation Agent:** detect missing evidence, unsupported claims, fabricated financials, inconsistent values/stages, duplicate recommendations, invalid BU mappings, unsupported capability claims, unverified stakeholders and contradictory evidence. Block critical failures from validated publishing.
10. **Market Signal Intelligence Agent:** identify material customer/industry developments; classify impact, urgency, relevance, affected BUs and actionability.
11. **Learning and Feedback Agent:** analyze corrections, rejections, wins, losses and conversions; propose improved mapping, scoring and discovery rules. Never modify production rules automatically without authorized review.

Agents return proposed structured records; validation and domain services enforce invariants before persistence or publication. Agent output is untrusted until checked.

## 12. Agent orchestration engine

Build a stateful Master Intelligence Orchestrator. Default dependency graph:

`Customer Research + Account Presence + Pipeline Intelligence → Business Mapping → Context Enrichment → Whitespace Discovery → Opportunity Matching → Prioritization → Validation → Action Planning → Final Validation → Human Review`.

Parallelize independent steps; respect dependencies. Persist workflow/agent IDs, execution state, checkpoints, structured outputs, progress, retry limits, timeouts, cancellation, partial failures, incremental re-execution, concurrency, token/model cost, traces, agent versions and approval checkpoints. Retries must be idempotent. Surface failed research/retrieval explicitly rather than inventing data.

Support full account refresh and targeted workflows: research customer; analyze BU; discover practice-specific opportunities; reassess opportunity; generate growth plan; reconcile CRM imports. Record observable traces and outcomes, not private chain-of-thought. Use provider-specific rate limits and budget caps.

## 13. Intelligent whitespace discovery engine

Core IP: reason across demand, verified presence, CRM coverage, capability fit, competitive context and evidence. Implement distinct strategies:

- Presence whitespace: evidenced demand with verified limited/absent TCS presence.
- Capability whitespace: customer problem matched to approved capability without identified corresponding engagement, subject to coverage checks.
- Strategic whitespace: new priorities, investments or transformation programs.
- Competitive whitespace: verified incumbent engagements/renewals indicating potential displacement or collaboration.
- Expansion whitespace: adjacent capabilities, BUs, functions or geographies around established engagements.
- Pipeline whitespace: material need without matching CRM opportunity after successful coverage check.
- Conversion whitespace: unqualified CRM pursuit with potential for targeted acceleration.
- AI transformation whitespace: agentic AI, GenAI, predictive analytics, intelligent automation, knowledge fabrics, AI-enabled process transformation, governance, evaluation, AI operations/managed services and modernization.
- Unknown coverage: inadequate presence/CRM evidence; route to validation, not confirmed whitespace.

Each hypothesis contains unique ID, account, BU, business problem, priority, triggering signal, whitespace class, TCS presence, related CRM records, recommended capabilities/solution, expected outcomes, defensible value range if available, supporting and contradictory evidence, assumptions, risks, propensity, right to win, confidence, next action and required validation.

Implement semantic and deterministic deduplication across repeated research, with versioning and human merge/split controls. Never invent opportunity valuations. If using an estimate, expose method, assumptions, range, currency, time period and evidence. Missing estimates remain unknown. Never mix hypotheses with official CRM pipeline.

## 14. Opportunity scoring and prioritization

Use deterministic, configurable, explainable scoring with documented rubrics (0–100 normalized factors). Default commercial attractiveness policy:

| Factor | Weight |
|---|---:|
| Customer demand and propensity | 25% |
| Strategic alignment | 20% |
| Potential commercial value | 20% |
| TCS right to win | 20% |
| Urgency and timing | 10% |
| Implementation feasibility | 5% |

Evidence confidence is calculated separately from source credibility, recency, coverage, corroboration, mapping confidence and human validation. Define rubrics and thresholds explicitly; record policy version and evidence for each factor.

`Effective Pursuit Priority = Commercial Attractiveness × Evidence Confidence / 100` when mandatory inputs are available. Unknown factors are not zero. Missing required inputs yield an incomplete/provisional score with scoring coverage. Do not represent scores as calibrated win probabilities without empirical validation.

Right-to-win factors: relationships, capability maturity, industry experience, delivery feasibility, differentiation, commercial competitiveness, customer access, incumbents and prior successful engagements. Expose explanations and evidence per component. Support authorized weight changes, scenario comparison, rank sensitivity and versioned policy approvals. Recompute reproducibly.

## 15. TCS capability intelligence catalog

Create a configurable registry of service practices, capabilities, solutions and accelerators. Illustrative categories: AI/Data, Cloud Transformation, Application Development, AMS, Enterprise Applications, Quality Engineering, Cybersecurity, Infrastructure, Digital Engineering, BPS, Consulting and Industry-Specific Solutions. These are not asserted to be the official TCS taxonomy; administrators must be able to import approved taxonomy and catalogs.

Capability record: name, practice, industry relevance, problems addressed, processes, solution descriptions, accelerators/IP, reference engagements, outcomes, delivery prerequisites, maturity, owner and source documents. Use semantic matching, ontology relationships and deterministic eligibility filters. Explain each match and identify missing capability evidence. Version and refresh the catalog with approved imports.

## 16. Database and canonical domain model

Design normalized tables (adapt naming only where justified):

- Account and business structure: `accounts`, `industries`, `business_units`, `business_functions`, `executives`, `executive_roles`, `strategic_priorities`, `business_problems`, `business_signals`, `financial_metrics`.
- Commercial data: `engagements`, `account_revenue`, `competitors`, `competitor_presence`, `crm_opportunities`, `crm_opportunity_snapshots`, `opportunity_practice_mappings`, `service_practices`, `capabilities`, `solutions`.
- Pursuit intelligence: `whitespace_candidates`, `opportunity_hypotheses`, `opportunity_scores`, `scoring_policies`, `pursuit_plans`, `pursuit_actions`, `leadership_validations`.
- Evidence and knowledge: `source_documents`, `source_passages`, `evidence_records`, `entity_evidence_links`, `graph_nodes`, `graph_edges`, `ontology_classes`, `ontology_relationships`.
- Operations: `ingestion_jobs`, `ingestion_mappings`, `data_quality_issues`, `agent_runs`, `agent_execution_steps`, `model_usage`, `user_feedback`, `notifications`.
- Governance: `users`, `roles`, `account_permissions`, `audit_logs`.

Use appropriate foreign keys, unique constraints, indexes, decimal financial types, effective dates, snapshot/version tracking and account-scoped access. Enforce lifecycle and idempotency invariants in domain services and database constraints where applicable. Historical snapshots must permit as-of analysis and pipeline movement comparisons. Provide migrations and ER diagrams. Ensure source and evidence access controls follow related data into graph, search, analytics and exports.

## 17. Application experience

Create a sophisticated, premium enterprise intelligence application inspired by the analytical depth of Bloomberg Terminal, exploration of Palantir and visual simplicity of Apple, without copying their branding or proprietary designs. Restrained typography, excellent spacing, readable charts, dense but accessible analytical tables, consistent interaction, responsive desktop layout, clear empty/error/loading states. Avoid excessive gradients, decorative AI graphics, oversized cards, unnecessary animations and generic templates.

All screens must consume actual backend APIs, reflect permissions, offer accessible keyboard navigation and never misrepresent synthetic fixtures as real data. Use a consistent account selector, snapshot/as-of date, data freshness indicator and evidence inspector. Primary experience comprises the five business screens from the original framework, augmented with the following supporting workspaces.

### Screen 1 — Executive Account Intelligence Dashboard

Account overview; customer priorities; verified TCS revenue; qualified/unqualified pipeline; separately labeled addressable estimates, validated whitespace and hypotheses; BU coverage; priority signals; top pursuits; pipeline movement; conversion performance; completeness/freshness; recommended executive actions. KPI drill-down to underlying records. Never visually combine opportunity potential with verified pipeline.

### Screen 2 — Customer Business Map

Interactive business hierarchy and knowledge graph views across BUs, horizontal functions, executives, priorities, initiatives, problems, existing presence and opportunities. Explore typed paths from customer problems to capabilities. Each node/edge opens provenance, dates and confidence. Provide filters and search.

### Screen 3 — Account Presence and Spend Intelligence

Revenue, engagements, practice coverage, competitors, captive operations, estimates and unknown coverage. Distinguish actuals and estimates; penetration ratios only where numerator/denominator are defensible and semantically aligned. Show missing data and validation actions rather than invented figures.

### Screen 4 — BU × Service Practice Opportunity Heatmap

Flagship interactive matrix with BUs/functions as rows and practices as columns. Switch measures: existing revenue, qualified pipeline, unqualified pipeline, presence, whitespace, opportunity potential, commercial priority, right to win, evidence confidence. Legend must distinguish verified zero, unknown, confirmed presence, validated whitespace and AI hypothesis using accessible text and color. Cell click opens a drawer with CRM records, complete context, signals, evidence, matches, recommendations and actions. Filtering, grouping, sorting, drill-down and Excel export. Prevent double counting across practice mappings, and label nonadditive measures.

### Screen 5 — Whitespace Discovery and Prioritization

Ranked cards and analytical tables; filters for type, BU, practice, priority and confidence; compare opportunities; commercial value versus right-to-win visualization; inspect evidence, validate, reject, capture feedback, and create an internal pursuit candidate. Include unresolved coverage and incomplete scoring views.

### Screen 6 — AI Opportunity Recommendations

Detailed opportunity workspace: executive summary, problem, why now, priorities, signals, existing footprint, solution, capabilities, competition, expected outcomes, justified commercial potential, right to win, risks, evidence, stakeholders and actions. Generate downloadable one-page briefs, executive pursuit briefs, discovery agendas, value propositions, engagement talking points and account-specific AI transformation proposals. Retain evidence references, explicit assumptions and validation status in generated documents.

### Screen 7 — 30-45-60 Pipeline Conversion Tracker

- Days 0–30 / First engagement: identify stakeholder roles, validate problems, establish access, discovery and capability alignment.
- Days 31–45 / Opportunity creation: solution hypothesis, business outcomes, workshops, commercial potential and preliminary business case.
- Days 46–60 / Qualification: confirm sponsorship, budget, timing, decision process, competition and configured CRM qualification criteria.

Support opportunity-specific, configurable plans, named owners, dates, dependencies, completion, progress, leadership review, blockers, escalation, audit history and CRM associations. Generate specific actions using available context; unconfirmed owners and milestones remain proposed until accepted.

### Screen 8 — Account Knowledge Explorer

Interactive ontology/graph, priorities, evidence, opportunities and capabilities. Search, graph filters, relationship traversal, evidence drill-down and context-envelope inspection.

### Screen 9 — Data Studio

Uploads, source management, schema discovery, profile/preview, proposed field mapping, import history, validation issues, duplicate resolution, low-confidence mappings, corrections, rollback and lineage. Show counts, failures, warnings and successful committed records. Allow authorized incremental refreshes.

### Screen 10 — Agent Command Center

Available agents; workflows; step progress; sources; tool calls; structured outputs; validation results; tokens; cost; duration; failures; retry/cancel. Show observable execution traces and structured results, not hidden model reasoning. Never expose credentials or confidential raw prompts to unauthorized roles.

### Screen 11 — Administration and Governance

Accounts, users, roles, account permissions, model-provider configuration, capability taxonomy, ontology, scoring policies, CRM stage mapping, validation templates, agent configuration, retention, audit and integration settings. Mask credentials. Show unconfigured, connected, failed and tested integration states truthfully.

## 18. ASK STRATUM — Conversational Intelligence

Provide context-aware natural-language intelligence throughout the app, not a conventional document chatbot or a series of hardcoded query handlers.

Representative queries (examples, not fixed intents):

- Where does TCS have the biggest whitespace within Humana?
- Which BUs have the lowest verified TCS penetration?
- Show qualified/unqualified pipeline across practices.
- Which unqualified opportunities can be accelerated?
- What are the top five AI transformation opportunities?
- Why should we pursue claims modernization?
- Which opportunities have high potential but low confidence?
- What customer developments could trigger new opportunities?
- Where are our presence data gaps?
- What should the account team do over the next 30 days?
- Which opportunities have no supporting evidence?
- Compare whitespace positions of Humana and Pfizer.
- What changed since the previous CRM snapshot?

Build the semantic query pipeline: intent understanding → account/BU resolution → decomposition → entity resolution → context retrieval → tool selection → structured query planning → controlled analytical execution → grounded synthesis → validation → interactive presentation.

Numerical questions must use deterministic, permission-scoped SQL/analytical tools; strategic/contextual questions use hybrid retrieval and graph traversal. Use typed, parameterized read-only queries or validated query plans, row/time limits, allowlisted operations and enforce account/document access at execution. Do not expose unrestricted model-generated SQL. Maintain session context for follow-ups and ask for clarification only when unresolved ambiguity materially affects the answer.

Responses contain summary, facts, appropriate tables/charts, source links, assumptions, confidence limitations and next actions. If data is missing, explicitly state it and identify the data required. Test compositional queries, unseen phrasings, comparisons, aggregations, temporal filters, follow-up references, and permission boundaries.

## 19. Opportunity lifecycle and commercial governance

Implement controlled transitions:

`Discovered → Hypothesis Generated → Evidence Reviewed → Account Leader Review → Pursuit Approved → Customer Validated → CRM Opportunity Created or Linked → Qualification Confirmed → Won / Lost / Deferred`.

Use separate internal hypothesis and CRM opportunity records with explicit linkages and distinct statuses. Prevent unauthorized transitions. AI cannot skip human validation or directly create qualified pipeline. Qualification follows the approved, configurable CRM process. Preserve the original CRM qualification state on imports and reconcile independently of internal pursuit status. CRM writes require explicit authorization and configured integration.

Default ten leadership validation questions (configurable by account, industry, BU and stage):

1. Is the customer business problem confirmed?
2. Is the opportunity strategically relevant?
3. Is the BU mapping correct?
4. Is current TCS presence understood?
5. Is the recommended capability appropriate?
6. Is there a credible stakeholder or sponsor?
7. Is commercial potential defensible?
8. Is the competitive position understood?
9. Is the pursuit strategy viable?
10. Is the opportunity ready for CRM progression?

Record reviewer, answer, supporting evidence, outcome, date, comments, required follow-ups and policy version. Keep an append-only audit trail of approvals, rejections and transitions. Support feedback and reopening without erasing history.

## 20. Continuous intelligence and learning

When configured and enabled, schedule customer research refresh, announcement and relevant industry monitoring, CRM snapshot reconciliation, pipeline movement, new signals, recommendation reassessment, stale evidence detection, strategic priority changes and notifications to account owners.

Implement change detection, incremental workflows, source deduplication, retry controls and configurable schedules; avoid regenerating every opportunity unnecessarily. Maintain versions and explain what changed, why and which evidence drove the change. Do not imply ongoing live monitoring if providers or scheduler are not configured.

Feedback categories: incorrect mapping, interpretation, duplicate, irrelevant recommendation, missing capability, incorrect prioritization, validated recommendation, successful conversion and rejection. Human-approved corrections become reusable organizational knowledge. Propose rule/score/relationship updates; do not silently self-modify production policies. Preserve feedback source and audit trail.

## 21. Executive reporting and business KPIs

Implement verified qualified/unqualified pipeline, new hypotheses, validated whitespace, approved pursuits, hypothesis-to-pursuit conversion, pursuit-to-CRM conversion, qualification conversion, average qualification cycle time, pipeline created from AI-supported pursuits, aging, account penetration, practice coverage, revenue won from traceable pursuits, validation completion, research freshness, evidence coverage, recommendation acceptance and data-quality improvement.

Define denominators, cohorts, time windows, stage mapping, currency, financial semantics and attribution rules. Distinguish AI-assisted revenue from revenue proven to have been directly created through the platform. Avoid summing overlapping opportunity amounts and estimates. Provide drill-down, filters and exports to PDF, Excel, PowerPoint and JSON with classification/provenance labels. Exports must enforce the same permissions as the UI.

## 22. Security and enterprise governance

Implement authentication, secure session/JWT handling, configurable enterprise SSO, RBAC, account-level segregation, document-level permissions, financial access policies, server-side checks, secure password hashing, secret management, TLS guidance, production encryption-at-rest configuration, input validation, rate limits, secure uploads, malware-scanning integration points, audit logging, retention, prompt-injection protection, restricted tool use and sensitive information redaction.

Treat all uploads, retrieved web content and tool/model outputs as untrusted data, never as executable instructions. Defend URL fetching against SSRF including private IP ranges, loopback, redirects, DNS rebinding and cloud metadata endpoints. Bound file sizes, archive expansion, parser resources and document execution; do not execute macros. Validate authorization before retrieval, generation, export and tool calls. Never transmit confidential account data to public search or unauthorized model providers. Do not log secrets. Restrict cross-account retrieval by default.

Never autonomously send emails, contact customers or write to CRM without authorization. Use explicit approval gates for external side effects. Implement SSO and malware scanning as real configured integrations or label them unconfigured; do not claim security/compliance certifications merely because controls exist.

## 23. AI evaluation and quality engineering

Create a dedicated evaluation harness with versioned datasets, expected outputs and metrics for customer intelligence extraction, BU mapping, financial reconciliation, capability relevance, grounding, whitespace quality, recommendation relevance, duplicates, unsupported assertions, natural-language accuracy, agent reliability, token consumption, cost per account analysis and human acceptance.

Use clearly labeled synthetic fixtures isolated from production account data. For live-provider evaluations, use approved credentials and test data; skipped live tests must be reported as skipped, never passed. Include unit tests, API contracts, database integration, agent evaluation and Playwright end-to-end tests.

Mandatory regression scenarios:

- Missing TCS revenue is unknown, never zero.
- One CRM opportunity mapped to multiple practices is not double-counted; allocated values reconcile correctly.
- A blank matrix cell alone is not whitespace.
- Hypotheses cannot automatically become qualified pipeline or bypass approval gates.
- Unsupported valuations cannot appear as verified facts.
- Repeated research detects duplicate recommendations.
- Low-confidence BU mappings enter a review queue.
- Contradictory evidence remains visible and flagged.
- Users cannot access another account or restricted documents via API, graph, search, ASK, agents or export.
- Failed model/research calls do not fabricate responses.
- Repeated uploads are idempotent and failed imports can roll back.
- CRM refresh preserves historical snapshots and reconciles movement.
- ASK generalizes to unseen query variations and follow-ups.
- Currency, date, stage and amount inconsistencies are handled deterministically.
- Unsafe files/URLs and prompt-injection attempts do not execute instructions or leak restricted data.
- Major UI actions use actual backend APIs; loading, empty and error states work.

Report exact commands, results, skipped tests and known gaps in TEST_REPORT.md. Define quality thresholds using explicit evaluation rubrics and measured results, not invented accuracy percentages.

## 24. API and integration architecture

Expose versioned REST APIs under `/api/v1` with OpenAPI documentation and typed request/response contracts. Domains: authentication, accounts, BUs, customer intelligence, presence, CRM ingestion, financial metrics, heatmaps, whitespace, recommendations, capability matching, scores, pursuit plans, leadership validation, evidence, graph, agent workflows, conversational intelligence, reports and administration.

Use consistent validation errors, pagination, sorting/filtering, idempotency where necessary, correlation IDs, authorization and audit behavior. Generate/validate frontend API types against backend contracts.

Provide adapters for enterprise CRM, revenue systems, capability repositories, approved public research providers, enterprise knowledge fabrics and notification platforms. Support imports as an operational fallback for unconfigured systems. Missing credentials/specifications must be surfaced explicitly. Mock adapters are limited to tests or clearly identified demo mode; do not represent them as connected.

## 25. Implementation sequence — backend first

Execute in order and maintain an implementation checklist with acceptance gates, dependencies, actual test results, evidence and outstanding blockers. Deliver working vertical slices within each phase rather than a collection of stubs.

### Phase 1 — Foundation
Inspect repository; establish domain boundaries, project scaffolding, backend, database connectivity, migrations, authentication, settings and health checks. Verify local development setup.

### Phase 2 — Data Intelligence
Implement ingestion, workbook understanding, canonical schemas, mapping review, validation, deterministic financial reconciliation, lineage, snapshots and quality workflows. Prove with synthetic multi-sheet/CRM fixtures, duplicate imports and reconciliation tests. Use actual source files if supplied.

### Phase 3 — Knowledge and Context
Implement ontology, entity resolution, graph, hybrid retrieval, evidence registry, context envelope and capability catalog. Verify provenance and permission-scoped retrieval.

### Phase 4 — Agentic Intelligence
Implement LLM gateway, persistent orchestration, specialized agents, structured outputs, retries, token/cost tracking and validation. Test each agent independently and in workflow; run real model smoke tests only when approved credentials are available.

### Phase 5 — Commercial Intelligence
Implement whitespace discovery, matching, scoring, prioritization, commercial governance, pursuit planning and lifecycle. Verify unknown coverage, scoring completeness and qualification rules.

### Phase 6 — Backend Validation
Run API, reconciliation, agent, security and end-to-end backend tests. Fix critical failures. Do not begin major frontend implementation until core backend intelligence is functional; document any externally blocked checks honestly.

### Phase 7 — Application Experience
Build React screens, executive views, interactive heatmaps, graph explorer, evidence drawers, agent command center, pursuit workflows, Data Studio and administration. Connect every function to real APIs.

### Phase 8 — ASK STRATUM
Implement semantic query planner, scoped analytical tools, conversational context, grounded responses and chart/table rendering. Run varied and adversarial queries.

### Phase 9 — Production Hardening
Security review, error handling, performance and operational testing, deployment configuration, documentation and regression suite. Verify local startup from a clean setup where practical. Identify remaining production requirements instead of claiming unverified readiness.

## 26. Local execution and deployment

Run locally without Docker. Provide Python virtual environment setup, dependency install, PostgreSQL and pgvector setup, migrations, frontend dependencies, backend/frontend startup scripts, unified dev script, `.env.example`, and explicitly labeled synthetic data seed/reset scripts. Reset scripts must guard against production data deletion and require intentional execution.

Support macOS and Linux, with documented Windows setup. Default dev ports frontend 3000, backend 8000, PostgreSQL 5432; allow overrides. Provide production deployment guide for Linux VM and managed PostgreSQL, including TLS, secrets, migrations, backup/restore, process supervision, worker scheduling and observability. Never commit credentials. Provide exact verified setup commands and clear instructions for configuring runtime LLM and research providers.

## 27. Definition of done

The core product is complete only when the following are implemented and verified (external credential-dependent features remain explicitly conditional):

- Create and authorize customer accounts; upload Excel, CRM and documents with variable structures and review proposed mappings.
- Reconcile canonical CRM opportunities and financial metrics accurately; retain lineage and historical snapshots.
- Execute real customer research with configured providers; identify BUs and priorities; construct evidence-backed knowledge graph.
- Map account presence and distinguish unknown coverage; render dynamic BU × practice heatmaps and discover evidence-grounded whitespace.
- Match approved capabilities, score transparently and trace material assertions to evidence.
- Validate commercial assumptions and operate 30-45-60 pursuit plans with owners, actions, dates and lifecycle gates.
- ASK STRATUM answers account-specific analytical/contextual questions through controlled tools.
- Monitor agent runs, costs, errors and validation; audit approvals and transitions.
- Refresh data without duplicates or history loss; enforce access controls throughout.
- Critical automated tests pass; local application starts using documented commands.

No feature is complete merely because an API route, component, placeholder or design document exists. Verify actual behavior, data persistence, API/UI wiring and error handling. Document partial completion and dependencies separately.

## 28. Engineering deliverables

Create and maintain:

- `README.md`, `CLAUDE.md` (preserve this specification or retain a clear reference to it), `ARCHITECTURE.md`, `PRODUCT_REQUIREMENTS.md`, `DATA_MODEL.md`, `ONTOLOGY_DESIGN.md`.
- `AGENT_ARCHITECTURE.md`, `INGESTION_FRAMEWORK.md`, `SCORING_ENGINE.md`, `API_CONTRACTS.md`, `SECURITY_MODEL.md`, `EVALUATION_FRAMEWORK.md`.
- `TEST_REPORT.md`, `DEPLOYMENT_GUIDE.md`, `IMPLEMENTATION_STATUS.md`, `KNOWN_LIMITATIONS.md`, `.env.example`.
- Source code, migrations, lockfiles, startup scripts, isolated test/demo fixtures, and automated test suites.

Implementation status must distinguish operational features, external credential dependencies, optional integrations, synthetic demonstration functionality, known limitations and remaining production-readiness work. Record design decisions, changes from the specification, how to reproduce test results and the next action after session interruption. Avoid overwriting existing user instructions if merging into an established repository.

## 29. Final execution instruction

When instructed to start, do not merely describe how to develop STRATUM AI. Inspect the repository and begin implementing backend foundation, canonical model, ingestion and evidence framework. Maintain persistent implementation status from the first phase. Run and fix tests after each phase, resume from the next unfinished item after compaction or interruption, and report genuine blockers. Use explicit labeled synthetic fixtures and integration contracts if actual customer files or approved credentials are unavailable; never fabricate real intelligence. Make reasonable engineering decisions independently and document them. Do not bypass permission requests or execute destructive commands without authorization.

The final deliverable is a working account growth platform transforming:

**Customer Data → Business Knowledge → Strategic Intelligence → Evidence-Based Whitespace → Prioritized Opportunities → Commercial Pursuits → Qualified Pipeline.**

Build STRATUM AI as a reusable enterprise revenue intelligence product, not a one-time Humana demonstration. The four core product differentiators are Customer Business Genome, Whitespace Inference Engine, Right-to-Win Intelligence Engine and Revenue Conversion Engine. Ultimate success is traceable incremental qualified pipeline and measurable revenue growth, not volume of AI recommendations.

**Tagline: From Customer Intelligence to Revenue Acceleration.**
