"""Account and customer business structure (Stage 1: Client Business Mapping)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, Float, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_id


class Industry(Base, TimestampMixin):
    __tablename__ = "industries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("industries.id"))
    description: Mapped[str] = mapped_column(Text, default="")


class Account(Base, TimestampMixin):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(300))
    industry_id: Mapped[str | None] = mapped_column(ForeignKey("industries.id"))
    sub_industry: Mapped[str | None] = mapped_column(String(120))
    headquarters: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    reporting_currency: Mapped[str] = mapped_column(String(3), default="USD")
    description: Mapped[str] = mapped_column(Text, default="")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)  # synthetic demo/test fixture
    status: Mapped[str] = mapped_column(String(20), default="active")
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)


class BusinessUnit(Base, TimestampMixin):
    """Business units, horizontal functions, segments, subsidiaries of a customer."""
    __tablename__ = "business_units"
    __table_args__ = (UniqueConstraint("account_id", "name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit_type: Mapped[str] = mapped_column(String(30), default="business_unit")
    description: Mapped[str] = mapped_column(Text, default="")
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    geography: Mapped[str | None] = mapped_column(String(120))
    origin: Mapped[str] = mapped_column(String(30), default="manual")  # manual | import | agent
    classification: Mapped[str] = mapped_column(String(30), default="source_backed")
    review_status: Mapped[str] = mapped_column(String(20), default="approved")  # proposed | approved | rejected


class BusinessFunction(Base, TimestampMixin):
    """Functional processes within a BU (e.g. Claims Operations within Claims & Payment Integrity)."""
    __tablename__ = "business_functions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")


class ExecutiveRole(Base, TimestampMixin):
    __tablename__ = "executive_roles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)  # e.g. CIO, CFO, Chief Medical Officer
    category: Mapped[str] = mapped_column(String(60), default="cxo")


class Executive(Base, TimestampMixin):
    """Named customer executive. Only created with verified evidence."""
    __tablename__ = "executives"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    role_id: Mapped[str | None] = mapped_column(ForeignKey("executive_roles.id"))
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)


class StrategicPriority(Base, TimestampMixin):
    __tablename__ = "strategic_priorities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    theme: Mapped[str | None] = mapped_column(String(120))
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    confidence: Mapped[float | None] = mapped_column(Float)
    effective_date: Mapped[date | None] = mapped_column(Date)
    origin: Mapped[str] = mapped_column(String(30), default="manual")


class BusinessProblem(Base, TimestampMixin):
    __tablename__ = "business_problems"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    priority_id: Mapped[str | None] = mapped_column(ForeignKey("strategic_priorities.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    origin: Mapped[str] = mapped_column(String(30), default="manual")


class BusinessSignal(Base, TimestampMixin):
    """Business triggers / market signals: announcements, regulation, M&A, investments."""
    __tablename__ = "business_signals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    signal_type: Mapped[str] = mapped_column(String(60), default="announcement")  # investment, regulatory, acquisition, partnership, earnings, leadership_change, technology
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    signal_date: Mapped[date | None] = mapped_column(Date)
    impact: Mapped[str | None] = mapped_column(String(20))   # high | medium | low
    urgency: Mapped[str | None] = mapped_column(String(20))
    actionability: Mapped[str | None] = mapped_column(String(20))
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    origin: Mapped[str] = mapped_column(String(30), default="manual")
    dedupe_key: Mapped[str | None] = mapped_column(String(64), index=True)


class FinancialMetric(Base, TimestampMixin):
    """Customer-reported financial metrics (e.g. revenue, opex, IT spend). Never fabricated."""
    __tablename__ = "financial_metrics"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("business_units.id", ondelete="SET NULL"))
    metric_name: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric(24, 4))
    unit: Mapped[str | None] = mapped_column(String(30))
    currency: Mapped[str | None] = mapped_column(String(3))
    period: Mapped[str | None] = mapped_column(String(30))
    as_of: Mapped[date | None] = mapped_column(Date)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    range_low: Mapped[Decimal | None] = mapped_column(Numeric(24, 4))
    range_high: Mapped[Decimal | None] = mapped_column(Numeric(24, 4))
    method: Mapped[str | None] = mapped_column(Text)
