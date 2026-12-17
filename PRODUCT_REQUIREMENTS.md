# STRATUM AI — Product Requirements (traceability)

The full requirements are in [CLAUDE.md](CLAUDE.md), which is authoritative. This document maps each requirement area to where it is implemented and how it is verified. Status: ✅ implemented and verified · ◐ implemented with a stated limitation · ⛔ requires external input (see KNOWN_LIMITATIONS).

## Five-stage operating framework

| Stage | Capability | Where | Status |
|---|---|---|---|
| 1 Client business mapping | BUs/functions/segments/subsidiaries, executives, priorities, problems, signals, metrics with evidence; review queue for uncertain mappings | `api/v1/accounts.py`, `api/v1/intelligence.py`, `business_mapping` agent; Screen 2 | ✅ (research via LLM ⛔ live provider) |
| 2 Presence & addressable spend | Engagements, revenue, competitors, coverage states (confirmed / limited / verified absent / unknown), leader presence validation | `services/presence.py`, `api/v1/presence.py`; Screen 3 | ✅ Addressable spend is shown as "not estimated" because no defensible source was supplied |
| 3 BU × practice intelligence | Matrix with pipeline (distinct semantics), presence, revenue, whitespace, scores; cell drawer with CRM rows, context, hypotheses | `services/pipeline.py:matrix`, Screen 4 | ✅ |
| 4 Whitespace & opportunity discovery | Nine whitespace classes including unknown coverage; dedup; capability matching; explainable scoring | `commercial/whitespace.py`, `matching.py`, `scoring.py`; Screen 5–6 | ✅ |
| 5 Pipeline conversion | Gated lifecycle, 10-question leadership validation, 30-45-60 plans with owners/dates/dependencies/blockers/escalation, CRM linkage, conversion KPIs | `commercial/lifecycle.py`, `planning.py`, `services/reports.py`; Screen 7 | ✅ |

## Mandatory business definitions (§4)

These are kept distinct in the DB, API, UI and exports:
- **Whitespace candidates and opportunity hypotheses:** stored in `whitespace_candidates` and `opportunity_hypotheses`, and labelled "AI hypothesis - not CRM pipeline".
- **Unqualified and qualified opportunities:** CRM `qualification_state`, read from imports and never set by STRATUM.
- **Existing business:** engagements and revenue classified `actual` or source-backed.
- **Unknown coverage:** the default presence state, and the whitespace class `unknown_coverage`.

## Screens (§17)

| # | Screen | Route | E2E covered |
|---|---|---|---|
| 1 | Executive Account Intelligence Dashboard | `/` | ✅ |
| 2 | Customer Business Map | `/business-map` | build + API tests |
| 3 | Account Presence & Spend | `/presence` | API tests |
| 4 | BU × Practice Heatmap | `/heatmap` | ✅ |
| 5 | Whitespace Discovery & Prioritization | `/whitespace` | ✅ |
| 6 | AI Opportunity Recommendations (workspace + briefs MD/DOCX/PPTX/JSON) | `/opportunities/:id` | ✅ (briefs: API tests) |
| 7 | 30-45-60 Pipeline Conversion Tracker | `/tracker` | ✅ |
| 8 | Account Knowledge Explorer | `/knowledge` | ✅ |
| 9 | Data Studio | `/data-studio` | ✅ |
| 10 | Agent Command Center | `/agents` | ✅ |
| 11 | Administration & Governance | `/admin` | ✅ (integrations, scoring policy) |
| — | ASK STRATUM panel (global) and Evidence Inspector (global) | header button / drawer | ✅ |

Every screen uses the account selector, the CRM as-of selector and the data-freshness indicator in the app header. A "SYNTHETIC DATA" badge appears for synthetic accounts.

## Specialised agents (§11)

All 11 specified agents, plus `context_enrichment`, are implemented with typed schemas, versions, limits and tests. See AGENT_ARCHITECTURE.md. ◐ The live-LLM behaviour of `customer_research` is unverified.

## ASK STRATUM (§18)

The query pipeline is:
1. intent understanding;
2. account, BU and practice resolution;
3. tool planning, either an LLM plan or a deterministic plan;
4. typed, permission-scoped, read-only tools;
5. grounded synthesis with a number check;
6. tables, charts, sources, assumptions, limitations and next actions.

It also supports session follow-ups and cross-account comparisons limited to accessible accounts. ◐ The deterministic planner is lexical; see KNOWN_LIMITATIONS.

## Executive KPIs (§21)

`/reports/kpis` covers:
- qualified and unqualified pipeline, per currency;
- hypotheses, validated whitespace and approved pursuits;
- conversion: hypothesis → pursuit → CRM → qualification, with numerators and denominators;
- average qualification cycle time, aging and evidence coverage;
- recommendation acceptance and data-quality counts;
- pipeline linked to AI-supported pursuits, labelled as an association.

Each metric includes its definition. Exports are available as JSON and XLSX (hypotheses) and as MD, DOCX, PPTX and JSON (briefs). ◐ There is no PDF export; Word and PowerPoint cover the document formats.

## Definition of done (§27)

| Criterion | Status |
|---|---|
| Create and authorize accounts; upload variable-structure Excel/CRM/documents; review mappings | ✅ |
| Reconcile canonical CRM opportunities and financials; lineage; historical snapshots | ✅ |
| Execute real customer research with configured providers; BUs and priorities; evidence-backed graph | ◐ Graph and evidence ✅. **Live research ⛔ (no approved provider credentials exercised)** |
| Presence and unknown coverage; dynamic heatmaps; evidence-grounded whitespace | ✅ |
| Approved capability matching; transparent scoring; traceable assertions | ✅ (catalog illustrative until an approved one is imported) |
| Validate assumptions; 30-45-60 plans with owners, actions, dates and gates | ✅ |
| ASK answers analytical and contextual questions through controlled tools | ✅ (◐ lexical without LLM) |
| Monitor agent runs, costs, errors and validation; audit approvals and transitions | ✅ |
| Refresh without duplicates or history loss; access control throughout | ✅ |
| Critical automated tests pass; local app starts with documented commands | ✅ (see TEST_REPORT) |
