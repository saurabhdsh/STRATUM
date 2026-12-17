"""Knowledge graph exploration and context envelopes."""
from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import NotFound
from app.knowledge import graph as g_svc
from app.knowledge.context import build_envelope
from app.models import GraphNode, OntologyClass, OntologyRelationship, User
from app.models.enums import AccessLevel
from app.services import audit
from app.services.authz import require_account

router = APIRouter(prefix="/accounts/{account_id}/knowledge", tags=["knowledge graph & context"])


@router.get("/ontology")
def ontology(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return {"classes": [{"name": c.name, "table": c.table_name, "description": c.description} for c in db.scalars(select(OntologyClass))],
            "relationships": [{"edge_type": r.edge_type, "source": r.source_class, "target": r.target_class}
                              for r in db.scalars(select(OntologyRelationship))]}


@router.post("/graph/sync")
def sync(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    res = g_svc.sync_account_graph(db, account_id)
    audit.record(db, "graph.sync", "account", account_id, actor_id=user.id, account_id=account_id, payload=res)
    db.commit()
    return res


@router.get("/graph")
def graph(account_id: str, classes: list[str] | None = Query(None), search: str | None = None, limit: int = 400,
          user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return g_svc.subgraph(db, account_id, classes, search, min(limit, 2000))


@router.get("/graph/nodes/{node_id}")
def node(account_id: str, node_id: str, depth: int = 1, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return g_svc.neighbors(db, account_id, node_id, depth)


@router.get("/graph/paths")
def paths(account_id: str, from_node: str, to_class: str, max_depth: int = 5, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return {"paths": g_svc.paths(db, account_id, from_node, to_class, min(max_depth, 6))}


@router.post("/graph/edges", status_code=201)
def create_edge(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    s, t = db.get(GraphNode, body.get("source_id")), db.get(GraphNode, body.get("target_id"))
    for n in (s, t):
        if not n or n.account_id not in (None, account_id):
            raise NotFound("Graph node")
    e = g_svc.add_edge(db, s, t, body.get("edge_type", ""), provenance="human", evidence_ids=body.get("evidence_ids", []),
                       confidence=body.get("confidence"), classification=body.get("classification", "human_validated"))
    audit.record(db, "graph.edge_create", "graph_edge", e.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return g_svc.edge_out(e)


@router.get("/graph/duplicates")
def duplicates(account_id: str, node_class: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return g_svc.find_duplicate_candidates(db, account_id, node_class)


@router.post("/graph/merge")
def merge(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    n = g_svc.merge_nodes(db, account_id, body["keep_id"], body["merge_id"])
    audit.record(db, "graph.merge", "graph_node", n.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return g_svc.node_out(n)


@router.get("/context")
def context(account_id: str, business_unit_id: str | None = None, query: str | None = None, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    return build_envelope(db, g, business_unit_id=business_unit_id, query=query)
