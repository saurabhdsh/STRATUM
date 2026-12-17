# STRATUM AI — Security Model

This document describes the controls that are implemented and their limits. **No security or compliance certification is claimed.**

## Identity & sessions

- **Passwords and tokens.** Local accounts use argon2 password hashing (`argon2-cffi`). Access tokens are HS256 JWTs (`STRATUM_JWT_SECRET`) with a short lifetime (`STRATUM_ACCESS_TOKEN_MINUTES`, default 60). The frontend keeps the token in `sessionStorage`, so it is cleared when the browser session ends, and sends it as a bearer header. No auth cookies are used, so there is no CSRF surface.
- **Login throttling.** Login is rate-limited per client IP (`STRATUM_LOGIN_RATE_LIMIT_PER_MINUTE`).
- **Enterprise SSO (OIDC)** is **not configured**. `/auth/me` and the login page say so. An adapter is a remaining production requirement.
- **Bootstrap admin.** The first admin is created at startup from `STRATUM_BOOTSTRAP_ADMIN_EMAIL` and `STRATUM_BOOTSTRAP_ADMIN_PASSWORD`. Production startup refuses passwords shorter than 14 characters; rotate or unset the password after first use.

## Authorization

The `app/services/authz.py` checks run on the server for every request.

**RBAC roles:** `admin, account_leader, account_member, practice_head, analyst, viewer`. Permissions: `admin, accounts:create, catalog:write, policy:propose, policy:approve, agents:run, ingest, export`.

**Account segregation.** `account_permissions` grants a user access to one account with four attributes:
- a level: `read`, `write` or `lead`;
- `financial_access`;
- `restricted_document_access`.
- **No grant means 404**, so the API does not reveal that an account exists. Admins have implicit access.

**Financial policy.** Without `financial_access`, the following are withheld:
- pipeline, revenue, TCV and value ranges;
- ASK financial tools;
- financial facts in context envelopes.

**Document scopes.** Evidence and passages carry `access_scope`. Restricted items are filtered out in every path that returns them: retrieval, evidence lists, the inspector, the graph, ASK, agents' context envelopes and brief exports.

**Lifecycle authority.** Leadership validation and the approval gates require `lead`. Agents may only create hypotheses.

**Exports** require the `export` permission, apply the same filters as the UI, and are audited.

**Cross-account access** is impossible by default. ASK comparisons only include accounts the user can access (see `test_comparison_across_accounts_respects_access`).

## Input handling & untrusted content

- **Uploads.** Size limit (`STRATUM_MAX_UPLOAD_MB`), workbook cell limit, zip-expansion ratio limit, and legacy OLE formats refused. Macros are never executed and VBA is not loaded. Documents are parsed as inert text.
- **Malware scanning** is an integration point (`scan_for_malware`) that reports **`not_configured`**. It is not a working scanner.
- **URL fetching** (`app/knowledge/fetch.py`):
  - only http and https are allowed;
  - every resolved address is checked against private, loopback, link-local, CGNAT, multicast, reserved and unspecified ranges, and cloud metadata hosts and IPs are blocked;
  - DNS is pinned to the validated addresses, which defeats rebinding;
  - each redirect is re-validated, up to 3;
  - size and time limits apply, and content types are allowlisted;
  - fetching can be disabled with `STRATUM_ALLOW_URL_FETCH=false`.
- **Prompt injection.** Retrieved text, documents and tool output are wrapped as delimited untrusted data, and the system guard instructs the model to ignore embedded instructions. Injection patterns are detected and logged in traces. Model output must validate against a JSON schema. Research items must quote verbatim excerpts from the cited passages. Agents have no tools with external side effects.
- **ASK** executes only typed, parameterised, read-only tools with row and time limits. Model-generated SQL is never executed. Planner output is validated against the tool allowlist and parameter schemas.
- **No external side effects.** STRATUM does not send email, contact customers or write to CRM. CRM linkage reads imported records only.

## Data handling with LLM providers

- **Data policy.** With `STRATUM_LLM_ALLOW_CONFIDENTIAL=false` (the default), confidential account payloads are blocked from being sent to any provider (`data_policy_violation`). Enable it only when your data-handling policy approves the configured provider.
- **Budgets.** A per-run budget applies (`STRATUM_LLM_RUN_BUDGET_USD`). Every call is logged with tokens and estimated cost, and prompts and keys are never logged.
- **Credentials** come only from environment variables. The Admin screen shows them masked (`mask_secret`).

## Transport, headers, errors

- **Security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`, and on API responses `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`. HSTS is added in production.
- **TLS** is terminated at the reverse proxy; see DEPLOYMENT_GUIDE.
- **CORS** is restricted to `STRATUM_CORS_ORIGINS`. Production refuses localhost origins.
- **Errors.** Unhandled errors return a generic `internal_error` with a correlation ID. Internals are never leaked (`test_unhandled_errors_do_not_leak_internals`).
- **Production startup guard.** `create_app()` refuses to start with any of the following: the dev JWT secret or one shorter than 32 characters, localhost CORS origins, a localhost database URL without `sslmode`, or a short bootstrap password. OpenAPI and docs are hidden in production unless `STRATUM_EXPOSE_API_DOCS=true`.

## Rate limits (per user, per minute)

| Endpoint | Limit |
|---|---|
| ASK | 30 |
| Agent runs | 20 |
| Uploads (workbooks and documents) | 30 |
| URL fetches | 20 |
| Exports | 60 |
| Login (per IP) | 20, configurable |

The limiter is **in-process**. With several API processes, use a shared limiter (e.g. at the reverse proxy or via Redis); see KNOWN_LIMITATIONS.

## Audit

`audit_logs` is append-only from the application, which only ever inserts. It records actor, action, entity, payload and correlation ID for:
- logins and changes to users, permissions and accounts;
- imports, commits and rollbacks;
- evidence and conflict resolutions;
- lifecycle transitions and leadership validations;
- plan and action updates, policy proposals and approvals;
- exports, schedule changes, integration tests, feedback and learning reviews.

Secrets are never written to it.

## Secrets & repository hygiene

`.env` is git-ignored, and `.env.example` contains no values for secrets. `test_no_secrets_in_repository` scans tracked files for provider-key and private-key patterns.

## Retention

Retention periods are not enforced automatically. Raw uploads live under `STRATUM_STORAGE_DIR`, and DB rows are kept indefinitely so snapshots and audit history can support as-of analysis. A configurable retention job is a remaining production requirement.
