# STRATUM AI — Test Report

Last run: 2026-12-17, macOS, Python 3.12 (uv), PostgreSQL 16 + pgvector 0.8.0 (local test DB `stratum_test`).

## How to reproduce

```bash
cd backend
uv sync
createdb stratum_test   # once; the suite migrates it with Alembic (downgrade base -> upgrade head)
uv run pytest -q -p no:warnings -rs
```

Optional live provider smoke test (spends real tokens; requires approved credentials):

```bash
STRATUM_LIVE_TESTS=1 STRATUM_LIVE_PROVIDER=anthropic uv run pytest -m live -rs   # or openai (+ STRATUM_LLM_ECONOMICAL_MODEL)
```

Frontend (type-check against the generated OpenAPI contract, production build, Playwright end-to-end against a real backend):

```bash
cd frontend
npm ci
npx playwright install chromium   # once
npm run build                     # tsc -b (API paths are checked against backend/openapi via src/api/schema.d.ts) + vite build
npx playwright test               # starts scripts/e2e_backend.sh (resets + seeds the SYNTHETIC stratum_e2e DB, port 8010) and vite (port 3010)
```

## Latest result

`131 passed, 1 skipped` (backend).

| Suite | Tests | Result |
|---|---:|---|
| `test_phase1_foundation.py` | 10 | passed |
| `test_phase2_ingestion.py` | 19 functions (23 cases incl. parametrized) | passed |
| `test_phase3_knowledge.py` | 14 functions (23 cases incl. parametrized) | passed |
| `test_phase4_agents.py` | 17 | 16 passed, **1 skipped**: `test_live_provider_smoke`. It is opt-in, not run, and **not counted as passed**. |
| `test_phase5_commercial.py` | 14 | passed |
| `test_phase6_regression.py` | 9 | passed |
| `test_phase8_ask.py` | 12 functions (27 cases incl. 16 parametrized phrasings) | passed |
| `test_phase9_hardening.py` | 10 | passed (production startup guard, empty-secret rejection, docs hidden in prod, security headers, no internal leakage on 500, agent-run rate limit, guarded reset/seed scripts, repository secret scan) |

Frontend: `tsc -b` clean; `vite build` succeeds (single-chunk size warning only). **Playwright: 13 passed** (`frontend/e2e/app.spec.ts`, Chromium headless shell 160). Every test also fails on any uncaught browser error. That guard caught a real bug: an effect cleanup returned the Promise that Chrome's `scrollIntoView` now resolves to. No API mocking is used. Tests run against the real FastAPI backend and PostgreSQL with freshly seeded synthetic data. The LLM provider is deliberately unset during e2e.

Nothing has been verified against a real LLM provider. Every LLM path was tested only through adapter contract tests (`httpx`/`httpx2` MockTransport) and a scripted provider that is restricted to the test environment.

## Mandatory regression scenarios (CLAUDE.md §23) → evidence

| Scenario | Covered by |
|---|---|
| Missing TCS revenue is unknown, never zero | `test_revenue_sheet_missing_values_quarantined_not_zero`, `test_presence_states` (revenue status `unknown`) |
| One opportunity mapped to multiple practices is not double-counted | `test_commit_reconciles_without_double_counting`, `test_matrix_row_totals_are_distinct` |
| A blank matrix cell alone is not whitespace | `test_blank_cells_are_not_whitespace`, `test_unknown_coverage_routes_to_validation` |
| Hypotheses cannot automatically become qualified pipeline or bypass approval gates | `test_lifecycle_gates_and_qualification`, `test_full_refresh_without_llm_is_honest` (agents leave every hypothesis at `hypothesis_generated`), `test_hypotheses_never_mix_with_crm_pipeline` |
| Unsupported valuations cannot appear as verified facts | `test_unsupported_valuations_rejected`, `test_scoring_unknown_is_not_zero_and_reproducible`, brief shows "Unknown - no defensible estimate" |
| Repeated research detects duplicate recommendations | `test_discovery_is_evidence_grounded_and_idempotent`, `test_validation_flags_contradictions_and_duplicates` (merge/split) |
| Low-confidence BU mappings enter a review queue | `test_issues_review_queue_and_lineage`, `test_resolve_low_confidence_mapping_learns_alias` |
| Contradictory evidence remains visible and flagged | `test_evidence_links_and_conflicts_preserved`, `test_validation_flags_contradictions_and_duplicates` |
| No access to another account or to restricted documents via API, graph, search, agents or export | `test_account_segregation`, `test_search_respects_account_and_restricted_scope`, `test_context_envelope_scoped`, `test_cross_account_isolation_everywhere`, `test_restricted_evidence_not_leaked_in_brief`, `test_exports_enforce_permissions_and_labels`, `test_cross_account_hypothesis_access`. ASK: `test_comparison_across_accounts_respects_access`, `test_financial_access_withheld`. |
| Failed model/research calls do not fabricate responses | `test_failed_provider_call_retries_then_fails_without_fabrication`, `test_invalid_llm_output_is_rejected`, `test_research_agent_grounding_and_injection`, `test_full_refresh_without_llm_is_honest` |
| Repeated uploads are idempotent; failed imports roll back | `test_repeated_upload_is_idempotent`, `test_rollback_restores_previous_state`, `test_same_snapshot_requires_explicit_replacement` |
| CRM refresh preserves snapshots and reconciles movement | `test_crm_refresh_preserves_history_and_reports_movement` |
| ASK generalizes to unseen queries and follow-ups | `test_routing_generalizes` (16 phrasings), `test_follow_up_uses_session_context`, `test_comparison_across_accounts_respects_access`, `test_filters_top_n_and_views`, `test_adversarial_questions_do_not_escape_tools`, `test_llm_planner_is_validated_and_synthesis_grounded`. The 16 test phrasings were used during tuning. The separate held-out set `evals/ask_routing_holdout.py` was not, and scored **12/14** with the deterministic planner: it misrouted "most untapped opportunity" and "genAI plays". |
| Currency, date, stage and amount inconsistencies handled deterministically | `test_multi_currency_not_aggregated_without_fx`, `test_conflicting_opportunity_amounts_not_summed_and_fixable_by_remap`, `test_amount_parsing`, `test_date_and_stage_normalization` |
| Unsafe files/URLs and prompt injection do not execute or leak | `test_unsafe_files_rejected`, `test_prompt_injection_text_in_workbook_is_inert`, `test_ssrf_blocked_urls`, `test_ssrf_dns_rebinding_and_redirects`, `test_html_extraction_strips_scripts`, `test_injection_passages_are_flagged`, `test_confidential_data_policy_enforced` |
| Major UI actions use backend APIs; loading/empty/error states work | Playwright `frontend/e2e/app.spec.ts`. Covered: login error and redirect; dashboard pipeline equal to the backend `/pipeline/summary`, plus unknown (not zero) revenue; heatmap non-additive label and cell drawer with CRM rows; whitespace → opportunity → validation → backend-blocked leadership approval → plan → tracker action; ASK answers; Data Studio upload/preview/commit and idempotent re-commit; agent workflow run with observable steps; Evidence Inspector; masked integrations; viewer sees revenue withheld, no admin nav, and gets a 404 on a foreign account; error state for a missing record; scoring-policy propose (sum-to-100 enforced) → draft → approve → active. TypeScript checks every UI API path against the backend OpenAPI schema at compile time. |

## Setup verification

On 2026-12-17 the repository was cloned into a scratch directory and the following ran against a fresh database (`stratum_clean_dev`, dropped afterwards):
1. `scripts/setup.sh`: created `.env` with mode 600 and a generated JWT secret, installed backend and frontend dependencies, created the DB and migrated it to head.
2. `scripts/dev.sh`: the backend came up healthy and Vite served the UI.
3. Login through the frontend proxy: succeeded.

Separately, the standalone worker (`python -m app.worker_main`) executed an agent run that had stayed `pending` while the API worker was disabled.

## Known gaps in testing

- Playwright covers the main flows, not every control. Not e2e-tested: graph drag/zoom interactions, schedules, catalog import, URL document fetch, PPT/Word brief downloads (these endpoints are covered by backend tests). Only Chromium has been run.
- No automated accessibility audit (axe) yet. Keyboard and labelling practices were applied by construction, not measured.
- ASK language understanding without an LLM is lexical. The held-out accuracy (12/14) comes from a small set and is not a general accuracy claim. The LLM planner path was tested only with a scripted provider.
- Live provider smoke test was not executed.
- No load or performance testing.
