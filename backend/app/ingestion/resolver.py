"""Entity resolution for business units and service practices (alias + fuzzy matching, confidence-scored)."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.normalize import norm_text, similarity
from app.models import BusinessUnit, ServicePractice

AUTO_ACCEPT = 0.9   # >= : mapped automatically
REVIEW_FLOOR = 0.6  # [floor, accept): proposed mapping, enters review queue; < floor: new entity


@dataclass
class Match:
    id: str | None
    name: str | None
    confidence: float
    method: str  # exact | alias | fuzzy | new | none

    def as_dict(self):
        return {"id": self.id, "name": self.name, "confidence": round(self.confidence, 3), "method": self.method}


class Resolver:
    def __init__(self, entries: list[tuple[str, str, list[str]]]):
        self.entries = entries  # (id, name, aliases)
        self.exact: dict[str, tuple[str, str]] = {}
        for eid, name, aliases in entries:
            self.exact[norm_text(name)] = (eid, name)
            for a in aliases or []:
                self.exact.setdefault(norm_text(a), (eid, name))

    def resolve(self, raw: str | None) -> Match:
        if not raw or not norm_text(raw):
            return Match(None, None, 0.0, "none")
        n = norm_text(raw)
        if n in self.exact:
            eid, name = self.exact[n]
            return Match(eid, name, 1.0, "exact" if norm_text(name) == n else "alias")
        best: Match | None = None
        for eid, name, aliases in self.entries:
            for cand in [name, *(aliases or [])]:
                s = similarity(raw, cand)
                if not best or s > best.confidence:
                    best = Match(eid, name, s, "fuzzy")
        if best and best.confidence >= REVIEW_FLOOR:
            return best
        return Match(None, raw.strip(), best.confidence if best else 0.0, "new")


def bu_resolver(db: Session, account_id: str) -> Resolver:
    rows = db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id, BusinessUnit.review_status != "rejected"))
    return Resolver([(b.id, b.name, list(b.aliases or [])) for b in rows])


def practice_resolver(db: Session) -> Resolver:
    rows = db.scalars(select(ServicePractice))
    return Resolver([(p.id, p.name, list(p.aliases or []) + ([p.code] if p.code else [])) for p in rows])
