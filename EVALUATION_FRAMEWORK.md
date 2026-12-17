# STRATUM AI — Evaluation Framework

The aim is to measure quality with explicit rubrics and reproducible commands, and never to report invented accuracy percentages. Results are recorded in [TEST_REPORT.md](TEST_REPORT.md).

## Layers

| Layer | Location | What it measures | How |
|---|---|---|---|
| Unit / domain | `backend/tests/test_phase1..9_*.py` | Invariants: unknown ≠ zero, no double counting, blank cell ≠ whitespace, lifecycle gates, scoring coverage, idempotency, permission boundaries | pytest against a real PostgreSQL test DB (migrated from scratch on every run) |
| API contract | same + `frontend` `tsc -b` | Request/response behaviour and error codes. The frontend's API paths must exist in the OpenAPI schema (compile-time) | pytest TestClient; `openapi-typescript` → `src/api/schema.d.ts` |
| Agent reliability | `test_phase4_agents.py` | Per-agent schemas, retries, cancellation, resume, budgets, data policy, grounding rejection, injection handling, provider adapter contracts | Scripted provider (test-only) and `httpx`/`httpx2` mock transports |
| Financial reconciliation | `test_phase2_ingestion.py`, `test_phase6_regression.py` | Distinct-opportunity totals, allocations, currencies, snapshot movement, discrepancies against the reference baseline | Synthetic workbooks with known expected totals |
| ASK accuracy | `test_phase8_ask.py`, `evals/ask_routing_holdout.py` | Tool routing on unseen phrasings, follow-ups, comparisons, temporal filters, permission boundaries, adversarial prompts, grounding of numbers | 16 parametrised phrasings plus a **held-out** set that was not used for tuning |
| UI end-to-end | `frontend/e2e/app.spec.ts` | Major flows on real APIs; loading/empty/error states; no uncaught browser errors | Playwright against a freshly seeded synthetic DB |
| Security | `test_phase6_regression.py`, `test_phase9_hardening.py` | Cross-account and restricted-document isolation across API/graph/search/ASK/agents/export; SSRF; unsafe files; startup guards; secret scan | pytest |
| Live model smoke | `test_phase4_agents.py::test_live_provider_smoke` | A real provider honours the structured-output contract | **Opt-in** (`STRATUM_LIVE_TESTS=1`, approved credentials). Reported as *skipped* otherwise |

## Datasets

All evaluation data is **synthetic** and isolated from production data:
- `backend/tests/synthetic.py` builds the workbooks (noise rows, multi-row headers, duplicates, missing IDs, unparseable amounts) and the documents.
- `backend/tests/scenario.py` builds the account scenario.
- Company names are fictional.

The Humana figures in `backend/fixtures/reference_baselines/` are a *labeled reconciliation baseline*, not data.

## Rubrics & thresholds

| Area | Rubric | Current threshold | Measured |
|---|---|---|---|
| Financial reconciliation | Exact Decimal equality with the expected distinct-opportunity totals per currency | 100% exact | Pass (all reconciliation tests) |
| Regression scenarios (CLAUDE.md §23) | Each mandatory scenario has at least one automated test | All 16 covered | 16/16 mapped (see the TEST_REPORT table) |
| ASK routing (deterministic planner) | Top-1 tool matches the expected tool | Tuned set: all pass. Held-out: tracked, no target yet | Held-out **12/14** (small set; not a general accuracy claim) |
| Grounding | Synthesised numbers must appear in tool results; otherwise fall back to the deterministic summary | Enforced, not sampled | Pass |
| Agent output validity | Schema-valid output or explicit failure; never fabricated | Enforced | Pass (scripted provider) |
| Whitespace quality / recommendation relevance / human acceptance | Leader validation outcomes and feedback categories (`validated_recommendation`, `irrelevant_recommendation`, …) | Needs real pilot data | **Not measured.** It requires live usage. KPIs are captured via `/reports/kpis` (recommendation acceptance, conversion rates) |
| Cost per account analysis | `model_usage` tokens and estimated USD per run | Budget cap per run | **Not measured** with a live model |

## Adding an evaluation

1. Add a versioned dataset (synthetic or approved test data) next to the test.
2. Define the expected output and a rubric. Prefer exact or structural assertions over fuzzy scoring.
3. Record the command and the measured result in TEST_REPORT.md. Report skipped live evaluations as skipped.

Integrations with Noryx (evaluation) and TokenOps Studio (cost governance) are declared but unconfigured, because no API contract was supplied.
