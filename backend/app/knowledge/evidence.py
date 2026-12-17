"""Evidence registry: create/link evidence, classify assertions, detect and preserve conflicts, resolution workflow."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.errors import DomainError, NotFound
from app.models import EntityEvidenceLink, EvidenceConflict, EvidenceRecord, SourceDocument, SourcePassage
from app.models.enums import DataClassification
from app.services import audit
from app.services.authz import AccountGrant, allowed_scopes

CLASSIFICATIONS = {c.value for c in DataClassification}


def create_evidence(db: Session, *, account_id: str | None, actor_id: str | None, source_type: str, source_name: str,
                    assertion: str | None = None, assertion_key: str | None = None, assertion_value: str | None = None,
                    document_id: str | None = None, passage_id: str | None = None, excerpt: str | None = None,
                    source_ref: str | None = None, location: dict | None = None, structured_field: dict | None = None,
                    publication_date: date | None = None, effective_date: date | None = None, source_credibility: float | None = None,
                    extraction_confidence: float | None = None, extraction_method: str = "manual", classification: str = "unverified",
                    access_scope: str | None = None, links: list[dict] | None = None, actor_type: str = "user") -> EvidenceRecord:
    if classification not in CLASSIFICATIONS:
        raise DomainError(f"Invalid classification '{classification}'", code="invalid_classification", status_code=422)
    doc = None
    if passage_id:
        p = db.get(SourcePassage, passage_id)
        if not p or (p.account_id not in (None, account_id)):
            raise NotFound("Passage")
        document_id = p.document_id
        excerpt = excerpt or p.text[:1500]
        location = location or p.location
    if document_id:
        doc = db.get(SourceDocument, document_id)
        if not doc or doc.account_id not in (None, account_id):
            raise NotFound("Document")
        source_ref = source_ref or doc.url or f"document:{doc.id}"
        publication_date = publication_date or doc.publication_date
        if source_credibility is None:
            source_credibility = doc.credibility
    ev = EvidenceRecord(account_id=account_id, document_id=document_id, passage_id=passage_id, source_type=source_type,
                        source_name=source_name[:500], source_ref=source_ref, location=location or {}, excerpt=excerpt,
                        structured_field=structured_field or {}, assertion=assertion, assertion_key=assertion_key,
                        assertion_value=assertion_value, publication_date=publication_date,
                        retrieved_at=doc.retrieved_at if doc else utcnow(), effective_date=effective_date,
                        source_credibility=source_credibility, extraction_confidence=extraction_confidence,
                        extraction_method=extraction_method, source_version=doc.version if doc else None, classification=classification,
                        verification_state="verified" if classification == "human_validated" else "unverified",
                        access_scope=access_scope or (doc.access_scope if doc else "account"), created_by=actor_id)
    db.add(ev)
    db.flush()
    for link in links or []:
        link_entity(db, ev, link["entity_type"], link["entity_id"], link.get("relation", "supports"))
    if assertion_key and assertion_value is not None:
        detect_conflict(db, ev)
    audit.record(db, "evidence.create", "evidence", ev.id, actor_id=actor_id, actor_type=actor_type, account_id=account_id,
                 payload={"source_type": source_type, "assertion_key": assertion_key, "classification": classification})
    return ev


def link_entity(db: Session, ev: EvidenceRecord, entity_type: str, entity_id: str, relation: str = "supports") -> EntityEvidenceLink:
    if relation not in ("supports", "contradicts", "context"):
        raise DomainError("relation must be supports|contradicts|context", code="invalid_relation", status_code=422)
    existing = db.scalar(select(EntityEvidenceLink).where(EntityEvidenceLink.evidence_id == ev.id, EntityEvidenceLink.entity_type == entity_type,
                                                          EntityEvidenceLink.entity_id == entity_id, EntityEvidenceLink.relation == relation))
    if existing:
        return existing
    l = EntityEvidenceLink(evidence_id=ev.id, entity_type=entity_type, entity_id=entity_id, relation=relation, account_id=ev.account_id)
    db.add(l)
    db.flush()
    return l


def _norm(v: str | None) -> str:
    return " ".join((v or "").lower().split())


def detect_conflict(db: Session, ev: EvidenceRecord) -> EvidenceConflict | None:
    """Same assertion_key with a different value -> conflict. Both assertions are preserved; nothing is replaced."""
    others = list(db.scalars(select(EvidenceRecord).where(EvidenceRecord.account_id == ev.account_id, EvidenceRecord.assertion_key == ev.assertion_key,
                                                          EvidenceRecord.id != ev.id, EvidenceRecord.verification_state != "rejected")))
    differing = [o for o in others if _norm(o.assertion_value) != _norm(ev.assertion_value)]
    if not differing:
        return None
    conflict = db.scalar(select(EvidenceConflict).where(EvidenceConflict.account_id == ev.account_id,
                                                        EvidenceConflict.assertion_key == ev.assertion_key, EvidenceConflict.status == "open"))
    ids = sorted({ev.id, *[o.id for o in differing], *((conflict.evidence_ids if conflict else []))})
    if not conflict:
        conflict = EvidenceConflict(account_id=ev.account_id, assertion_key=ev.assertion_key, evidence_ids=ids)
        db.add(conflict)
        db.flush()
    else:
        conflict.evidence_ids = ids
    for e in [ev, *differing]:
        e.conflict_group = conflict.id
        if e.classification not in ("human_validated",):
            e.classification = "conflicting"
    return conflict


def resolve_conflict(db: Session, account_id: str, conflict_id: str, user_id: str, preferred_evidence_id: str | None, resolution: str):
    c = db.get(EvidenceConflict, conflict_id)
    if not c or c.account_id != account_id:
        raise NotFound("Conflict")
    if preferred_evidence_id and preferred_evidence_id not in c.evidence_ids:
        raise DomainError("Preferred evidence is not part of this conflict", code="invalid_resolution", status_code=422)
    c.status, c.resolution, c.preferred_evidence_id, c.resolved_by = "resolved", resolution, preferred_evidence_id, user_id
    for eid in c.evidence_ids:
        e = db.get(EvidenceRecord, eid)
        if not e:
            continue
        if eid == preferred_evidence_id:
            e.verification_state, e.classification = "verified", "human_validated"
        elif preferred_evidence_id:
            e.verification_state = "disputed"  # preserved, still visible; not deleted
    audit.record(db, "evidence.conflict_resolve", "evidence_conflict", c.id, actor_id=user_id, account_id=account_id,
                 payload={"preferred": preferred_evidence_id, "resolution": resolution})
    db.commit()
    return c


def evidence_for(db: Session, grant: AccountGrant, entity_type: str, entity_id: str) -> list[dict]:
    scopes = allowed_scopes(grant)
    rows = db.execute(select(EvidenceRecord, EntityEvidenceLink.relation).join(EntityEvidenceLink, EntityEvidenceLink.evidence_id == EvidenceRecord.id)
                      .where(EntityEvidenceLink.entity_type == entity_type, EntityEvidenceLink.entity_id == entity_id,
                             EvidenceRecord.account_id == grant.account_id, EvidenceRecord.access_scope.in_(scopes))).all()
    return [{**serialize(e), "relation": rel} for e, rel in rows]


def serialize(e: EvidenceRecord) -> dict:
    return {"id": e.id, "account_id": e.account_id, "document_id": e.document_id, "passage_id": e.passage_id, "source_type": e.source_type,
            "source_name": e.source_name, "source_ref": e.source_ref, "location": e.location, "excerpt": e.excerpt,
            "structured_field": e.structured_field, "assertion": e.assertion, "assertion_key": e.assertion_key, "assertion_value": e.assertion_value,
            "publication_date": e.publication_date.isoformat() if e.publication_date else None,
            "retrieved_at": e.retrieved_at.isoformat() if e.retrieved_at else None,
            "effective_date": e.effective_date.isoformat() if e.effective_date else None, "source_credibility": e.source_credibility,
            "extraction_confidence": e.extraction_confidence, "extraction_method": e.extraction_method, "source_version": e.source_version,
            "classification": e.classification, "verification_state": e.verification_state, "access_scope": e.access_scope,
            "conflict_group": e.conflict_group, "created_at": e.created_at.isoformat()}
