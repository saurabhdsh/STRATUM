# STRATUM AI — Whitespace & Scoring Engine

## Whitespace discovery (`app/commercial/whitespace.py`)

Discovery reasons across six inputs:
- **demand:** priorities, problems and dated signals, each with evidence;
- **verified presence:** engagements and revenue;
- **CRM coverage:** the latest committed snapshot;
- **approved capability fit:** `Matcher` over the approved catalog only;
- **competitive context;**
- **evidence quality.**

| Class | Condition |
|---|---|
| presence | Evidenced demand plus *verified* limited or absent presence in the cell |
| capability | Demand matched to an approved capability with no corresponding engagement (coverage checked) |
| strategic | New priority, investment or transformation signal |
| competitive | A verified incumbent engagement or renewal (`competitor_presence`) |
| expansion | Adjacent practice, BU or function around a confirmed engagement |
| pipeline | Material need with **no matching CRM opportunity, after a successful CRM coverage check** |
| conversion | An unqualified CRM pursuit with acceleration potential |
| ai_transformation | Demand matched to AI-flagged capabilities (GenAI, agentic AI, analytics, automation, knowledge fabric, AI ops) |
| unknown_coverage | Presence or CRM evidence is insufficient. Routed to validation (`needs_validation`), **never** confirmed whitespace |

Invariants, each covered by tests:
- With no demand there is no candidate. A blank matrix cell alone never produces whitespace.
- Without presence data, a cell is `unknown_coverage`, not `presence` whitespace.
- Pipeline whitespace requires that the CRM coverage check ran.
- Deduplication happens at two levels:
  - deterministic keys: class, BU, practice and the normalised problem;
  - semantic similarity ≥ 0.9 against existing hypotheses, which are marked `duplicate_of`. Humans can override with merge and split.
- Re-running discovery updates candidates and hypotheses with a version bump instead of duplicating them.
- Hypotheses get stable codes `HYP-#####`. They are stored in `opportunity_hypotheses` and labelled "AI hypothesis - not CRM pipeline" in every API response, export and the UI.
- Valuations are never invented. A value range is accepted only with a method, currency, period and assumptions, and it may not be classified `actual`. Otherwise the value is **unknown**.

## Commercial attractiveness (`app/commercial/scoring.py`)

Each factor is normalised to 0–100 with a documented rubric. The default policy follows CLAUDE.md §14 and is seeded as `commercial_attractiveness` v1:

| Factor | Weight | Rubric |
|---|---:|---|
| demand | 25 | Count and strength of dated demand signals and problems linked to the BU (about 25 points per signal, +10 for high impact, capped) |
| strategic_alignment | 20 | Linkage to evidenced strategic priorities: a linked priority gives 60, +40 if it is source-backed or validated; a priority known only by inference gives 40 |
| commercial_value | 20 | Only from a defensible value range or CRM amounts, log-scaled against the policy reference value (USD 10M). **Unknown** if there is no defensible value |
| right_to_win | 20 | Average of the available components: relationships, capability maturity, industry experience, presence, prior engagements, incumbents |
| urgency | 10 | Recency of the triggering signals (≤90 days 90, ≤180 days 70, ≤365 days 50, older 25), adjusted by urgency labels |
| feasibility | 5 | Capability maturity and prerequisites (leading 85, established 70, emerging 45) |

How the score is computed:
- `commercial_attractiveness` is the weighted mean of the **available** factors only. Unknown factors are excluded, never scored as 0.
- `scoring_coverage` is the share of total weight that is available.
- Status is set as follows:
  - **incomplete:** a required factor (`demand`, `strategic_alignment`, `right_to_win`) is missing;
  - **complete:** coverage is 100%;
  - **provisional:** anything else.

## Evidence confidence (separate)

Evidence confidence is computed from:

| Component | Weight |
|---|---:|
| source credibility | 25 |
| recency | 15 |
| coverage of the priority/signal/evidence chain | 20 |
| corroboration (number of distinct sources) | 15 |
| BU mapping confidence | 10 |
| human validation | 15 |

It is a weighted mean of the available components. With **no supporting evidence, confidence is unknown**, not low.

## Effective Pursuit Priority

`EPP = Commercial Attractiveness × Evidence Confidence / 100`. It is computed only when the score is not incomplete and confidence is known. Every response states that it is an explainable priority indicator and **not a calibrated win probability**.

## Reproducibility & governance

- **Reproducibility.** Each score stores the policy version, factor explanations, confidence components and an `inputs_hash`. Recomputing with unchanged inputs and policy gives an identical result.
- **Policy changes.** `POST /scoring/policies` proposes a policy and requires `policy:propose`. `POST /scoring/policies/{id}/approve` activates it and requires `policy:approve`. Both are audited, and activation never happens automatically.
- **Analysis.** `POST /scores/scenario` compares alternative weights without persisting anything. It returns rank changes, i.e. rank sensitivity.

## Validation (`app/commercial/validation.py`)

Finding codes are: `missing_evidence, unsupported_claim, contradictory_evidence, fabricated_financials, unsupported_valuation, inconsistent_value, invalid_bu_mapping, unconfirmed_bu, unsupported_capability, illustrative_capability, duplicate_recommendation, stage_inconsistency, unverified_stakeholder`.

Critical findings set `validation_status=blocked` and block the `evidence_reviewed` lifecycle gate.

## Lifecycle (`app/commercial/lifecycle.py`)

`discovered → hypothesis_generated → evidence_reviewed → account_leader_review → pursuit_approved → customer_validated → crm_opportunity_created_or_linked → qualification_confirmed → won | lost | deferred` (plus `rejected`; reopen is allowed).

Gates:
- **Agents** can only perform `discovered → hypothesis_generated`.
- **Account leaders only** can perform the review and approval transitions.
- **`evidence_reviewed`** requires validation to run without critical findings.
- **`pursuit_approved`** requires an approved leadership validation. Approval is blocked if any answer is `no` or `unknown`.
- **`customer_validated`** requires a comment.
- **CRM linkage** requires a linked CRM record.
- **`qualification_confirmed`** requires the *linked CRM record* to be qualified in an imported snapshot. STRATUM never sets qualification itself.
- **Reject and defer** require a comment.

Every transition is appended to `lifecycle_transitions` and the audit log.
