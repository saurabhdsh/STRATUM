"""Competitive intelligence. Deterministic and evidence-bound:

- Account presence: competitor_presence records (user-entered or imported), each with a classification and optional evidence.
- CRM: competitors named on CRM opportunities (the 'competitor' column of an import), with open/won/lost counts and pipeline by
  currency. Amounts are financial data and follow the grant's financial access.
- Mentions: competitor names/aliases found in the account's accessible documents and business signals, with excerpts.

Nothing is inferred about a competitor's revenue, market share or performance. A competitor with no recorded data is reported
as 'no account data recorded' (unknown), never as absent.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ingestion.normalize import norm_text, similarity
from app.models import (
    BusinessSignal, BusinessUnit, Competitor, CompetitorPresence, CrmOpportunity, CrmOpportunitySnapshot, ServicePractice, SourceDocument,
    SourcePassage,
)
from app.services.authz import AccountGrant, allowed_scopes
from app.services.reference_data import competitor_market_note

RENEWAL_WINDOW_DAYS = 540
PRESENCE_CLASSIFICATIONS = ("actual", "source_backed", "human_validated", "unverified")
RELATIONSHIPS = ("incumbent", "competing_bid", "partner", "former_incumbent")
MAX_MENTIONS = 25


def _patterns(c: Competitor) -> list[re.Pattern]:
    return [re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])", re.IGNORECASE) for n in [c.name, *(c.aliases or [])] if n and len(n) >= 3]


def resolve(db: Session, raw: str, competitors: list[Competitor] | None = None) -> Competitor | None:
    """Resolve a raw competitor name against the registry (exact name/alias, then fuzzy >= 0.9)."""
    n = norm_text(raw)
    if not n:
        return None
    comps = competitors if competitors is not None else list(db.scalars(select(Competitor)))
    for c in comps:
        if n in {norm_text(x) for x in [c.name, *(c.aliases or [])]}:
            return c
    best = max(comps, key=lambda c: similarity(c.name, raw), default=None)
    return best if best and similarity(best.name, raw) >= 0.9 else None


def split_names(raw) -> list[str]:
    if raw is None:
        return []
    return [p.strip() for p in re.split(r"[;,/|\n]+| and | & ", str(raw)) if p.strip() and p.strip().lower() not in ("none", "n/a", "na", "-", "unknown")]


def _crm_by_competitor(db: Session, account_id: str, competitors: list[Competitor]) -> tuple[dict, list[str]]:
    """{competitor_id: [opportunity dict]} from the latest snapshot of each active opportunity; plus unresolved raw names."""
    out: dict[str, list[dict]] = defaultdict(list)
    unresolved: set[str] = set()
    opps = {o.latest_snapshot_id: o for o in db.scalars(select(CrmOpportunity).where(
        CrmOpportunity.account_id == account_id, CrmOpportunity.is_active.is_(True))) if o.latest_snapshot_id}
    if not opps:
        return out, []
    for snap in db.scalars(select(CrmOpportunitySnapshot).where(CrmOpportunitySnapshot.id.in_(list(opps)))):
        names = (snap.extra or {}).get("competitors") or []
        o = opps[snap.id]
        seen = set()
        for raw in names:
            c = resolve(db, raw, competitors)
            if not c:
                unresolved.add(raw)
                continue
            if c.id in seen:
                continue
            seen.add(c.id)
            out[c.id].append({"id": o.id, "crm_id": o.crm_id, "name": o.name, "business_unit_id": o.business_unit_id,
                              "normalized_stage": o.normalized_stage, "qualification_state": o.qualification_state,
                              "amount": o.amount, "currency": o.currency, "amount_status": o.amount_status, "raw_competitor": raw,
                              "snapshot_date": snap.snapshot_date.isoformat()})
    return out, sorted(unresolved)


def _mentions(db: Session, account_id: str, grant: AccountGrant, competitors: list[Competitor]) -> dict[str, list[dict]]:
    scopes = allowed_scopes(grant)
    docs = {d.id: d for d in db.scalars(select(SourceDocument).where(
        or_(SourceDocument.account_id == account_id, (SourceDocument.account_id.is_(None)) & (SourceDocument.access_scope == "public")),
        SourceDocument.access_scope.in_(scopes)))}
    pats = {c.id: _patterns(c) for c in competitors}
    out: dict[str, list[dict]] = defaultdict(list)
    if docs:
        for p in db.scalars(select(SourcePassage).where(SourcePassage.document_id.in_(list(docs))).order_by(SourcePassage.ordinal)):
            for cid, ps in pats.items():
                if len(out[cid]) >= MAX_MENTIONS:
                    continue
                m = next((mm for pp in ps if (mm := pp.search(p.text))), None)
                if m:
                    d = docs[p.document_id]
                    a, b = max(0, m.start() - 160), min(len(p.text), m.end() + 160)
                    out[cid].append({"kind": "document", "document_id": d.id, "passage_id": p.id, "title": d.title,
                                     "publication_date": d.publication_date.isoformat() if d.publication_date else None,
                                     "location": p.location, "is_synthetic": d.is_synthetic, "access_scope": d.access_scope,
                                     "excerpt": ("…" if a else "") + p.text[a:b].strip() + ("…" if b < len(p.text) else "")})
    for s in db.scalars(select(BusinessSignal).where(BusinessSignal.account_id == account_id)):
        blob = f"{s.title}. {s.summary or ''}"
        for cid, ps in pats.items():
            if len(out[cid]) < MAX_MENTIONS and any(pp.search(blob) for pp in ps):
                out[cid].append({"kind": "signal", "signal_id": s.id, "title": s.title, "signal_type": s.signal_type,
                                 "publication_date": s.signal_date.isoformat() if s.signal_date else None, "excerpt": blob[:400],
                                 "classification": s.classification})
    return out


def _money(rows: list[dict]) -> dict[str, str]:
    tot: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        if r["amount"] is not None and r["currency"]:
            tot[r["currency"]] += Decimal(r["amount"])
    return {k: str(v) for k, v in sorted(tot.items())}


def presence_out(cp: CompetitorPresence, names: dict, bus: dict, prs: dict, today: date) -> dict:
    window = bool(cp.contract_end and today <= cp.contract_end <= today + timedelta(days=RENEWAL_WINDOW_DAYS))
    return {"id": cp.id, "competitor_id": cp.competitor_id, "competitor": names.get(cp.competitor_id), "relationship": cp.relationship,
            "business_unit_id": cp.business_unit_id, "business_unit": bus.get(cp.business_unit_id), "practice_id": cp.practice_id,
            "practice": prs.get(cp.practice_id), "description": cp.description,
            "contract_end": cp.contract_end.isoformat() if cp.contract_end else None, "renewal_window": window,
            "classification": cp.classification, "evidence_ids": cp.evidence_ids or []}


def landscape(db: Session, account_id: str, grant: AccountGrant, today: date | None = None) -> dict:
    today = today or date.today()
    comps = list(db.scalars(select(Competitor).order_by(Competitor.name)))
    names = {c.id: c.name for c in comps}
    bus = {b.id: b.name for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id))}
    prs = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    presence = defaultdict(list)
    for cp in db.scalars(select(CompetitorPresence).where(CompetitorPresence.account_id == account_id)):
        presence[cp.competitor_id].append(presence_out(cp, names, bus, prs, today))
    crm, unresolved = _crm_by_competitor(db, account_id, comps)
    mentions = _mentions(db, account_id, grant, comps)
    rows = []
    for c in comps:
        opps = crm.get(c.id, [])
        open_ = [o for o in opps if o["normalized_stage"] not in ("won", "lost", "deferred")]
        won = sum(o["normalized_stage"] == "won" for o in opps)
        lost = sum(o["normalized_stage"] == "lost" for o in opps)
        closed = won + lost
        crm_block = {"opportunities": len(opps), "open": len(open_), "won": won, "lost": lost,
                     "open_qualified": sum(o["qualification_state"] == "qualified" for o in open_),
                     "open_unqualified": sum(o["qualification_state"] == "unqualified" for o in open_),
                     "tcs_win_rate": ({"value": round(won / closed, 3), "numerator": won, "denominator": closed,
                                       "note": "Small sample - not statistically meaningful" if closed < 5 else None} if closed else None),
                     "records": [{**{k: v for k, v in o.items() if k not in ("amount",)},
                                  "business_unit": bus.get(o["business_unit_id"]),
                                  **({"amount": str(o["amount"]) if o["amount"] is not None else None} if grant.financial_access else {"amount": "withheld"})}
                                 for o in opps]}
        if grant.financial_access:
            crm_block["open_pipeline_by_currency"] = _money(open_)
        else:
            crm_block["open_pipeline_by_currency"] = "withheld"
        pres = presence.get(c.id, [])
        has = bool(pres or opps or mentions.get(c.id))
        market = competitor_market_note(c.name)
        rows.append({
            "id": c.id, "name": c.name, "aliases": c.aliases or [], "origin": c.origin,
            "status": "data_recorded" if has else "no_account_data",
            "status_label": None if has else "No account data recorded - unknown, not absent",
            "presence": pres, "renewal_windows": sum(p["renewal_window"] for p in pres),
            "business_units": sorted({p["business_unit"] for p in pres if p["business_unit"]} |
                                     {bus.get(o["business_unit_id"]) for o in opps if bus.get(o["business_unit_id"])}),
            "crm": crm_block, "mentions": mentions.get(c.id, []),
            "market_positioning": market,
            "upper_hands": (market or {}).get("upper_hands", []),
        })
    rows.sort(key=lambda r: (r["status"] != "data_recorded", -(len(r["presence"]) * 3 + r["crm"]["opportunities"] * 2 + len(r["mentions"])), r["name"]))
    matrix = defaultdict(list)
    for c in rows:
        for p in c["presence"]:
            matrix[(p["business_unit_id"], p["practice_id"])].append({"competitor": c["name"], "relationship": p["relationship"],
                                                                      "classification": p["classification"], "renewal_window": p["renewal_window"],
                                                                      "upper_hands": c.get("upper_hands") or []})
    recorded = [r for r in rows if r["status"] == "data_recorded"]
    key_rivals = [r for r in rows if r["name"] in ("Accenture", "Cognizant", "Infosys", "Wipro", "HCLTech", "Capgemini", "Deloitte",
                                                    "IBM Consulting", "Genpact")]
    return {
        "account_id": account_id, "as_of": today.isoformat(),
        "summary": {"competitors_with_data": len(recorded), "reference_competitors": sum(r["origin"] == "reference_list" for r in rows),
                    "presence_records": sum(len(r["presence"]) for r in rows),
                    "crm_opportunities_naming_competitors": len({o["id"] for r in rows for o in r["crm"]["records"]}),
                    "renewal_windows": sum(r["renewal_windows"] for r in rows),
                    "unresolved_crm_competitor_names": unresolved,
                    "key_rivals_with_market_notes": sum(1 for r in key_rivals if r.get("upper_hands"))},
        "competitors": rows,
        "key_competitors": [{"name": r["name"], "status": r["status"], "upper_hands": r.get("upper_hands") or [],
                             "typical_battlegrounds": (r.get("market_positioning") or {}).get("typical_battlegrounds", []),
                             "account_presence_count": len(r["presence"]), "classification": (r.get("market_positioning") or {}).get("classification")}
                            for r in key_rivals],
        "matrix": [{"business_unit_id": k[0], "business_unit": bus.get(k[0]), "practice_id": k[1], "practice": prs.get(k[1]), "competitors": v}
                   for k, v in matrix.items()],
        "data_sources": {"presence": "competitor_presence records (user-entered or imported; see classification)",
                         "crm": "competitor column of committed CRM snapshots (latest snapshot per opportunity)",
                         "mentions": "name/alias matches in accessible account documents and business signals",
                         "upper_hands": "illustrative market reference from COMPETITOR_MARKET_POSITIONING (not account evidence)"},
        "notes": ["Competitor revenue, market share and performance are never inferred.",
                  "Pipeline amounts are per currency; an opportunity naming several competitors appears under each, so totals are not additive across competitors.",
                  "Competitors without recorded data are unknown at this account, not absent.",
                  "Upper hands are illustrative market briefing notes — confirm with approved competitive intelligence."],
    }


def hypothesis_context(db: Session, account_id: str, business_unit_id: str | None, practice_id: str | None,
                       crm_ids: list[str], today: date | None = None) -> dict:
    """Competitive context for one opportunity hypothesis (presence in the same BU x practice and BU, CRM competitors)."""
    today = today or date.today()
    comps = list(db.scalars(select(Competitor)))
    names = {c.id: c.name for c in comps}
    bus = {b.id: b.name for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id))}
    prs = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    cell, bu_level = [], []
    if business_unit_id:
        for cp in db.scalars(select(CompetitorPresence).where(CompetitorPresence.account_id == account_id,
                                                              CompetitorPresence.business_unit_id == business_unit_id)):
            (cell if cp.practice_id == practice_id else bu_level).append(presence_out(cp, names, bus, prs, today))
    crm_named = []
    if crm_ids:
        by_comp, _ = _crm_by_competitor(db, account_id, comps)
        for cid, opps in by_comp.items():
            for o in opps:
                if o["id"] in crm_ids:
                    crm_named.append({"competitor": names.get(cid), "crm_id": o["crm_id"], "stage": o["normalized_stage"]})
    known = bool(cell or bu_level or crm_named)
    named = sorted({*(p["competitor"] for p in cell + bu_level if p.get("competitor")),
                    *(c["competitor"] for c in crm_named if c.get("competitor"))})
    rivals = []
    for n in named or ["Accenture", "Cognizant", "Infosys", "Deloitte", "IBM Consulting"]:
        note = competitor_market_note(n)
        if note:
            rivals.append({"name": n, "upper_hands": note["upper_hands"], "typical_battlegrounds": note["typical_battlegrounds"],
                           "classification": note["classification"], "account_recorded": n in named, "note": note["note"]})
    return {"same_cell": cell, "same_business_unit": bu_level, "crm_named": crm_named,
            "status": "recorded" if known else "unknown",
            "key_competitors": rivals,
            "note": None if known else "No competitor data recorded for this BU/practice - competitive position unknown, not uncontested. "
                                       "Key-competitor upper hands below are illustrative market notes only."}
