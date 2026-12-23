# STRATUM AI — Data Model

PostgreSQL is the system of record. Migrations live in `backend/alembic/versions`, and the models in `backend/app/models`. The column reference below is **generated** from the SQLAlchemy metadata by `backend/scripts/gen_reference_docs.py`; regenerate it after schema changes.

## Core relationships

```mermaid
erDiagram
  accounts ||--o{ business_units : has
  accounts ||--o{ account_permissions : "grants"
  users ||--o{ account_permissions : holds
  business_units ||--o{ strategic_priorities : has
  strategic_priorities ||--o{ business_problems : frames
  business_units ||--o{ business_signals : triggers
  accounts ||--o{ crm_opportunities : "canonical (account, source, crm_id)"
  crm_opportunities ||--o{ crm_opportunity_snapshots : "dated snapshots"
  crm_opportunity_snapshots ||--o{ opportunity_practice_mappings : "many-to-many + allocation"
  service_practices ||--o{ opportunity_practice_mappings : ""
  service_practices ||--o{ capabilities : offers
  accounts ||--o{ engagements : "existing presence"
  accounts ||--o{ account_revenue : "actual revenue"
  whitespace_candidates ||--o{ opportunity_hypotheses : "promoted to"
  opportunity_hypotheses ||--o{ opportunity_scores : "versioned"
  opportunity_hypotheses ||--o{ lifecycle_transitions : "append-only"
  opportunity_hypotheses ||--o{ leadership_validations : reviewed
  opportunity_hypotheses ||--o{ pursuit_plans : plans
  pursuit_plans ||--o{ pursuit_actions : contains
  opportunity_hypotheses ||--o{ hypothesis_crm_links : "linked to"
  crm_opportunities ||--o{ hypothesis_crm_links : ""
  source_documents ||--o{ source_passages : "located passages + embeddings"
  source_passages ||--o{ evidence_records : "excerpted by"
  evidence_records ||--o{ entity_evidence_links : "supports / contradicts"
  graph_nodes ||--o{ graph_edges : "typed, ontology-validated"
  ingestion_jobs ||--o{ data_quality_issues : raises
  agent_runs ||--o{ agent_execution_steps : executes
```

## Modelling rules

- **Money:** NUMERIC/`Decimal`, always with an explicit `currency`. A missing amount is stored as NULL with an `amount_status`, never as 0. TCV, ACV, revenue and estimates are kept distinct (`amount_type`, `classification`).
- **Canonical vs snapshot:** `crm_opportunities` holds identity, unique on (account, source system, CRM ID). Values over time live in `crm_opportunity_snapshots` (snapshot date and source job), which enables as-of queries and movement comparisons. Original stage and qualification values are preserved next to their normalised forms.
- **Practice mappings** form a separate many-to-many table with an `allocation_method` (`explicit`, `none`, or …) and an optional `allocated_amount`. Aggregation always deduplicates by opportunity.
- **Provenance:** `classification`, `origin`, `lineage` (document, sheet, row, column), `evidence_ids` and effective dates on every assertion-bearing entity.
- **Access scope:** `account_id` on every account-scoped row. `access_scope` (`account`, `public` or `restricted`) applies to documents, passages and evidence, and is enforced in queries.
- **Append-only history:** `audit_logs`, `lifecycle_transitions`, `leadership_validations`, scores (versioned with `is_current`), snapshots and ingestion jobs (rollback is recorded, not erased).
- **Hypotheses vs pipeline:** these live in separate tables with separate statuses, linked only through `hypothesis_crm_links`.

## Table reference

<!-- GENERATED:START -->
_60 tables, generated from SQLAlchemy metadata (`app/models`). Money columns are NUMERIC; IDs are UUID strings._

### Account & business structure

**`accounts`**: `id`* varchar, `name`* varchar, `legal_name` varchar, `industry_id` varchar, `sub_industry` varchar, `headquarters` varchar, `website` varchar, `reporting_currency`* varchar, `description`* text, `is_synthetic`* boolean, `status`* varchar, `settings`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: industry_id → industries  
Unique: (name)  

**`industries`**: `id`* varchar, `name`* varchar, `parent_id` varchar, `description`* text, `created_at`* datetime, `updated_at`* datetime  
FK: parent_id → industries  
Unique: (name)  

**`business_units`**: `id`* varchar, `account_id`* varchar, `parent_id` varchar, `name`* varchar, `unit_type`* varchar, `description`* text, `aliases`* jsonb, `geography` varchar, `origin`* varchar, `classification`* varchar, `review_status`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; parent_id → business_units  
Unique: (account_id, name)  

**`business_functions`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `name`* varchar, `description`* text, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units  

**`executives`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `role_id` varchar, `full_name`* varchar, `title` varchar, `classification`* varchar, `effective_from` date, `effective_to` date, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; role_id → executive_roles  

**`executive_roles`**: `id`* varchar, `name`* varchar, `category`* varchar, `created_at`* datetime, `updated_at`* datetime  
Unique: (name)  

**`strategic_priorities`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `title`* varchar, `description`* text, `theme` varchar, `classification`* varchar, `confidence` float, `effective_date` date, `origin`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units  

**`business_problems`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `priority_id` varchar, `title`* varchar, `description`* text, `keywords`* jsonb, `classification`* varchar, `origin`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; priority_id → strategic_priorities  

**`business_signals`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `signal_type`* varchar, `title`* varchar, `summary`* text, `signal_date` date, `impact` varchar, `urgency` varchar, `actionability` varchar, `keywords`* jsonb, `classification`* varchar, `origin`* varchar, `dedupe_key` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units  

**`financial_metrics`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `metric_name`* varchar, `value` numeric, `unit` varchar, `currency` varchar, `period` varchar, `as_of` date, `classification`* varchar, `range_low` numeric, `range_high` numeric, `method` text, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units  

### Commercial data

**`engagements`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `practice_id` varchar, `name`* varchar, `description`* text, `status`* varchar, `start_date` date, `end_date` date, `renewal_date` date, `tcv` numeric, `currency` varchar, `delivery_locations`* jsonb, `classification`* varchar, `ingestion_job_id` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; ingestion_job_id → ingestion_jobs; practice_id → service_practices  

**`account_revenue`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `practice_id` varchar, `period_start`* date, `period_end`* date, `revenue_type`* varchar, `amount`* numeric, `currency`* varchar, `classification`* varchar, `ingestion_job_id` varchar, `source_row`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; ingestion_job_id → ingestion_jobs; practice_id → service_practices  

**`competitors`**: `id`* varchar, `name`* varchar, `aliases`* jsonb, `origin`* varchar, `created_at`* datetime, `updated_at`* datetime  
Unique: (name)  

**`competitor_presence`**: `id`* varchar, `account_id`* varchar, `competitor_id`* varchar, `business_unit_id` varchar, `practice_id` varchar, `description`* text, `contract_end` date, `classification`* varchar, `relationship`* varchar, `evidence_ids`* jsonb, `created_by` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; competitor_id → competitors; practice_id → service_practices  

**`crm_opportunities`**: `id`* varchar, `account_id`* varchar, `source_system`* varchar, `crm_id`* varchar, `id_resolution`* varchar, `first_ingestion_job_id` varchar, `latest_snapshot_id` varchar, `name` varchar, `business_unit_id` varchar, `raw_stage` varchar, `normalized_stage`* varchar, `qualification_state`* varchar, `amount` numeric, `amount_type`* varchar, `amount_status`* varchar, `currency` varchar, `close_date` date, `owner` varchar, `snapshot_date` date, `is_active`* boolean, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; first_ingestion_job_id → ingestion_jobs  
Unique: (account_id, source_system, crm_id)  

**`crm_opportunity_snapshots`**: `id`* varchar, `opportunity_id`* varchar, `account_id`* varchar, `ingestion_job_id`* varchar, `snapshot_date`* date, `name` varchar, `business_unit_id` varchar, `raw_business_unit` varchar, `bu_mapping_confidence` float, `raw_stage` varchar, `normalized_stage`* varchar, `raw_qualification` varchar, `qualification_state`* varchar, `amount` numeric, `raw_amount` varchar, `amount_type`* varchar, `amount_status`* varchar, `currency` varchar, `close_date` date, `owner` varchar, `lineage`* jsonb, `extra`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; ingestion_job_id → ingestion_jobs; opportunity_id → crm_opportunities  
Unique: (opportunity_id, ingestion_job_id)  

**`opportunity_practice_mappings`**: `id`* varchar, `snapshot_id`* varchar, `opportunity_id`* varchar, `practice_id`* varchar, `business_unit_id` varchar, `raw_practice` varchar, `practice_mapping_confidence` float, `allocated_amount` numeric, `allocation_method`* varchar, `mapping_confidence_source` float, `review_status`* varchar, `lineage`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: business_unit_id → business_units; opportunity_id → crm_opportunities; practice_id → service_practices; snapshot_id → crm_opportunity_snapshots  
Unique: (snapshot_id, practice_id)  

**`service_practices`**: `id`* varchar, `name`* varchar, `code` varchar, `category` varchar, `description`* text, `aliases`* jsonb, `taxonomy_version`* varchar, `approved`* boolean, `origin`* varchar, `sort_order`* integer, `created_at`* datetime, `updated_at`* datetime  
Unique: (name); (code)  

**`capabilities`**: `id`* varchar, `practice_id`* varchar, `name`* varchar, `description`* text, `industries`* jsonb, `problems_addressed`* jsonb, `processes`* jsonb, `accelerators`* jsonb, `reference_engagements`* jsonb, `outcomes`* jsonb, `prerequisites`* jsonb, `keywords`* jsonb, `maturity` varchar, `is_ai`* boolean, `owner` varchar, `source_documents`* jsonb, `catalog_version`* varchar, `approved`* boolean, `classification`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: practice_id → service_practices  

**`solutions`**: `id`* varchar, `capability_id` varchar, `practice_id` varchar, `name`* varchar, `offering_type`* varchar, `description`* text, `aliases`* jsonb, `industries`* jsonb, `problems_addressed`* jsonb, `keywords`* jsonb, `outcomes`* jsonb, `prerequisites`* jsonb, `applies_to`* jsonb, `is_ai`* boolean, `owner` varchar, `source_documents`* jsonb, `catalog_version`* varchar, `approved`* boolean, `classification`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: capability_id → capabilities; practice_id → service_practices  
Unique: (name)  

**`stage_mappings`**: `id`* varchar, `account_id` varchar, `source_system`* varchar, `raw_stage`* varchar, `normalized_stage`* varchar, `qualification_state`* varchar, `is_open`* boolean, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts  
Unique: (account_id, source_system, raw_stage)  

### Pursuit intelligence

**`whitespace_candidates`**: `id`* varchar, `account_id`* varchar, `business_unit_id` varchar, `practice_id` varchar, `whitespace_class`* varchar, `coverage_state`* varchar, `title`* varchar, `rationale`* text, `demand_signal_ids`* jsonb, `problem_ids`* jsonb, `priority_ids`* jsonb, `crm_opportunity_ids`* jsonb, `capability_ids`* jsonb, `evidence_ids`* jsonb, `strategy`* varchar, `strategy_version`* varchar, `dedupe_key`* varchar, `status`* varchar, `agent_run_id` varchar, `version`* integer, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; practice_id → service_practices  
Unique: (account_id, dedupe_key)  

**`opportunity_hypotheses`**: `id`* varchar, `code`* varchar, `account_id`* varchar, `business_unit_id` varchar, `practice_id` varchar, `whitespace_candidate_id` varchar, `whitespace_class`* varchar, `title`* varchar, `business_problem`* text, `priority_id` varchar, `triggering_signal_ids`* jsonb, `tcs_presence`* varchar, `related_crm_opportunity_ids`* jsonb, `capability_ids`* jsonb, `offering_matches`* jsonb, `engagement_recommendations`* jsonb, `solution_summary`* text, `expected_outcomes`* jsonb, `value_low` numeric, `value_high` numeric, `value_currency` varchar, `value_period` varchar, `value_method` text, `value_assumptions`* jsonb, `value_classification`* varchar, `supporting_evidence_ids`* jsonb, `contradicting_evidence_ids`* jsonb, `assumptions`* jsonb, `risks`* jsonb, `next_action` text, `required_validation`* jsonb, `classification`* varchar, `lifecycle_state`* varchar, `dedupe_key`* varchar, `duplicate_of` varchar, `version`* integer, `origin`* varchar, `agent_run_id` varchar, `validation_status`* varchar, `validation_findings`* jsonb, `owner_user_id` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; business_unit_id → business_units; owner_user_id → users; practice_id → service_practices; priority_id → strategic_priorities; whitespace_candidate_id → whitespace_candidates  
Unique: (code); (account_id, dedupe_key)  

**`opportunity_scores`**: `id`* varchar, `hypothesis_id`* varchar, `policy_id`* varchar, `policy_version`* integer, `factors`* jsonb, `commercial_attractiveness` float, `evidence_confidence` float, `confidence_components`* jsonb, `effective_priority` float, `right_to_win` float, `right_to_win_components`* jsonb, `scoring_coverage`* float, `status`* varchar, `is_current`* boolean, `inputs_hash`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: hypothesis_id → opportunity_hypotheses; policy_id → scoring_policies  

**`scoring_policies`**: `id`* varchar, `name`* varchar, `version`* integer, `weights`* jsonb, `rubrics`* jsonb, `confidence_weights`* jsonb, `required_factors`* jsonb, `status`* varchar, `is_active`* boolean, `approved_by` varchar, `approved_at` datetime, `notes`* text, `created_at`* datetime, `updated_at`* datetime  
Unique: (name, version)  

**`pursuit_plans`**: `id`* varchar, `hypothesis_id`* varchar, `account_id`* varchar, `start_date`* date, `status`* varchar, `owner_user_id` varchar, `generation_method`* varchar, `leadership_review_notes` text, `crm_opportunity_ids`* jsonb, `version`* integer, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; hypothesis_id → opportunity_hypotheses; owner_user_id → users  

**`pursuit_actions`**: `id`* varchar, `plan_id`* varchar, `phase`* varchar, `title`* varchar, `description`* text, `stakeholder_role` varchar, `owner_user_id` varchar, `owner_name` varchar, `owner_status`* varchar, `due_date` date, `status`* varchar, `depends_on`* jsonb, `blocker` text, `escalated`* boolean, `progress`* integer, `is_qualification_criterion`* boolean, `sort_order`* integer, `completed_at` datetime, `created_at`* datetime, `updated_at`* datetime  
FK: owner_user_id → users; plan_id → pursuit_plans  

**`leadership_validations`**: `id`* varchar, `hypothesis_id`* varchar, `template_id`* varchar, `template_version`* integer, `reviewer_id`* varchar, `answers`* jsonb, `outcome`* varchar, `comments` text, `follow_ups`* jsonb, `review_date`* date, `created_at`* datetime, `updated_at`* datetime  
FK: hypothesis_id → opportunity_hypotheses; reviewer_id → users; template_id → validation_question_templates  

**`validation_question_templates`**: `id`* varchar, `name`* varchar, `version`* integer, `scope`* jsonb, `questions`* jsonb, `is_active`* boolean, `created_at`* datetime, `updated_at`* datetime  

**`lifecycle_transitions`**: `id`* varchar, `hypothesis_id`* varchar, `from_state`* varchar, `to_state`* varchar, `actor_id`* varchar, `actor_type`* varchar, `comment` text, `occurred_at`* datetime  
FK: hypothesis_id → opportunity_hypotheses  

**`hypothesis_crm_links`**: `id`* varchar, `hypothesis_id`* varchar, `crm_opportunity_id`* varchar, `link_type`* varchar, `linked_by`* varchar, `pipeline_at_link` numeric, `qualification_at_link` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: crm_opportunity_id → crm_opportunities; hypothesis_id → opportunity_hypotheses  
Unique: (hypothesis_id, crm_opportunity_id)  

### Evidence & knowledge

**`source_documents`**: `id`* varchar, `account_id` varchar, `title`* varchar, `source_type`* varchar, `origin`* varchar, `filename` varchar, `url` text, `storage_key` varchar, `mime_type` varchar, `size_bytes` integer, `sha256` varchar, `version`* integer, `publication_date` date, `retrieved_at` datetime, `credibility` float, `access_scope`* varchar, `is_synthetic`* boolean, `parse_status`* varchar, `parse_error` text, `uploaded_by` varchar, `meta`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts  

**`source_passages`**: `id`* varchar, `document_id`* varchar, `account_id` varchar, `ordinal`* integer, `text`* text, `location`* jsonb, `tsv` tsvector, `embedding` vector, `embedding_model` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: document_id → source_documents  

**`evidence_records`**: `id`* varchar, `account_id` varchar, `document_id` varchar, `passage_id` varchar, `source_type`* varchar, `source_name`* varchar, `source_ref` text, `location`* jsonb, `excerpt` text, `structured_field`* jsonb, `assertion` text, `assertion_key` varchar, `assertion_value` text, `publication_date` date, `retrieved_at` datetime, `effective_date` date, `source_credibility` float, `extraction_confidence` float, `extraction_method`* varchar, `source_version` integer, `classification`* varchar, `verification_state`* varchar, `access_scope`* varchar, `conflict_group` varchar, `created_by` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; document_id → source_documents; passage_id → source_passages  

**`entity_evidence_links`**: `id`* varchar, `evidence_id`* varchar, `entity_type`* varchar, `entity_id`* varchar, `relation`* varchar, `account_id` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: evidence_id → evidence_records  
Unique: (evidence_id, entity_type, entity_id, relation)  

**`evidence_conflicts`**: `id`* varchar, `account_id` varchar, `assertion_key`* varchar, `evidence_ids`* jsonb, `status`* varchar, `resolution` text, `preferred_evidence_id` varchar, `resolved_by` varchar, `created_at`* datetime, `updated_at`* datetime  

**`graph_nodes`**: `id`* varchar, `account_id` varchar, `node_class`* varchar, `ref_id` varchar, `label`* varchar, `normalized_label`* varchar, `aliases`* jsonb, `properties`* jsonb, `classification`* varchar, `confidence` float, `access_scope`* varchar, `merged_into` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; node_class → ontology_classes  
Unique: (account_id, node_class, ref_id)  

**`graph_edges`**: `id`* varchar, `account_id` varchar, `source_id`* varchar, `target_id`* varchar, `edge_type`* varchar, `evidence_ids`* jsonb, `provenance`* varchar, `confidence` float, `effective_date` date, `classification`* varchar, `access_scope`* varchar, `properties`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; source_id → graph_nodes; target_id → graph_nodes  
Unique: (source_id, target_id, edge_type)  

**`ontology_classes`**: `name`* varchar, `description`* text, `parent` varchar, `table_name` varchar, `version`* varchar, `created_at`* datetime, `updated_at`* datetime  

**`ontology_relationships`**: `id`* varchar, `edge_type`* varchar, `source_class`* varchar, `target_class`* varchar, `description`* text, `created_at`* datetime, `updated_at`* datetime  
FK: source_class → ontology_classes; target_class → ontology_classes  
Unique: (edge_type, source_class, target_class)  

### Operations & governance

**`account_permissions`**: `id`* varchar, `user_id`* varchar, `account_id`* varchar, `access_level`* varchar, `financial_access`* boolean, `restricted_document_access`* boolean, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; user_id → users  
Unique: (user_id, account_id)  

**`agent_execution_steps`**: `id`* varchar, `run_id`* varchar, `step_key`* varchar, `agent`* varchar, `agent_version`* varchar, `status`* varchar, `attempt`* integer, `max_attempts`* integer, `depends_on`* jsonb, `input`* jsonb, `output`* jsonb, `trace`* jsonb, `validation`* jsonb, `error` text, `started_at` datetime, `finished_at` datetime, `duration_ms` integer, `cost_usd`* float, `tokens_in`* integer, `tokens_out`* integer, `created_at`* datetime, `updated_at`* datetime  
FK: run_id → agent_runs  

**`agent_runs`**: `id`* varchar, `account_id` varchar, `workflow`* varchar, `workflow_version`* varchar, `status`* varchar, `params`* jsonb, `result`* jsonb, `error` text, `requested_by` varchar, `started_at` datetime, `finished_at` datetime, `cancel_requested`* boolean, `budget_usd` float, `cost_usd`* float, `tokens_in`* integer, `tokens_out`* integer, `resumed_from` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts  

**`ask_sessions`**: `id`* varchar, `user_id`* varchar, `account_id` varchar, `title`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; user_id → users  

**`ask_turns`**: `id`* varchar, `session_id`* varchar, `account_id` varchar, `question`* text, `plan`* jsonb, `entities`* jsonb, `response`* jsonb, `planner`* varchar, `status`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: session_id → ask_sessions  

**`audit_logs`**: `id`* varchar, `occurred_at`* datetime, `actor_id` varchar, `actor_type`* varchar, `account_id` varchar, `action`* varchar, `entity_type`* varchar, `entity_id` varchar, `payload`* jsonb, `correlation_id` varchar  

**`background_jobs`**: `id`* varchar, `kind`* varchar, `payload`* jsonb, `status`* varchar, `attempts`* integer, `max_attempts`* integer, `scheduled_for` datetime, `locked_at` datetime, `error` text, `idempotency_key` varchar, `created_at`* datetime, `updated_at`* datetime  
Unique: (idempotency_key)  

**`data_quality_issues`**: `id`* varchar, `account_id`* varchar, `ingestion_job_id` varchar, `issue_type`* varchar, `severity`* varchar, `message`* text, `entity_type` varchar, `entity_id` varchar, `lineage`* jsonb, `details`* jsonb, `status`* varchar, `is_review_item`* boolean, `resolution`* jsonb, `resolved_by` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; ingestion_job_id → ingestion_jobs  

**`fx_rates`**: `id`* varchar, `base_currency`* varchar, `quote_currency`* varchar, `rate`* numeric, `rate_date`* date, `source`* varchar, `created_at`* datetime, `updated_at`* datetime  
Unique: (base_currency, quote_currency, rate_date, source)  

**`ingestion_jobs`**: `id`* varchar, `account_id`* varchar, `document_id` varchar, `filename`* varchar, `file_sha256`* varchar, `source_system`* varchar, `status`* varchar, `snapshot_date` date, `profile`* jsonb, `preview`* jsonb, `summary`* jsonb, `mapping_hash` varchar, `error` text, `created_by` varchar, `committed_at` datetime, `rolled_back_at` datetime, `supersedes_job_id` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; document_id → source_documents  

**`ingestion_mappings`**: `id`* varchar, `job_id`* varchar, `sheet_name`* varchar, `sheet_role`* varchar, `header_rows`* jsonb, `data_start_row`* integer, `columns`* jsonb, `defaults`* jsonb, `status`* varchar, `confirmed_by` varchar, `created_at`* datetime, `updated_at`* datetime  
FK: job_id → ingestion_jobs  

**`integration_configs`**: `name`* varchar, `kind`* varchar, `enabled`* boolean, `settings`* jsonb, `last_test_status`* varchar, `last_test_at` datetime, `last_test_message` text, `created_at`* datetime, `updated_at`* datetime  

**`learning_proposals`**: `id`* varchar, `account_id` varchar, `proposal_type`* varchar, `payload`* jsonb, `rationale`* text, `feedback_ids`* jsonb, `status`* varchar, `reviewed_by` varchar, `created_at`* datetime, `updated_at`* datetime  

**`model_usage`**: `id`* varchar, `account_id` varchar, `run_id` varchar, `step_id` varchar, `provider`* varchar, `model`* varchar, `purpose`* varchar, `tokens_in`* integer, `tokens_out`* integer, `cost_usd`* numeric, `latency_ms` integer, `success`* boolean, `error` text, `created_at`* datetime, `updated_at`* datetime  

**`notifications`**: `id`* varchar, `user_id` varchar, `account_id` varchar, `kind`* varchar, `title`* varchar, `body`* text, `link` varchar, `read`* boolean, `created_at`* datetime, `updated_at`* datetime  
FK: user_id → users  

**`quarantined_records`**: `id`* varchar, `ingestion_job_id`* varchar, `account_id`* varchar, `sheet_name`* varchar, `row_number`* integer, `raw`* jsonb, `reasons`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: ingestion_job_id → ingestion_jobs  

**`roles`**: `name`* varchar, `description`* text, `permissions`* jsonb, `created_at`* datetime, `updated_at`* datetime  

**`schedules`**: `id`* varchar, `account_id` varchar, `workflow`* varchar, `interval_minutes`* integer, `enabled`* boolean, `last_run_at` datetime, `params`* jsonb, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts  

**`user_feedback`**: `id`* varchar, `account_id` varchar, `user_id`* varchar, `entity_type`* varchar, `entity_id`* varchar, `category`* varchar, `comment` text, `correction`* jsonb, `status`* varchar, `created_at`* datetime, `updated_at`* datetime  
FK: account_id → accounts; user_id → users  

**`users`**: `id`* varchar, `email`* varchar, `full_name`* varchar, `password_hash` varchar, `role`* varchar, `is_active`* boolean, `sso_subject` varchar, `last_login_at` datetime, `created_at`* datetime, `updated_at`* datetime  
FK: role → roles  
Unique: (email)  

`*` = NOT NULL.
<!-- GENERATED:END -->
