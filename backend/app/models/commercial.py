"""Commercial data: presence, revenue, CRM pipeline, capability catalog (Stages 2-3)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_id

MONEY = Numeric(20, 2)


class ServicePractice(Base, TimestampMixin):
    """Configurable practice taxonomy. Not asserted to be the official TCS taxonomy."""
    __tablename__ = "service_practices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    code: Mapped[str | None] = mapped_column(String(40), unique=True)
    category: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    taxonomy_version: Mapped[str] = mapped_column(String(40), default="illustrative-v1")
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(30), default="catalog")
    sort_order: Mapped[int] = mapped_column(default=100)


class Capability(Base, TimestampMixin):
    __tablename__ = "capabilities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    practice_id: Mapped[str] = mapped_column(ForeignKey("service_practices.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    industries: Mapped[list] = mapped_column(JSONB, default=list)
    problems_addressed: Mapped[list] = mapped_column(JSONB, default=list)
    processes: Mapped[list] = mapped_column(JSONB, default=list)
    accelerators: Mapped[list] = mapped_column(JSONB, default=list)
    reference_engagements: Mapped[list] = mapped_column(JSONB, default=list)
    outcomes: Mapped[list] = mapped_column(JSONB, default=list)
    prerequisites: Mapped[list] = mapped_column(JSONB, default=list)
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    maturity: Mapped[str | None] = mapped_column(String(30))  # emerging | established | leading
    is_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    owner: Mapped[str | None] = mapped_column(String(200))
    source_documents: Mapped[list] = mapped_column(JSONB, default=list)
    catalog_version: Mapped[str] = mapped_column(String(40), default="illustrative-v1")
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    classification: Mapped[str] = mapped_column(String(30), default="illustrative")


OFFERING_TYPES = ("platform", "accelerator", "solution", "engagement_format")


class Solution(Base, TimestampMixin):
    """TCS offering: platform / IP, accelerator, industry solution, or engagement format (e.g. Immersion Day).
    Only APPROVED offerings with a description are matched; nothing about an offering is invented by the platform."""
    __tablename__ = "solutions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    capability_id: Mapped[str | None] = mapped_column(ForeignKey("capabilities.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    offering_type: Mapped[str] = mapped_column(String(30), default="solution")
    description: Mapped[str] = mapped_column(Text, default="")
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    industries: Mapped[list] = mapped_column(JSONB, default=list)
    problems_addressed: Mapped[list] = mapped_column(JSONB, default=list)
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    outcomes: Mapped[list] = mapped_column(JSONB, default=list)
    prerequisites: Mapped[list] = mapped_column(JSONB, default=list)
    applies_to: Mapped[list] = mapped_column(JSONB, default=list)  # engagement formats: offering types they showcase
    is_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    owner: Mapped[str | None] = mapped_column(String(200))
    source_documents: Mapped[list] = mapped_column(JSONB, default=list)
    catalog_version: Mapped[str] = mapped_column(String(40), default="illustrative-v1")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    classification: Mapped[str] = mapped_column(String(30), default="illustrative")


class Engagement(Base, TimestampMixin):
    """Existing TCS engagement at the customer (verified presence when classification=actual/human_validated)."""
    __tablename__ = "engagements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    renewal_date: Mapped[date | None] = mapped_column(Date)
    tcv: Mapped[Decimal | None] = mapped_column(MONEY)
    currency: Mapped[str | None] = mapped_column(String(3))
    delivery_locations: Mapped[list] = mapped_column(JSONB, default=list)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    ingestion_job_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_jobs.id", ondelete="SET NULL"), index=True)


class AccountRevenue(Base, TimestampMixin):
    """Recognized/actual TCS revenue. Missing rows mean UNKNOWN, never zero."""
    __tablename__ = "account_revenue"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    revenue_type: Mapped[str] = mapped_column(String(20), default="recognized")  # recognized | actual | estimated
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    classification: Mapped[str] = mapped_column(String(30), default="actual")
    ingestion_job_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_jobs.id", ondelete="SET NULL"), index=True)
    source_row: Mapped[dict] = mapped_column(JSONB, default=dict)


class Competitor(Base, TimestampMixin):
    __tablename__ = "competitors"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    # reference_list = name-only market competitor list (no facts asserted); user = added by a user
    origin: Mapped[str] = mapped_column(String(30), default="user")


class CompetitorPresence(Base, TimestampMixin):
    __tablename__ = "competitor_presence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    competitor_id: Mapped[str] = mapped_column(ForeignKey("competitors.id", ondelete="CASCADE"), nullable=False)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    practice_id: Mapped[str | None] = mapped_column(ForeignKey("service_practices.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text, default="")
    contract_end: Mapped[date | None] = mapped_column(Date)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    relationship: Mapped[str] = mapped_column(String(30), default="incumbent")  # incumbent | competing_bid | partner | former_incumbent
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    created_by: Mapped[str | None] = mapped_column(String(36))


class FxRate(Base, TimestampMixin):
    """Explicit dated FX source; required before aggregating different currencies."""
    __tablename__ = "fx_rates"
    __table_args__ = (UniqueConstraint("base_currency", "quote_currency", "rate_date", "source"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)


class StageMapping(Base, TimestampMixin):
    """Configurable CRM raw stage -> normalized stage and qualification state (per account or global)."""
    __tablename__ = "stage_mappings"
    __table_args__ = (UniqueConstraint("account_id", "source_system", "raw_stage"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    source_system: Mapped[str] = mapped_column(String(60), default="*")
    raw_stage: Mapped[str] = mapped_column(String(120), nullable=False)  # normalized lower-case
    normalized_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    qualification_state: Mapped[str] = mapped_column(String(20), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)


class CrmOpportunity(Base, TimestampMixin):
    """Canonical CRM opportunity keyed by (account, source_system, crm_id). Current values mirror latest snapshot."""
    __tablename__ = "crm_opportunities"
    __table_args__ = (UniqueConstraint("account_id", "source_system", "crm_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    source_system: Mapped[str] = mapped_column(String(60), nullable=False, default="crm")
    crm_id: Mapped[str] = mapped_column(String(120), nullable=False)
    id_resolution: Mapped[str] = mapped_column(String(20), default="source")  # source | synthesized (unresolved -> review)
    first_ingestion_job_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_jobs.id", ondelete="SET NULL"))
    latest_snapshot_id: Mapped[str | None] = mapped_column(String(36))
    # denormalized current values (recomputed from latest snapshot; never hand-edited)
    name: Mapped[str | None] = mapped_column(String(500))
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"), index=True)
    raw_stage: Mapped[str | None] = mapped_column(String(120))
    normalized_stage: Mapped[str] = mapped_column(String(30), default="unknown")
    qualification_state: Mapped[str] = mapped_column(String(20), default="unknown")
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    amount_type: Mapped[str] = mapped_column(String(20), default="tcv")  # tcv | acv | estimated
    amount_status: Mapped[str] = mapped_column(String(20), default="actual")  # actual | missing | conflicting
    currency: Mapped[str | None] = mapped_column(String(3))
    close_date: Mapped[date | None] = mapped_column(Date)
    owner: Mapped[str | None] = mapped_column(String(200))
    snapshot_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CrmOpportunitySnapshot(Base, TimestampMixin):
    """Immutable per-import snapshot of an opportunity, enabling as-of analysis and movement comparison."""
    __tablename__ = "crm_opportunity_snapshots"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "ingestion_job_id"),
        Index("ix_snap_account_date", "account_id", "snapshot_date"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("crm_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    ingestion_job_id: Mapped[str] = mapped_column(ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str | None] = mapped_column(String(500))
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    raw_business_unit: Mapped[str | None] = mapped_column(String(300))
    bu_mapping_confidence: Mapped[float | None] = mapped_column(Float)
    raw_stage: Mapped[str | None] = mapped_column(String(120))
    normalized_stage: Mapped[str] = mapped_column(String(30), default="unknown")
    raw_qualification: Mapped[str | None] = mapped_column(String(120))
    qualification_state: Mapped[str] = mapped_column(String(20), default="unknown")
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    raw_amount: Mapped[str | None] = mapped_column(String(120))
    amount_type: Mapped[str] = mapped_column(String(20), default="tcv")
    amount_status: Mapped[str] = mapped_column(String(20), default="actual")
    currency: Mapped[str | None] = mapped_column(String(3))
    close_date: Mapped[date | None] = mapped_column(Date)
    owner: Mapped[str | None] = mapped_column(String(200))
    lineage: Mapped[list] = mapped_column(JSONB, default=list)  # [{workbook, sheet, row}]
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)


class OpportunityPracticeMapping(Base, TimestampMixin):
    """Many-to-many opportunity x practice within a snapshot. allocated_amount only when explicitly allocated."""
    __tablename__ = "opportunity_practice_mappings"
    __table_args__ = (UniqueConstraint("snapshot_id", "practice_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("crm_opportunity_snapshots.id", ondelete="CASCADE"), nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("crm_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    practice_id: Mapped[str] = mapped_column(ForeignKey("service_practices.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    raw_practice: Mapped[str | None] = mapped_column(String(300))
    practice_mapping_confidence: Mapped[float | None] = mapped_column(Float)
    allocated_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    allocation_method: Mapped[str] = mapped_column(String(20), default="none")  # explicit | none
    mapping_confidence_source: Mapped[float | None] = mapped_column(Float)  # confidence value provided by source
    review_status: Mapped[str] = mapped_column(String(20), default="approved")  # approved | needs_review | corrected
    lineage: Mapped[list] = mapped_column(JSONB, default=list)
