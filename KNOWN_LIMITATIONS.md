# STRATUM AI — Known Limitations & Remaining Production Work

This is an honest inventory. Items are grouped by whether they need external input or engineering work.

## Requires external credentials, contracts or approvals

| Item | Current state |
|---|---|
| Live LLM provider | Adapters exist for six providers, including the SEAL Azure Cognitive Services OpenAI-compatible path (`OPENAI_BASE_URL=.../openai/v1`, deployment `gpt-5-mini`). Adapter contracts are mock-tested. **No call to a real model has been verified from this repository.** The live smoke test is opt-in and was skipped. Without a provider, LLM steps are skipped and never simulated |
| Customer research from the public web | URL fetching works (SSRF-hardened). No **search provider** is configured (`STRATUM_RESEARCH_SEARCH_PROVIDER`), so research uses supplied documents and URLs only, and there is no autonomous web discovery |
| Enterprise SSO (OIDC/SAML) | Not implemented. Local password auth only, labelled in the UI and `/auth/me` |
| Malware scanning | Integration point only; reports `not_configured`. Files are parsed as inert data |
| CRM / revenue system adapters | Not connected. CSV/Excel import is the operational path. STRATUM never writes to CRM |
| Weave 2.0, KEEL, Noryx, TokenOps Studio | Declared as unconfigured integrations. No API contracts were supplied, so none are assumed |
| Official TCS capability taxonomy | The seeded practice/capability catalog is **illustrative** and labelled so in the API and UI. Import an approved catalog via Admin → Taxonomy |
| Real Humana / Pfizer data | Not supplied. The Humana figures exist only as a labelled reconciliation baseline. The 321 records were **not** fabricated |
| Semantic embeddings | The default `hashing` embedding is lexical (deterministic, local). OpenAI embeddings are configurable but unverified live. Retrieval quality on paraphrases is limited until a semantic provider is enabled |

## Engineering limitations

- **ASK without an LLM is lexical.** The deterministic planner uses hashing-embedding similarity plus cue rules. It scored 12/14 on a small held-out set and will misroute some phrasings (e.g. "most untapped opportunity" and "genAI plays" in that set). The LLM planner path is validated, but it has only been tested with a scripted provider.
- **In-process rate limiter.** Limits are per API process. Multi-process deployments need proxy-level or shared (Redis) limiting.
- **Step timeouts cannot kill a running thread.** A timed-out agent step is marked `failed` and the run proceeds, but the thread finishes in the background. Long-running provider calls are bounded by `STRATUM_LLM_TIMEOUT_SECONDS`.
- **Currency conversion.** No FX source is configured. Totals are reported per currency and never combined, as specified. A dated FX integration is required for single-currency roll-ups.
- **Retention.** No automated retention or purge job. Data and audit rows are kept indefinitely.
- **Access-token revocation.** JWTs remain valid until they expire (default 60 minutes). There is no server-side revocation list or refresh-token rotation. Deactivating a user blocks new logins, and existing tokens are rejected once the account is inactive (checked per request).
- **Learning loop.** Only `bu_alias` proposals are applied automatically, and only on approval. Other proposal types (scoring and mapping rules) are recorded for manual action.
- **Graph UI.** The graph view uses a deterministic layered layout. Very large graphs (thousands of nodes) are capped by API limits and are not performance-tuned.
- **Frontend bundle.** It is a single ~1 MB chunk (ECharts + React Flow). Route-level code splitting has not been done.
- **Accessibility.** Landmarks, labels, keyboard focus, Escape-to-close drawers and colour-plus-text legends are built in, but no automated audit (axe) or screen-reader testing has been done.
- **Browsers.** End-to-end tests ran on Chromium only.
- **Load and performance.** Not tested. All aggregation is SQL plus Python over single-account data volumes.
- **Windows.** Native Windows setup is documented but unverified. WSL2 is recommended.

## Not claimed

- No production deployment has been performed. DEPLOYMENT_GUIDE is a recipe verified only in its local parts. The Azure VM scripts (`setup_azure.sh`, `start_azure.sh`) have not been executed on `rapid-build-dev-server` from this repository.
- No security or compliance certification.
- Scores are explainable priority indicators, **not calibrated win probabilities**.
- AI-assisted pipeline metrics are associations (CRM records linked to platform pursuits), not proof that the platform created the revenue.
