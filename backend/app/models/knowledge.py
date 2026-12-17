"""Evidence, documents, ontology and typed knowledge graph (PostgreSQL-backed)."""
from __future__ import annotations

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, new_id


class SourceDocument(Base, TimestampMixin):
    __tablename__ = "source_documents"
    __table_args__ = (Index("ix_srcdoc_account_hash", "account_id", "sha256"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)  # null = global (e.g. capability docs)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)  # workbook, crm_export, pdf, docx, pptx, text, web_page, json, api
    origin: Mapped[str] = mapped_column(String(20), default="internal")  # internal | external
    filename: Mapped[str | None] = mapped_column(String(500))
    url: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    publication_date: Mapped[date | None] = mapped_column(Date)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    credibility: Mapped[float | None] = mapped_column(Float)  # source credibility 0-1 (distinct from model confidence)
    access_scope: Mapped[str] = mapped_column(String(20), default="account")  # account | restricted | public
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    parse_status: Mapped[str] = mapped_column(String(20), default="pending")
    parse_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[str | None] = mapped_column(String(36))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)


class SourcePassage(Base, TimestampMixin):
    __tablename__ = "source_passages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("source_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(String(36), index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[dict] = mapped_column(JSONB, default=dict)  # {page}, {slide}, {sheet,row}, {paragraph}
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', coalesce(text, ''))", persisted=True))
    embedding = mapped_column(Vector(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(80))


Index("ix_passage_tsv", SourcePassage.tsv, postgresql_using="gin")


class EvidenceRecord(Base, TimestampMixin):
    __tablename__ = "evidence_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("source_documents.id", ondelete="SET NULL"), index=True)
    passage_id: Mapped[str | None] = mapped_column(ForeignKey("source_passages.id", ondelete="SET NULL"))
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(String(500), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text)  # URL or internal reference
    location: Mapped[dict] = mapped_column(JSONB, default=dict)  # page / sheet+row+column
    excerpt: Mapped[str | None] = mapped_column(Text)
    structured_field: Mapped[dict] = mapped_column(JSONB, default=dict)
    assertion: Mapped[str | None] = mapped_column(Text)  # the claim this evidence supports
    assertion_key: Mapped[str | None] = mapped_column(String(300), index=True)  # e.g. "bu:<id>:priority" for conflict detection
    assertion_value: Mapped[str | None] = mapped_column(Text)
    publication_date: Mapped[date | None] = mapped_column(Date)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_date: Mapped[date | None] = mapped_column(Date)
    source_credibility: Mapped[float | None] = mapped_column(Float)
    extraction_confidence: Mapped[float | None] = mapped_column(Float)
    extraction_method: Mapped[str] = mapped_column(String(60), default="manual")  # manual, deterministic_parser, llm:<model>, import
    source_version: Mapped[int | None] = mapped_column(Integer)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    verification_state: Mapped[str] = mapped_column(String(20), default="unverified")
    access_scope: Mapped[str] = mapped_column(String(20), default="account")
    conflict_group: Mapped[str | None] = mapped_column(String(36), index=True)
    created_by: Mapped[str | None] = mapped_column(String(36))


class EntityEvidenceLink(Base, TimestampMixin):
    __tablename__ = "entity_evidence_links"
    __table_args__ = (UniqueConstraint("evidence_id", "entity_type", "entity_id", "relation"),
                      Index("ix_eel_entity", "entity_type", "entity_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence_records.id", ondelete="CASCADE"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    relation: Mapped[str] = mapped_column(String(20), default="supports")  # supports | contradicts | context
    account_id: Mapped[str | None] = mapped_column(String(36), index=True)


class EvidenceConflict(Base, TimestampMixin):
    """Contradictory assertions are preserved and routed to a resolution workflow."""
    __tablename__ = "evidence_conflicts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(String(36), index=True)
    assertion_key: Mapped[str] = mapped_column(String(300), nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | resolved
    resolution: Mapped[str | None] = mapped_column(Text)
    preferred_evidence_id: Mapped[str | None] = mapped_column(String(36))
    resolved_by: Mapped[str | None] = mapped_column(String(36))


class OntologyClass(Base, TimestampMixin):
    __tablename__ = "ontology_classes"
    name: Mapped[str] = mapped_column(String(60), primary_key=True)
    description: Mapped[str] = mapped_column(Text, default="")
    parent: Mapped[str | None] = mapped_column(String(60))
    table_name: Mapped[str | None] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(20), default="1")


class OntologyRelationship(Base, TimestampMixin):
    __tablename__ = "ontology_relationships"
    __table_args__ = (UniqueConstraint("edge_type", "source_class", "target_class"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    edge_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_class: Mapped[str] = mapped_column(ForeignKey("ontology_classes.name"), nullable=False)
    target_class: Mapped[str] = mapped_column(ForeignKey("ontology_classes.name"), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")


class GraphNode(Base, TimestampMixin):
    __tablename__ = "graph_nodes"
    __table_args__ = (UniqueConstraint("account_id", "node_class", "ref_id"), Index("ix_node_account_class", "account_id", "node_class"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    node_class: Mapped[str] = mapped_column(ForeignKey("ontology_classes.name"), nullable=False)
    ref_id: Mapped[str | None] = mapped_column(String(36))  # id in the canonical table
    label: Mapped[str] = mapped_column(String(500), nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    aliases: Mapped[list] = mapped_column(JSONB, default=list)
    properties: Mapped[dict] = mapped_column(JSONB, default=dict)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    confidence: Mapped[float | None] = mapped_column(Float)
    access_scope: Mapped[str] = mapped_column(String(20), default="account")
    merged_into: Mapped[str | None] = mapped_column(String(36))


class GraphEdge(Base, TimestampMixin):
    __tablename__ = "graph_edges"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "edge_type"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    edge_type: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_ids: Mapped[list] = mapped_column(JSONB, default=list)
    provenance: Mapped[str] = mapped_column(String(60), default="manual")
    confidence: Mapped[float | None] = mapped_column(Float)
    effective_date: Mapped[date | None] = mapped_column(Date)
    classification: Mapped[str] = mapped_column(String(30), default="unverified")
    access_scope: Mapped[str] = mapped_column(String(20), default="account")
    properties: Mapped[dict] = mapped_column(JSONB, default=dict)
