"""Pursuit intelligence: whitespace, hypotheses, scoring, plans, validation, lifecycle (Stages 4-5)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_id, utcnow

MONEY = Numeric(20, 2)


class WhitespaceCandidate(Base, TimestampMixin):
    """Output of a discovery strategy for a BU x practice (or BU x problem) context."""
    __tablename__ = "whitespace_candidates"
    __table_args__ = (UniqueConstraint("account_id", "dedupe_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    whitespace_class: Mapped[str] = mapped_column(String(30), nullable=False)
    coverage_state: Mapped[str] = mapped_column(String(30), default="unknown")
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="")
    demand_signal_ids: Mapped[list] = mapped_column(JSONB, default=list)
    problem_ids: Mapped[list] = mapped_column(JSONB, default=list)
    priority_ids: Mapped[list] = mapped_column(JSONB, default=list)
    crm_opportunity_ids: Mapped[list] = mapped_column(JSONB, default=list)
    capability_ids: Mapped[list] = mapped_column(JSONB, default=list)
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    strategy: Mapped[str] = mapped_column(String(60), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(20), default="1")
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="candidate")  # candidate | promoted | dismissed | needs_validation
    agent_run_id: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)


class OpportunityHypothesis(Base, TimestampMixin):
    """Internal hypothesis. NEVER official CRM pipeline; linked to CRM records only via crm_links."""
    __tablename__ = "opportunity_hypotheses"
    __table_args__ = (UniqueConstraint("account_id", "dedupe_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    whitespace_candidate_id: Mapped[str | None] = mapped_column(ForeignKey("whitespace_candidates.id", ondelete="SET NULL"))
    whitespace_class: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    business_problem: Mapped[str] = mapped_column(Text, default="")
    priority_id: Mapped[str | None] = mapped_column(ForeignKey("strategic_priorities.id", ondelete="SET NULL"))
    triggering_signal_ids: Mapped[list] = mapped_column(JSONB, default=list)
    tcs_presence: Mapped[str] = mapped_column(String(30), default="unknown")  # CoverageState
    related_crm_opportunity_ids: Mapped[list] = mapped_column(JSONB, default=list)
    capability_ids: Mapped[list] = mapped_column(JSONB, default=list)
    offering_matches: Mapped[list] = mapped_column(JSONB, default=list)  # [{offering_id, name, offering_type, score, explanation, gaps}]
    engagement_recommendations: Mapped[list] = mapped_column(JSONB, default=list)  # engagement formats, e.g. Immersion Day
    solution_summary: Mapped[str] = mapped_column(Text, default="")
    expected_outcomes: Mapped[list] = mapped_column(JSONB, default=list)
    value_low: Mapped[Decimal | None] = mapped_column(MONEY)
    value_high: Mapped[Decimal | None] = mapped_column(MONEY)
    value_currency: Mapped[str | None] = mapped_column(String(3))
    value_period: Mapped[str | None] = mapped_column(String(40))
    value_method: Mapped[str | None] = mapped_column(Text)
    value_assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    value_classification: Mapped[str] = mapped_column(String(30), default="unknown")
    supporting_evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    contradicting_evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    risks: Mapped[list] = mapped_column(JSONB, default=list)
    next_action: Mapped[str | None] = mapped_column(Text)
    required_validation: Mapped[list] = mapped_column(JSONB, default=list)
    classification: Mapped[str] = mapped_column(String(30), default="ai_inferred")
    lifecycle_state: Mapped[str] = mapped_column(String(40), default="discovered")
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)
    duplicate_of: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)
    origin: Mapped[str] = mapped_column(String(30), default="agent")
    agent_run_id: Mapped[str | None] = mapped_column(String(36))
    validation_status: Mapped[str] = mapped_column(String(20), default="not_run")  # not_run | passed | warnings | blocked
    validation_findings: Mapped[list] = mapped_column(JSONB, default=list)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class HypothesisCrmLink(Base, TimestampMixin):
    __tablename__ = "hypothesis_crm_links"
    __table_args__ = (UniqueConstraint("hypothesis_id", "crm_opportunity_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey("opportunity_hypotheses.id", ondelete="CASCADE"), nullable=False)
    crm_opportunity_id: Mapped[str] = mapped_column(ForeignKey("crm_opportunities.id", ondelete="CASCADE"), nullable=False)
    link_type: Mapped[str] = mapped_column(String(20), default="linked")  # linked | created_from
    linked_by: Mapped[str] = mapped_column(String(36), nullable=False)
    pipeline_at_link: Mapped[Decimal | None] = mapped_column(MONEY)
    qualification_at_link: Mapped[str | None] = mapped_column(String(20))


class LifecycleTransition(Base):
    """Append-only lifecycle history."""
    __tablename__ = "lifecycle_transitions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey("opportunity_hypotheses.id", ondelete="CASCADE"), nullable=False, index=True)
    from_state: Mapped[str] = mapped_column(String(40), nullable=False)
    to_state: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(20), default="user")
    comment: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScoringPolicy(Base, TimestampMixin):
    __tablename__ = "scoring_policies"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    weights: Mapped[dict] = mapped_column(JSONB, nullable=False)
    rubrics: Mapped[dict] = mapped_column(JSONB, default=dict)
    confidence_weights: Mapped[dict] = mapped_column(JSONB, default=dict)
    required_factors: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | retired
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str] = mapped_column(Text, default="")


class OpportunityScore(Base, TimestampMixin):
    __tablename__ = "opportunity_scores"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey("opportunity_hypotheses.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("scoring_policies.id"), nullable=False)
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    factors: Mapped[dict] = mapped_column(JSONB, nullable=False)  # {factor: {score|None, explanation, evidence_ids, inputs}}
    commercial_attractiveness: Mapped[float | None] = mapped_column(Float)
    evidence_confidence: Mapped[float | None] = mapped_column(Float)
    confidence_components: Mapped[dict] = mapped_column(JSONB, default=dict)
    effective_priority: Mapped[float | None] = mapped_column(Float)
    right_to_win: Mapped[float | None] = mapped_column(Float)
    right_to_win_components: Mapped[dict] = mapped_column(JSONB, default=dict)
    scoring_coverage: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="complete")  # complete | provisional | incomplete
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    inputs_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class ValidationQuestionTemplate(Base, TimestampMixin):
    __tablename__ = "validation_question_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    scope: Mapped[dict] = mapped_column(JSONB, default=dict)  # {account_id?, industry?, business_unit_id?, stage?}
    questions: Mapped[list] = mapped_column(JSONB, nullable=False)  # [{key, text, required}]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class LeadershipValidation(Base, TimestampMixin):
    __tablename__ = "leadership_validations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey("opportunity_hypotheses.id", ondelete="CASCADE"), nullable=False, index=True)
    template_id: Mapped[str] = mapped_column(ForeignKey("validation_question_templates.id"), nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    answers: Mapped[list] = mapped_column(JSONB, nullable=False)  # [{key, answer: yes|no|partial|unknown, comment, evidence_ids}]
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # approved | rejected | needs_info
    comments: Mapped[str | None] = mapped_column(Text)
    follow_ups: Mapped[list] = mapped_column(JSONB, default=list)
    review_date: Mapped[date] = mapped_column(Date, nullable=False)


class PursuitPlan(Base, TimestampMixin):
    __tablename__ = "pursuit_plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey("opportunity_hypotheses.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | active | completed | cancelled
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    generation_method: Mapped[str] = mapped_column(String(40), default="template")  # template | agent:<model>
    leadership_review_notes: Mapped[str | None] = mapped_column(Text)
    crm_opportunity_ids: Mapped[list] = mapped_column(JSONB, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class PursuitAction(Base, TimestampMixin):
    __tablename__ = "pursuit_actions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(ForeignKey("pursuit_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    phase: Mapped[str] = mapped_column(String(30), nullable=False)  # first_engagement | opportunity_creation | qualification
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    stakeholder_role: Mapped[str | None] = mapped_column(String(200))
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    owner_name: Mapped[str | None] = mapped_column(String(200))
    owner_status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | accepted
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | accepted | in_progress | blocked | done | cancelled
    depends_on: Mapped[list] = mapped_column(JSONB, default=list)
    blocker: Mapped[str | None] = mapped_column(Text)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    is_qualification_criterion: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
