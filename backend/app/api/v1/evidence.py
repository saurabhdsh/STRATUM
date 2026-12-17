"""Evidence registry, documents (upload / URL), passages and conflict resolution."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, limiter
from app.core.errors import NotFound
from app.knowledge import evidence as ev_svc
from app.knowledge.documents import ingest_document
from app.knowledge.fetch import fetch_url
from app.knowledge.retrieval import search_passages
from app.models import EvidenceConflict, EvidenceRecord, SourceDocument, SourcePassage, User
from app.models.enums import AccessLevel
from app.services.authz import allowed_scopes, require_account

router = APIRouter(prefix="/accounts/{account_id}", tags=["evidence & documents"])


def _doc_out(d: SourceDocument) -> dict:
    return {"id": d.id, "title": d.title, "source_type": d.source_type, "origin": d.origin, "filename": d.filename, "url": d.url,
            "size_bytes": d.size_bytes, "sha256": d.sha256, "version": d.version, "access_scope": d.access_scope, "is_synthetic": d.is_synthetic,
            "publication_date": d.publication_date.isoformat() if d.publication_date else None, "credibility": d.credibility,
            "retrieved_at": d.retrieved_at.isoformat() if d.retrieved_at else None, "parse_status": d.parse_status, "meta": d.meta,
            "created_at": d.created_at.isoformat()}


@router.get("/documents")
def list_documents(account_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    q = select(SourceDocument).where(SourceDocument.account_id == account_id, SourceDocument.access_scope.in_(allowed_scopes(g)))
    return [_doc_out(d) for d in db.scalars(q.order_by(SourceDocument.created_at.desc()))]


@router.post("/documents", status_code=201)
async def upload_document(account_id: str, file: UploadFile = File(...), title: str | None = Form(None), origin: str = Form("internal"),
                          access_scope: str = Form("account"), publication_date: date | None = Form(None), credibility: float | None = Form(None),
                          is_synthetic: bool = Form(False), user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    limiter.check(f"upload:{user.id}", 30)
    if access_scope not in ("account", "restricted"):
        access_scope = "account"
    data = await file.read()
    d = ingest_document(db, account_id=account_id, user_id=user.id, filename=file.filename or "document", data=data, title=title,
                        origin="external" if origin == "external" else "internal", content_type=file.content_type, publication_date=publication_date,
                        credibility=credibility, access_scope=access_scope, is_synthetic=is_synthetic)
    return _doc_out(d)


@router.post("/documents/from-url", status_code=201)
def document_from_url(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    """Fetch an approved public URL (SSRF-hardened) and register it as an external source document."""
    require_account(db, user, account_id, AccessLevel.WRITE)
    limiter.check(f"fetch:{user.id}", 20)
    f = fetch_url(str(body.get("url", "")))
    name = f.final_url.rsplit("/", 1)[-1] or "page"
    if f.content_type in ("text/html", "application/xhtml+xml") and not name.endswith((".html", ".htm")):
        name += ".html"
    d = ingest_document(db, account_id=account_id, user_id=user.id, filename=name[:200], data=f.data, title=body.get("title"),
                        origin="external", url=f.final_url, content_type=f.content_type, credibility=body.get("credibility"),
                        publication_date=date.fromisoformat(body["publication_date"]) if body.get("publication_date") else None)
    return _doc_out(d)


@router.get("/documents/{document_id}/passages")
def passages(account_id: str, document_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    d = db.get(SourceDocument, document_id)
    if not d or d.account_id != account_id or d.access_scope not in allowed_scopes(g):
        raise NotFound("Document")
    return [{"id": p.id, "ordinal": p.ordinal, "location": p.location, "text": p.text, "embedding_model": p.embedding_model}
            for p in db.scalars(select(SourcePassage).where(SourcePassage.document_id == d.id).order_by(SourcePassage.ordinal))]


@router.get("/search")
def search(account_id: str, q: str, limit: int = 8, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    return {"query": q, "results": search_passages(db, g, q, limit=min(limit, 30))}


@router.get("/evidence")
def list_evidence(account_id: str, entity_type: str | None = None, entity_id: str | None = None, classification: str | None = None,
                  limit: int = 200, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    if entity_type and entity_id:
        return ev_svc.evidence_for(db, g, entity_type, entity_id)
    q = select(EvidenceRecord).where(EvidenceRecord.account_id == account_id, EvidenceRecord.access_scope.in_(allowed_scopes(g)))
    if classification:
        q = q.where(EvidenceRecord.classification == classification)
    return [ev_svc.serialize(e) for e in db.scalars(q.order_by(EvidenceRecord.created_at.desc()).limit(min(limit, 1000)))]


@router.get("/evidence/{evidence_id}")
def get_evidence(account_id: str, evidence_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    e = db.get(EvidenceRecord, evidence_id)
    if not e or e.account_id != account_id or e.access_scope not in allowed_scopes(g):
        raise NotFound("Evidence")
    from app.models import EntityEvidenceLink
    links = [{"entity_type": l.entity_type, "entity_id": l.entity_id, "relation": l.relation}
             for l in db.scalars(select(EntityEvidenceLink).where(EntityEvidenceLink.evidence_id == e.id))]
    return {**ev_svc.serialize(e), "links": links}


@router.post("/evidence", status_code=201)
def create_evidence(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    allowed = {"source_type", "source_name", "assertion", "assertion_key", "assertion_value", "document_id", "passage_id", "excerpt",
               "source_ref", "location", "structured_field", "source_credibility", "extraction_confidence", "classification", "links"}
    kw = {k: v for k, v in body.items() if k in allowed}
    for d in ("publication_date", "effective_date"):
        if body.get(d):
            kw[d] = date.fromisoformat(body[d])
    kw.setdefault("source_type", "manual_note")
    kw.setdefault("source_name", "User-entered evidence")
    if kw.get("classification") == "human_validated":
        g = require_account(db, user, account_id)
        if g.level != "lead":
            kw["classification"] = "unverified"
    e = ev_svc.create_evidence(db, account_id=account_id, actor_id=user.id, **kw)
    db.commit()
    return ev_svc.serialize(e)


@router.get("/evidence-conflicts")
def conflicts(account_id: str, status: str = "open", user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    out = []
    for c in db.scalars(select(EvidenceConflict).where(EvidenceConflict.account_id == account_id, EvidenceConflict.status == status)):
        evs = [ev_svc.serialize(e) for e in db.scalars(select(EvidenceRecord).where(EvidenceRecord.id.in_(c.evidence_ids),
                                                                                    EvidenceRecord.access_scope.in_(allowed_scopes(g))))]
        out.append({"id": c.id, "assertion_key": c.assertion_key, "status": c.status, "evidence": evs, "resolution": c.resolution,
                    "preferred_evidence_id": c.preferred_evidence_id})
    return out


@router.post("/evidence-conflicts/{conflict_id}/resolve")
def resolve_conflict(account_id: str, conflict_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.LEAD)
    c = ev_svc.resolve_conflict(db, account_id, conflict_id, user.id, body.get("preferred_evidence_id"), body.get("resolution", ""))
    return {"id": c.id, "status": c.status, "preferred_evidence_id": c.preferred_evidence_id}
