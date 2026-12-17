"""Deterministic capability matching against the APPROVED catalog only (never invents capabilities).

score = 0.5 * keyword_hits + 0.3 * problem_similarity + 0.2 * lexical_vector_cosine, after eligibility filters (approved,
industry relevance). Each match carries an explanation (matched terms, best problem) and identified gaps."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.normalize import norm_text, similarity
from app.knowledge.embeddings import HashingEmbedding, cosine
from app.models import Account, Capability, Industry, ServicePractice, Solution

MIN_SCORE = 0.22
_emb = HashingEmbedding()


@dataclass
class CapabilityMatch:
    capability_id: str
    capability: str
    practice_id: str
    practice: str
    score: float
    is_ai: bool
    matched_terms: list[str]
    best_problem: str | None
    explanation: str
    gaps: list[str] = field(default_factory=list)
    classification: str = "illustrative"

    def as_dict(self):
        return self.__dict__.copy()


class Matcher:
    def __init__(self, db: Session, account_id: str):
        acct = db.get(Account, account_id)
        self.industry = db.get(Industry, acct.industry_id).name if acct and acct.industry_id else None
        self.practices = {p.id: p.name for p in db.scalars(select(ServicePractice))}
        self.caps = list(db.scalars(select(Capability).where(Capability.approved.is_(True))))
        self._vecs = {c.id: _emb.embed([f"{c.name}. {c.description} {' '.join(c.keywords or [])} {' '.join(c.problems_addressed or [])}"])[0]
                      for c in self.caps}

    def eligible(self, c: Capability) -> bool:
        if not c.industries or not self.industry:
            return True
        return any(similarity(i, self.industry) >= 0.6 for i in c.industries)

    def match(self, text: str, keywords: list[str] | None = None, top_k: int = 3, min_score: float = MIN_SCORE) -> list[CapabilityMatch]:
        blob = norm_text(" ".join([text or "", *(keywords or [])]))
        if not blob:
            return []
        qv = _emb.embed([blob])[0]
        out = []
        for c in self.caps:
            if not self.eligible(c):
                continue
            terms = [k for k in (c.keywords or []) if re.search(rf"\b{re.escape(norm_text(k))}\b", blob)]
            kw = min(1.0, len(terms) / 3)
            best_p, best_s = None, 0.0
            for p in c.problems_addressed or []:
                s = similarity(p, text or "")
                np_ = norm_text(p)
                if np_ and np_ in blob:
                    s = max(s, 0.9)
                if s > best_s:
                    best_p, best_s = p, s
            cos = max(0.0, cosine(qv, self._vecs[c.id]))
            score = round(0.5 * kw + 0.3 * best_s + 0.2 * cos, 4)
            if score < min_score or (not terms and best_s < 0.5):
                continue
            gaps = []
            if not c.reference_engagements:
                gaps.append("No reference engagements recorded in catalog")
            if c.prerequisites:
                gaps.append("Prerequisites: " + "; ".join(c.prerequisites))
            if c.classification == "illustrative":
                gaps.append("Capability record is illustrative (not from an approved catalog)")
            if not self.industry:
                gaps.append("Account industry unknown; industry eligibility not checked")
            out.append(CapabilityMatch(
                capability_id=c.id, capability=c.name, practice_id=c.practice_id, practice=self.practices.get(c.practice_id, ""), score=score,
                is_ai=c.is_ai, matched_terms=terms, best_problem=best_p,
                explanation=(f"Matched terms {terms}" if terms else "No exact term match") +
                            (f"; closest problem addressed: '{best_p}' ({best_s:.2f})" if best_p else "") + f"; lexical similarity {cos:.2f}",
                gaps=gaps, classification=c.classification))
        out.sort(key=lambda m: -m.score)
        return out[:top_k]


OFFERING_MIN_SCORE = 0.25


class OfferingMatcher:
    """Matches APPROVED TCS offerings (platforms, accelerators, solutions) that HAVE a description to a customer need, and
    recommends approved engagement formats (e.g. Immersion Day) for the matched offering types. Unapproved or undescribed
    offerings (e.g. registered by name only) are never matched; they are reported as catalog gaps instead."""

    def __init__(self, db: Session, account_id: str):
        acct = db.get(Account, account_id)
        self.industry = db.get(Industry, acct.industry_id).name if acct and acct.industry_id else None
        rows = list(db.scalars(select(Solution)))
        self.offerings = [o for o in rows if o.approved and o.offering_type != "engagement_format" and (o.description or "").strip()]
        self.formats = [o for o in rows if o.approved and o.offering_type == "engagement_format"]
        self.unmatchable = [o.name for o in rows if o.offering_type != "engagement_format" and not (o.approved and (o.description or "").strip())]
        self._vecs = {o.id: _emb.embed([f"{o.name}. {o.description} {' '.join(o.keywords or [])} {' '.join(o.problems_addressed or [])}"])[0]
                      for o in self.offerings}

    def _eligible(self, o: Solution) -> bool:
        if not o.industries or not self.industry:
            return True
        return any(similarity(i, self.industry) >= 0.6 for i in o.industries)

    def match(self, text: str, keywords: list[str] | None = None, capability_ids: list[str] | None = None,
              practice_id: str | None = None, top_k: int = 3) -> list[dict]:
        blob = norm_text(" ".join([text or "", *(keywords or [])]))
        if not blob:
            return []
        qv = _emb.embed([blob])[0]
        out = []
        for o in self.offerings:
            if not self._eligible(o):
                continue
            names = [o.name, *(o.aliases or [])]
            named = any(re.search(rf"\b{re.escape(norm_text(n))}\b", blob) for n in names if norm_text(n))
            terms = [k for k in (o.keywords or []) if re.search(rf"\b{re.escape(norm_text(k))}\b", blob)]
            kw = min(1.0, len(terms) / 2)
            best_p, best_s = None, 0.0
            for p in o.problems_addressed or []:
                sc = similarity(p, text or "")
                if sc > best_s:
                    best_p, best_s = p, sc
            cos = max(0.0, cosine(qv, self._vecs[o.id]))
            linked = bool((o.capability_id and o.capability_id in (capability_ids or [])) or (o.practice_id and o.practice_id == practice_id))
            score = round(min(1.0, 0.5 * kw + 0.25 * best_s + 0.15 * cos + (0.1 if linked else 0) + (0.4 if named else 0)), 4)
            if score < OFFERING_MIN_SCORE or (not terms and not named and best_s < 0.5):
                continue
            gaps = []
            if o.classification in ("illustrative", "placeholder"):
                gaps.append("Offering record is illustrative - confirm positioning with the offering owner")
            if not o.owner:
                gaps.append("No offering owner recorded")
            if o.prerequisites:
                gaps.append("Prerequisites: " + "; ".join(o.prerequisites))
            why = []
            if named:
                why.append("offering named in the source text")
            if terms:
                why.append(f"matched terms {terms}")
            if best_p:
                why.append(f"closest problem addressed '{best_p}' ({best_s:.2f})")
            if linked:
                why.append("linked to the matched capability/practice")
            out.append({"offering_id": o.id, "name": o.name, "offering_type": o.offering_type, "is_ai": o.is_ai, "score": score,
                        "matched_terms": terms, "explanation": "; ".join(why), "gaps": gaps, "classification": o.classification})
        out.sort(key=lambda m: -m["score"])
        return out[:top_k]

    def engagement_formats(self, matches: list[dict], bu_name: str) -> list[dict]:
        recs = []
        for f in self.formats:
            fits = [m for m in matches if not f.applies_to or m["offering_type"] in f.applies_to]
            if not fits:
                continue
            target = fits[0]
            recs.append({"offering_id": f.id, "format": f.name, "for_offering": target["name"], "for_offering_id": target["offering_id"],
                         "title": f"{f.name}: {target['name']} with {bu_name} stakeholders",
                         "explanation": f"{target['name']} matched this need ({target['explanation']}); {f.name} lets stakeholders "
                                        f"experience it on their own problem before solutioning.",
                         "status": "proposed", "classification": f.classification})
        return recs
