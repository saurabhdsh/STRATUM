# STRATUM AI — Agent Architecture

## Principles

- Agents **propose** structured records. Domain services (`app/commercial/*`, `app/knowledge/*`) validate them and enforce invariants before anything is persisted. Agent output is untrusted until it has been checked.
- Deterministic tools are used wherever possible. LLMs handle semantic interpretation only, never arithmetic.
- A failed or unavailable model never yields fabricated output. The step is recorded as `skipped`, with the reason "provider not configured", or as `failed`.
- Traces record observable actions only: tool calls, sources and validation results. Hidden reasoning is never stored or shown.

## Agents (`app/agents/agents.py`)

Each agent is registered with `@agent` (`app/agents/base.py`). The registration declares:
- name, version and description;
- typed input (`AgentInput`) and output Pydantic schemas;
- the tools it uses, whether it needs an LLM, max attempts and a timeout.

| Agent | Mode | Produces |
|---|---|---|
| customer_research | LLM (strong tier) over retrieved passages / fetched URLs | Dated priorities, signals and metrics. Each item must quote a **verbatim excerpt** of the cited passage, and any financial value must appear in that excerpt; otherwise the item is rejected |
| business_mapping | deterministic + optional LLM | BU / function proposals; low-confidence mappings → review queue |
| account_presence | deterministic | Presence coverage cells; unknown vs verified absent |
| pipeline_intelligence | deterministic | Duplicates, missing mappings, stagnation, stage inconsistencies, concentration, acceleration candidates (numbers from analytical queries) |
| market_signal | rule-based | Impact/urgency/actionability classification of signals |
| context_enrichment | deterministic | Context envelope for downstream steps |
| whitespace_discovery | deterministic engine | Candidates + hypotheses (see SCORING_ENGINE / whitespace classes) |
| opportunity_matching | deterministic matcher (approved catalog only) | Capability matches with explanation and gaps |
| prioritization | deterministic scoring | Versioned explainable scores |
| validation | deterministic checks | Findings; critical findings block validated publishing |
| action_planning | deterministic templates + context | 30-45-60 plans; people are named only when they are verified executives, otherwise a role is given |
| learning_feedback | deterministic analysis | **Proposals** only. Nothing applies until an authorized reviewer approves it |

## Workflows (`app/agents/orchestrator.py:WORKFLOWS`)

| Workflow | Steps (`?` = optional dependency) |
|---|---|
| full_refresh | customer_research? account_presence? pipeline_intelligence? market_signal? → business_mapping → context_enrichment → whitespace_discovery → opportunity_matching → prioritization → validation → action_planning → final_validation |
| research_customer | customer_research → market_signal → business_mapping |
| analyze_bu | context_enrichment → whitespace_discovery → opportunity_matching → prioritization → validation |
| discover_practice | account_presence → whitespace_discovery → opportunity_matching → prioritization → validation |
| reassess_opportunity | opportunity_matching → prioritization → validation |
| generate_growth_plan | prioritization → validation → action_planning → final_validation |
| reconcile_crm | pipeline_intelligence, account_presence |
| learning_review | learning_feedback |

## Orchestrator

How a run executes:
- **Persistence.** `agent_runs` and `agent_execution_steps` hold status, attempt count, output, validation result, trace, timings, tokens and cost.
- **Execution.** The `workflow` job kind in `background_jobs` is claimed with `SKIP LOCKED`. Independent steps run in parallel, each in its own DB session. Dependencies are respected, and a failed optional dependency does not block downstream steps.
- **Retries and limits.** Retries are bounded and apply only to retryable errors. Each step has a timeout. Cancellation is cooperative (`POST /runs/{id}/cancel`). `resume` re-runs only unfinished steps, and retried steps are idempotent.
- **Budget.** A per-run budget is enforced by `RunBudget`. Exceeding it raises `BudgetExceeded`, which is recorded as a failure, not a partial fabrication.
- **Completion.** A run ends in `awaiting_review`, the human checkpoint. Hypotheses cannot move beyond `hypothesis_generated` through agents.
- **Progress.** `GET /runs/{id}/events` streams step status over SSE. The UI also polls, in case a proxy buffers the stream.
- **Scheduling.** Schedules (`/admin/schedules`, minimum 15 minutes) enqueue workflows that are re-authorized with the requester's *current* grant at execution time.

## LLM gateway (`app/llm`)

- **Providers.** Adapters exist for Anthropic (official SDK, structured JSON-schema output), OpenAI, Azure OpenAI, OpenAI-compatible, Gemini and Bedrock. The tier (`economical` or `strong`) selects the model, and models are configurable per tier. The SEAL Azure VM path uses the Cognitive Services OpenAI-compatible base `https://exxondemofdr.cognitiveservices.azure.com/openai/v1` and deployment `gpt-5-mini` via `OPENAI_BASE_URL` / `OPENAI_MODEL` / `OPENAI_API_KEY`. Classic Azure deployments (`AZURE_OPENAI_ENDPOINT` resource root) remain supported.
- **Data policy.** `STRATUM_LLM_ALLOW_CONFIDENTIAL=false` blocks account data from being sent to a provider (`PolicyViolation`, 403).
- **Prompt-injection defences.** All untrusted content (documents, web pages, tool output) is wrapped in delimited, labelled blocks (`wrap_untrusted`). A system guard instructs the model to treat that content as data. `detect_injection` flags common injection patterns in the trace.
- **Output handling.** Output is validated against a JSON schema, with one corrective retry. Persistent invalid output raises `LLMOutputInvalid`.
- **Usage logging.** Every call is logged to `model_usage` with provider, model, purpose, tokens, estimated cost and success.
- **Testing.** `ScriptedProvider` is restricted to the test environment and refuses to load otherwise. It is never presented as a real model.

## Testing

`tests/test_phase4_agents.py` covers:
- each agent independently, and the workflows end to end;
- retries, cancellation, resume, budgets and the data policy;
- grounding rejection, injection handling, and the provider adapter contracts (using mock transports).

The live smoke test is opt-in and was **not run**. See [TEST_REPORT.md](TEST_REPORT.md).
