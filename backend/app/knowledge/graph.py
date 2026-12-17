"""PostgreSQL-backed typed knowledge graph with ontology validation, provenance and access scope."""
from __future__ import annotations

from collections import deque
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFound
from app.ingestion.normalize import norm_text
from app.models import (
    Account, BusinessProblem, BusinessSignal, BusinessUnit, Capability, CrmOpportunity, Engagement, Executive, GraphEdge, GraphNode,
    HypothesisCrmLink, OntologyRelationship, OpportunityHypothesis, OpportunityPracticeMapping, ServicePractice, StrategicPriority,
)


class OntologyViolation(DomainError):
    def __init__(self, msg: str):
        super().__init__(msg, code="ontology_violation", status_code=422)


def allowed_edges(db: Session) -> set[tuple[str, str, str]]:
    return {(r.edge_type, r.source_class, r.target_class) for r in db.scalars(select(OntologyRelationship))}


def upsert_node(db: Session, account_id: str | None, node_class: str, ref_id: str | None, label: str, *, properties: dict | None = None,
                classification: str = "source_backed", confidence: float | None = None, aliases: list | None = None,
                access_scope: str = "account") -> GraphNode:
    q = select(GraphNode).where(GraphNode.node_class == node_class, GraphNode.ref_id == ref_id)
    q = q.where(GraphNode.account_id == account_id) if account_id else q.where(GraphNode.account_id.is_(None))
    n = db.scalar(q) if ref_id else None
    if not n:
        n = GraphNode(account_id=account_id, node_class=node_class, ref_id=ref_id, label=label[:500], normalized_label=norm_text(label)[:500])
        db.add(n)
    n.label, n.normalized_label = label[:500], norm_text(label)[:500]
    n.properties = properties or n.properties or {}
    n.classification, n.confidence, n.access_scope = classification, confidence, access_scope
    if aliases is not None:
        n.aliases = aliases
    db.flush()
    return n


def add_edge(db: Session, source: GraphNode, target: GraphNode, edge_type: str, *, provenance: str = "manual", evidence_ids: list | None = None,
             confidence: float | None = None, effective_date: date | None = None, classification: str = "source_backed",
             properties: dict | None = None, allowed: set | None = None) -> GraphEdge:
    allowed = allowed if allowed is not None else allowed_edges(db)
    if (edge_type, source.node_class, target.node_class) not in allowed:
        raise OntologyViolation(f"{source.node_class} -[{edge_type}]-> {target.node_class} is not permitted by the ontology")
    if source.account_id and target.account_id and source.account_id != target.account_id:
        raise OntologyViolation("Edges cannot cross account boundaries")
    account_id = source.account_id or target.account_id
    e = db.scalar(select(GraphEdge).where(GraphEdge.source_id == source.id, GraphEdge.target_id == target.id, GraphEdge.edge_type == edge_type))
    if not e:
        e = GraphEdge(source_id=source.id, target_id=target.id, edge_type=edge_type, account_id=account_id)
        db.add(e)
    e.provenance, e.confidence, e.effective_date, e.classification = provenance, confidence, effective_date, classification
    e.evidence_ids = sorted(set((e.evidence_ids or []) + (evidence_ids or [])))
    e.properties = {**(e.properties or {}), **(properties or {})}
    db.flush()
    return e


def sync_account_graph(db: Session, account_id: str) -> dict:
    """Project canonical records into graph nodes/edges (idempotent). Graph mirrors the system of record."""
    allowed = allowed_edges(db)
    acct = db.get(Account, account_id)
    if not acct:
        raise NotFound("Account")
    counts = {"nodes": 0, "edges": 0}

    def node(cls, ref, label, **kw):
        counts["nodes"] += 1
        return upsert_node(db, kw.pop("acct", account_id), cls, ref, label, **kw)

    def edge(s, t, et, **kw):
        if s and t:
            add_edge(db, s, t, et, provenance=kw.pop("provenance", "canonical_fk"), allowed=allowed, **kw)
            counts["edges"] += 1

    cust = node("Customer", acct.id, acct.name, properties={"synthetic": acct.is_synthetic})
    bus = {b.id: node("BusinessUnit", b.id, b.name, properties={"unit_type": b.unit_type}, classification=b.classification, aliases=b.aliases)
           for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id, BusinessUnit.review_status != "rejected"))}
    for bid, n in bus.items():
        edge(n, cust, "BELONGS_TO")
    practices = {p.id: node("ServicePractice", p.id, p.name, acct=None, access_scope="public", properties={"approved": p.approved})
                 for p in db.scalars(select(ServicePractice))}
    caps = {}
    for c in db.scalars(select(Capability).where(Capability.approved.is_(True))):
        caps[c.id] = node("Capability", c.id, c.name, acct=None, access_scope="public", classification=c.classification,
                          properties={"is_ai": c.is_ai, "maturity": c.maturity})
        edge(caps[c.id], practices.get(c.practice_id), "BELONGS_TO")
    pris = {}
    for p in db.scalars(select(StrategicPriority).where(StrategicPriority.account_id == account_id)):
        pris[p.id] = node("StrategicPriority", p.id, p.title, classification=p.classification, confidence=p.confidence)
        edge(bus.get(p.business_unit_id) or cust, pris[p.id], "HAS_PRIORITY", classification=p.classification)
    for pr in db.scalars(select(BusinessProblem).where(BusinessProblem.account_id == account_id)):
        n = node("BusinessProblem", pr.id, pr.title, classification=pr.classification)
        if pr.priority_id and pr.priority_id in pris:
            edge(pris[pr.priority_id], n, "FACES_PROBLEM", classification=pr.classification)
        elif pr.business_unit_id in bus:
            edge(bus[pr.business_unit_id], n, "FACES_PROBLEM", classification=pr.classification)
    for s in db.scalars(select(BusinessSignal).where(BusinessSignal.account_id == account_id)):
        n = node("BusinessTrigger", s.id, s.title, classification=s.classification,
                 properties={"signal_type": s.signal_type, "date": s.signal_date.isoformat() if s.signal_date else None})
        if s.business_unit_id in bus:
            edge(n, bus[s.business_unit_id], "BELONGS_TO", effective_date=s.signal_date)
    for ex in db.scalars(select(Executive).where(Executive.account_id == account_id)):
        n = node("CustomerExecutive", ex.id, ex.full_name, classification=ex.classification, properties={"title": ex.title})
        if ex.business_unit_id in bus:
            edge(n, bus[ex.business_unit_id], "BELONGS_TO")
    for e in db.scalars(select(Engagement).where(Engagement.account_id == account_id)):
        n = node("ExistingEngagement", e.id, e.name, classification=e.classification, properties={"status": e.status})
        edge(bus.get(e.business_unit_id) or cust, n, "HAS_EXISTING_ENGAGEMENT")
        edge(n, practices.get(e.practice_id), "ALIGNED_WITH")
    for o in db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == account_id, CrmOpportunity.is_active.is_(True))):
        n = node("CrmOpportunity", o.id, f"{o.crm_id} {o.name or ''}".strip(), classification="source_backed",
                 properties={"qualification_state": o.qualification_state, "stage": o.normalized_stage})
        edge(n, bus.get(o.business_unit_id), "BELONGS_TO")
        if o.latest_snapshot_id:
            for m in db.scalars(select(OpportunityPracticeMapping).where(OpportunityPracticeMapping.snapshot_id == o.latest_snapshot_id)):
                edge(n, practices.get(m.practice_id), "ALIGNED_WITH", confidence=m.practice_mapping_confidence)
    for h in db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id, OpportunityHypothesis.duplicate_of.is_(None))):
        n = node("Opportunity", h.id, h.title, classification=h.classification, properties={"lifecycle_state": h.lifecycle_state,
                                                                                            "whitespace_class": h.whitespace_class})
        for cid in h.capability_ids or []:
            edge(n, caps.get(cid), "ALIGNED_WITH", provenance="hypothesis")
        edge(n, practices.get(h.practice_id), "ALIGNED_WITH", provenance="hypothesis")
        for link in db.scalars(select(HypothesisCrmLink).where(HypothesisCrmLink.hypothesis_id == h.id)):
            crm_node = db.scalar(select(GraphNode).where(GraphNode.account_id == account_id, GraphNode.node_class == "CrmOpportunity",
                                                         GraphNode.ref_id == link.crm_opportunity_id))
            edge(n, crm_node, "CONVERTED_TO", provenance="human_link", classification="human_validated")
    db.commit()
    return counts


def _visible(q, account_id: str):
    return q.where(or_(GraphNode.account_id == account_id, GraphNode.account_id.is_(None)), GraphNode.merged_into.is_(None))


def node_out(n: GraphNode) -> dict:
    return {"id": n.id, "class": n.node_class, "ref_id": n.ref_id, "label": n.label, "classification": n.classification,
            "confidence": n.confidence, "properties": n.properties, "aliases": n.aliases, "global": n.account_id is None}


def edge_out(e: GraphEdge) -> dict:
    return {"id": e.id, "source": e.source_id, "target": e.target_id, "type": e.edge_type, "provenance": e.provenance,
            "evidence_ids": e.evidence_ids, "confidence": e.confidence, "classification": e.classification,
            "effective_date": e.effective_date.isoformat() if e.effective_date else None}


def subgraph(db: Session, account_id: str, classes: list[str] | None = None, search: str | None = None, limit: int = 400) -> dict:
    q = _visible(select(GraphNode), account_id)
    if classes:
        q = q.where(GraphNode.node_class.in_(classes))
    if search:
        q = q.where(GraphNode.normalized_label.contains(norm_text(search)))
    nodes = list(db.scalars(q.limit(limit)))
    ids = {n.id for n in nodes}
    edges = list(db.scalars(select(GraphEdge).where(GraphEdge.source_id.in_(ids), GraphEdge.target_id.in_(ids),
                                                    or_(GraphEdge.account_id == account_id, GraphEdge.account_id.is_(None)))))
    # global nodes (practices/capabilities) only shown if connected to this account's subgraph, unless explicitly filtered
    if not classes:
        connected = {e.source_id for e in edges} | {e.target_id for e in edges}
        nodes = [n for n in nodes if n.account_id is not None or n.id in connected]
    return {"nodes": [node_out(n) for n in nodes], "edges": [edge_out(e) for e in edges]}


def neighbors(db: Session, account_id: str, node_id: str, depth: int = 1) -> dict:
    start = db.scalar(_visible(select(GraphNode), account_id).where(GraphNode.id == node_id))
    if not start:
        raise NotFound("Graph node")
    seen, frontier, edges = {start.id}, {start.id}, {}
    for _ in range(max(1, min(depth, 3))):
        es = list(db.scalars(select(GraphEdge).where(or_(GraphEdge.source_id.in_(frontier), GraphEdge.target_id.in_(frontier)),
                                                     or_(GraphEdge.account_id == account_id, GraphEdge.account_id.is_(None)))))
        nxt = set()
        for e in es:
            edges[e.id] = e
            for nid in (e.source_id, e.target_id):
                if nid not in seen:
                    nxt.add(nid)
        seen |= nxt
        frontier = nxt
    nodes = list(db.scalars(_visible(select(GraphNode), account_id).where(GraphNode.id.in_(seen))))
    vis = {n.id for n in nodes}
    return {"nodes": [node_out(n) for n in nodes], "edges": [edge_out(e) for e in edges.values() if e.source_id in vis and e.target_id in vis]}


def paths(db: Session, account_id: str, from_node: str, to_class: str, max_depth: int = 5, max_paths: int = 10) -> list[list[dict]]:
    """Typed paths (undirected traversal, direction preserved in output) from a node to nodes of a target class."""
    nodes = {n.id: n for n in db.scalars(_visible(select(GraphNode), account_id))}
    if from_node not in nodes:
        raise NotFound("Graph node")
    adj: dict[str, list[tuple[str, GraphEdge]]] = {}
    for e in db.scalars(select(GraphEdge).where(or_(GraphEdge.account_id == account_id, GraphEdge.account_id.is_(None)))):
        if e.source_id in nodes and e.target_id in nodes:
            adj.setdefault(e.source_id, []).append((e.target_id, e))
            adj.setdefault(e.target_id, []).append((e.source_id, e))
    results, q = [], deque([(from_node, [from_node], [])])
    while q and len(results) < max_paths:
        cur, path, epath = q.popleft()
        if len(path) > max_depth + 1:
            continue
        if cur != from_node and nodes[cur].node_class == to_class:
            results.append([{"node": node_out(nodes[path[0]])}] + [
                {"edge": {"type": e.edge_type, "direction": "forward" if e.source_id == path[i] else "reverse", "provenance": e.provenance,
                          "evidence_ids": e.evidence_ids}, "node": node_out(nodes[path[i + 1]])} for i, e in enumerate(epath)])
            continue
        for nxt, e in adj.get(cur, []):
            if nxt not in path:
                q.append((nxt, path + [nxt], epath + [e]))
    return results


def merge_nodes(db: Session, account_id: str, keep_id: str, merge_id: str) -> GraphNode:
    """Human-reviewed entity deduplication: re-point edges and mark the merged node (history kept)."""
    keep, merge = db.get(GraphNode, keep_id), db.get(GraphNode, merge_id)
    if not keep or not merge or keep.account_id != account_id or merge.account_id != account_id or keep.node_class != merge.node_class:
        raise DomainError("Nodes must exist in this account and share a class", code="invalid_merge", status_code=422)
    for e in list(db.scalars(select(GraphEdge).where(or_(GraphEdge.source_id == merge.id, GraphEdge.target_id == merge.id)))):
        s = keep.id if e.source_id == merge.id else e.source_id
        t = keep.id if e.target_id == merge.id else e.target_id
        dup = db.scalar(select(GraphEdge).where(GraphEdge.source_id == s, GraphEdge.target_id == t, GraphEdge.edge_type == e.edge_type))
        if dup or s == t:
            db.delete(e)
        else:
            e.source_id, e.target_id = s, t
    keep.aliases = sorted(set((keep.aliases or []) + [merge.label] + (merge.aliases or [])))
    merge.merged_into = keep.id
    db.commit()
    return keep


def find_duplicate_candidates(db: Session, account_id: str, node_class: str, threshold: float = 0.85) -> list[dict]:
    from app.ingestion.normalize import similarity
    ns = list(db.scalars(select(GraphNode).where(GraphNode.account_id == account_id, GraphNode.node_class == node_class,
                                                 GraphNode.merged_into.is_(None))))
    out = []
    for i in range(len(ns)):
        for j in range(i + 1, len(ns)):
            s = similarity(ns[i].label, ns[j].label)
            if s >= threshold:
                out.append({"a": node_out(ns[i]), "b": node_out(ns[j]), "similarity": round(s, 3)})
    return out
