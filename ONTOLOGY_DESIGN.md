# STRATUM AI — Ontology & Knowledge Fabric Design

## Canonical semantic chain

`Customer → Business Unit → Strategic Priority → Business Problem → Opportunity → TCS Capability → Service Practice → Account Owner`

The chain is a typed path through the knowledge graph, not a hard-coded join. Every hop is an edge carrying:
- **provenance:** method, source and actor;
- **evidence:** `evidence_ids`;
- **classification:** source-backed, human-validated, AI-inferred and so on;
- **confidence**, **effective date** and **access scope**.

## Classes

Classes are seeded in `ontology_classes` from `app/services/reference_data.py:ONTOLOGY_CLASSES`. Each maps to its canonical table where one exists:

| Class | Backing table | Class | Backing table |
|---|---|---|---|
| Customer | accounts | CrmOpportunity | crm_opportunities |
| BusinessUnit | business_units | ExistingEngagement | engagements |
| BusinessFunction | business_functions | Competitor | competitors |
| CustomerExecutive | executives | Capability | capabilities |
| ExecutiveRole | executive_roles | ServicePractice | service_practices |
| StrategicPriority | strategic_priorities | Solution | solutions |
| BusinessProblem | business_problems | FinancialMetric | financial_metrics |
| BusinessTrigger | business_signals | AccountOwner | users |
| Opportunity | opportunity_hypotheses | Evidence, Risk, Relationship, PursuitAction, CommercialValidation, Industry, TransformationInitiative | see `ONTOLOGY_CLASSES` |

## Relationship types

These are seeded in `ontology_relationships` as `(edge_type, source_class, target_class)` triples (40 in total):

`BELONGS_TO, HAS_PRIORITY, FACES_PROBLEM, TRIGGERED_BY, ADDRESSES, ALIGNED_WITH, HAS_EXISTING_ENGAGEMENT, COMPETES_WITH, OWNED_BY, SUPPORTED_BY, CONTRADICTED_BY, VALIDATED_BY, CONVERTED_TO, HAS_ROLE`

`app/knowledge/graph.py` enforces the following:
- **Type validation.** An edge is accepted only if its `(type, source class, target class)` triple is declared. Otherwise the API returns `422 ontology_violation`.
- **Direction is preserved.** Path traversal is undirected for discovery, but each hop reports `forward` or `reverse`.
- **Account scoping.** Account nodes are visible only within their account. Global catalog nodes (practices, capabilities) have `account_id = NULL` and appear only where connected, unless they are explicitly filtered for.
- **Aliases and deduplication.** Nodes have a `normalized_label` and `aliases`. `/graph/duplicates` proposes merge candidates and `/graph/merge` performs a human-reviewed, audited merge that re-points edges.
- **Synchronisation.** `/graph/sync` materialises nodes and edges from the canonical tables. It is idempotent, keyed by `(class, ref_id)`.

## Evidence & provenance

`evidence_records` stores:
- the source type and name, and a URL or internal reference;
- the location (page, sheet, row or column), the excerpt and any structured field;
- publication, retrieval and effective dates;
- **source credibility**, kept separate from **extraction confidence**;
- the extraction method, verification state, classification and access scope.

`entity_evidence_links` attaches evidence to any entity with a relation (`supports` or `contradicts`). Conflicting assertions are grouped in `evidence_conflicts` and resolved explicitly. Nothing is silently replaced.

Classification vocabulary: `actual, source_backed, human_validated, ai_inferred, estimated, illustrative, unverified, conflicting, unknown`.

## Context envelope

`GET /knowledge/context?business_unit_id=&query=` (`app/knowledge/context.py`) is the only way agents receive account context. It contains:
- account and BU identity, plus the applicable ontology relationships;
- priorities, problems and signals, each with classification and evidence counts;
- top retrieved passages with document coordinates;
- financial facts, withheld without financial access;
- presence cells, approved capabilities, validated recommendations, user corrections and feedback;
- the caller's access scope.

The envelope is focused by BU and query. Documents are never dumped into prompts.

## Retrieval

`app/knowledge/retrieval.py` performs hybrid retrieval:
- **Keyword search:** PostgreSQL full-text search.
- **Vector search:** pgvector cosine similarity over passage embeddings.
- **Fusion:** reciprocal-rank fusion of the two result lists.
- **Permissions:** results are filtered by the grant's `allowed_scopes`, so restricted documents require `restricted_document_access`.

The default embedding is `hashing`, which is deterministic, local and lexical. OpenAI embeddings are configurable, and each result reports whether retrieval was semantic.

## Integrations

Weave 2.0, KEEL, Noryx and TokenOps Studio are listed in `integration_configs` as **not configured**. No API contract for them was supplied, so none is assumed. The PostgreSQL fabric is the default and the system of record.
