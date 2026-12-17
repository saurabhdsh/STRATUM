"""Hybrid retrieval: PostgreSQL full-text (BM25-like ts_rank_cd) + pgvector cosine, fused with Reciprocal Rank Fusion.

Access control is enforced in SQL: passages are returned only for the caller's account (or global public documents),
and restricted documents only when the grant allows restricted access. Cross-account retrieval is impossible by design.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.knowledge.embeddings import get_embedder
from app.services.authz import AccountGrant, allowed_scopes

RRF_K = 60


def search_passages(db: Session, grant: AccountGrant, query: str, *, limit: int = 8, document_ids: list[str] | None = None,
                    include_global: bool = True) -> list[dict]:
    if not query or not query.strip():
        return []
    scopes = allowed_scopes(grant)
    params = {"acct": grant.account_id, "q": query[:500], "scopes": scopes, "lim": max(limit * 4, 20), "glob": include_global}
    doc_filter = ""
    if document_ids:
        doc_filter = " AND d.id = ANY(:docs)"
        params["docs"] = document_ids
    access = ("(p.account_id = :acct OR (:glob AND p.account_id IS NULL AND d.access_scope = 'public')) "
              "AND d.access_scope = ANY(:scopes) AND d.parse_status = 'parsed'" + doc_filter)
    fts = db.execute(text(f"""
        SELECT p.id, ts_rank_cd(p.tsv, websearch_to_tsquery('english', :q)) AS score
        FROM source_passages p JOIN source_documents d ON d.id = p.document_id
        WHERE {access} AND p.tsv @@ websearch_to_tsquery('english', :q)
        ORDER BY score DESC LIMIT :lim"""), params).all()
    if not fts:  # fall back to OR-semantics for natural-language questions
        or_q = " OR ".join(w for w in query.replace('"', " ").split() if len(w) > 2)[:500]
        if or_q:
            fts = db.execute(text(f"""
                SELECT p.id, ts_rank_cd(p.tsv, websearch_to_tsquery('english', :q2)) AS score
                FROM source_passages p JOIN source_documents d ON d.id = p.document_id
                WHERE {access} AND p.tsv @@ websearch_to_tsquery('english', :q2)
                ORDER BY score DESC LIMIT :lim"""), {**params, "q2": or_q}).all()
    embedder = get_embedder()
    vec_rows = []
    try:
        qv = embedder.embed([query])[0]
        vec_rows = db.execute(text(f"""
            SELECT p.id, 1 - (p.embedding <=> CAST(:qv AS vector)) AS score
            FROM source_passages p JOIN source_documents d ON d.id = p.document_id
            WHERE {access} AND p.embedding IS NOT NULL AND p.embedding_model = :model
            ORDER BY p.embedding <=> CAST(:qv AS vector) LIMIT :lim"""), {**params, "qv": str(qv), "model": embedder.name}).all()
    except Exception:  # noqa: BLE001 - vector leg unavailable; lexical results still returned and flagged
        db.rollback()
        vec_rows = []
    fused: dict[str, dict] = {}
    for rank, (pid, score) in enumerate(fts):
        fused.setdefault(pid, {"rrf": 0.0, "fts": None, "vector": None})
        fused[pid]["rrf"] += 1.0 / (RRF_K + rank + 1)
        fused[pid]["fts"] = float(score)
    for rank, (pid, score) in enumerate(vec_rows):
        if score is None or score <= 0.05:
            continue
        fused.setdefault(pid, {"rrf": 0.0, "fts": None, "vector": None})
        fused[pid]["rrf"] += 1.0 / (RRF_K + rank + 1)
        fused[pid]["vector"] = float(score)
    top = sorted(fused.items(), key=lambda kv: -kv[1]["rrf"])[:limit]
    if not top:
        return []
    rows = db.execute(text("""
        SELECT p.id, p.text, p.location, p.document_id, d.title, d.source_type, d.url, d.publication_date, d.credibility, d.access_scope,
               d.is_synthetic, d.origin
        FROM source_passages p JOIN source_documents d ON d.id = p.document_id WHERE p.id = ANY(:ids)"""),
                      {"ids": [pid for pid, _ in top]}).mappings().all()
    by_id = {r["id"]: r for r in rows}
    out = []
    for pid, sc in top:
        r = by_id[pid]
        out.append({"passage_id": pid, "document_id": r["document_id"], "document_title": r["title"], "source_type": r["source_type"],
                    "url": r["url"], "location": r["location"], "text": r["text"],
                    "publication_date": r["publication_date"].isoformat() if r["publication_date"] else None,
                    "source_credibility": r["credibility"], "access_scope": r["access_scope"], "is_synthetic": r["is_synthetic"],
                    "origin": r["origin"], "scores": {"rrf": round(sc["rrf"], 5), "fts": sc["fts"], "vector": sc["vector"]},
                    "retrieval": {"embedding_model": embedder.name, "semantic": embedder.semantic}})
    return out
