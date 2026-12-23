"""Humana reference-account bootstrap and Whitespace → Pipeline workspace aggregation.

Platform logic stays account-generic. This module seeds the Humana reference account from the
supplied story (taxonomy, labelled research agendas, illustrative CP inputs) and computes the
five-stage outputs from live records. CRM opportunity rows are never fabricated.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commercial.serialize import hypothesis_out
from app.knowledge.evidence import create_evidence, link_entity
from app.models import (
    Account, AccountPermission, BusinessUnit, CrmOpportunitySnapshot, EvidenceRecord, FinancialMetric, Industry,
    OpportunityHypothesis, PursuitAction, PursuitPlan, ServicePractice, StrategicPriority, User,
)
from app.models.enums import AccessLevel
from app.services import audit, pipeline as pl, presence, reports
from app.services.authz import AccountGrant
from app.services.payer_taxonomy import PAYER_UNITS

STORY_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "reference_baselines" / "humana_story_v0.7.json"
BASELINE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "reference_baselines" / "humana_crm_2026-11-27.json"
SOURCE_NAME = "Whitespace_Pipeline_Story_Humana_v0.7"
HIGH_CONF = 0.85
LOW_CONF = 0.70


def load_story() -> dict:
    return json.loads(STORY_PATH.read_text())


def load_baseline() -> dict:
    return json.loads(BASELINE_PATH.read_text())


def _money(bucket: dict) -> Decimal:
    total = Decimal("0")
    for v in (bucket.get("amount_by_currency") or {}).values():
        total += Decimal(str(v))
    return total


def _fmt_usd(n: Decimal | None) -> str:
    if n is None:
        return "unknown"
    if n == 0:
        return "$0"
    if abs(n) >= Decimal("1000000"):
        return f"${(n / Decimal('1000000')):.1f}M"
    return f"${n:,.0f}"


def apply_payer_taxonomy(db: Session, account_id: str, actor_id: str | None) -> int:
    existing = {b.name.lower() for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id))}
    created = 0
    for row in PAYER_UNITS:
        if row["name"].lower() in existing:
            continue
        bu = BusinessUnit(account_id=account_id, name=row["name"], unit_type=row["unit_type"], aliases=row["aliases"],
                          origin="import", classification="source_backed", description="Standard payer taxonomy row")
        db.add(bu)
        created += 1
    if created:
        db.flush()
        audit.record(db, "taxonomy.payer.apply", "account", account_id, actor_id=actor_id, account_id=account_id,
                     payload={"created": created})
    return created


def _ensure_industry(db: Session) -> str:
    ind = db.scalar(select(Industry).where(func.lower(Industry.name) == "life sciences and healthcare"))
    if not ind:
        ind = Industry(name="Life Sciences and Healthcare")
        db.add(ind)
        db.flush()
    return ind.id


def _grant_creator(db: Session, account_id: str, user: User) -> None:
    if user.role == "admin":
        return
    existing = db.scalar(select(AccountPermission).where(AccountPermission.account_id == account_id,
                                                         AccountPermission.user_id == user.id))
    if existing:
        return
    db.add(AccountPermission(account_id=account_id, user_id=user.id, access_level=AccessLevel.LEAD,
                             financial_access=True, restricted_document_access=True))


def seed_humana(db: Session, user: User) -> dict:
    """Idempotent: create Humana if missing, apply payer taxonomy, seed labelled story inputs."""
    story = load_story()
    acct = db.scalar(select(Account).where(func.lower(Account.name) == "humana"))
    created = False
    if not acct:
        acct = Account(
            name="Humana", legal_name="Humana Inc.", industry_id=_ensure_industry(db), sub_industry="payer",
            headquarters="Louisville, KY", website="https://www.humana.com", reporting_currency="USD",
            description="Humana reference pilot. CRM pipeline is loaded from the QP Dashboard; spend and plays stay illustrative until CP/PMO validates them.",
            is_synthetic=False,
        )
        db.add(acct)
        db.flush()
        created = True
        audit.record(db, "account.create", "account", acct.id, actor_id=user.id, account_id=acct.id,
                     payload={"name": "Humana", "reason": "reference_pilot"})
    _grant_creator(db, acct.id, user)
    apply_payer_taxonomy(db, acct.id, user.id)
    bus = {b.name: b for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == acct.id))}

    story_ev = db.scalar(select(EvidenceRecord).where(EvidenceRecord.account_id == acct.id, EvidenceRecord.source_name == SOURCE_NAME))
    if not story_ev:
        story_ev = create_evidence(
            db, account_id=acct.id, actor_id=user.id, source_type="internal_reference", source_name=SOURCE_NAME,
            source_ref="fixture:humana_story_v0.7", assertion="Humana v0.7 story supplies labelled research agendas and illustrative CP inputs",
            excerpt="Standard payer taxonomy in fixed order; agenda and evidence from public sources. Spend, GCC and competitor share on later slides are illustrative.",
            classification="unverified", extraction_method="manual", publication_date=date(2026, 11, 27),
        )

    existing_pri = {p.title for p in db.scalars(select(StrategicPriority).where(StrategicPriority.account_id == acct.id))}
    for row in story["business_map"]:
        bu = bus.get(row["name"])
        title = f"{row['name']}: {row['agenda']}"
        if title in existing_pri:
            continue
        pri = StrategicPriority(
            account_id=acct.id, business_unit_id=bu.id if bu else None, title=title, description=row["evidence"],
            theme=row["agenda"], classification="unverified", origin="import", effective_date=date(2026, 4, 29),
        )
        db.add(pri)
        db.flush()
        link_entity(db, story_ev, "strategic_priority", pri.id, "supports")

    spend = story["illustrative_spend"]
    existing_metrics = {m.metric_name for m in db.scalars(select(FinancialMetric).where(FinancialMetric.account_id == acct.id))}
    metric_defs = [
        ("addressable_spend", spend["addressable_spend"]),
        ("competitor_held_spend", spend["competitor_held"]),
        ("open_outsourcable_spend", spend["open_outsourcable"]),
        ("whitespace_annual", spend["whitespace_annual"]),
    ]
    for name, value in metric_defs:
        if name in existing_metrics:
            continue
        m = FinancialMetric(
            account_id=acct.id, metric_name=name, value=Decimal(value), unit="USD", currency="USD",
            period="annual", as_of=date(2026, 11, 27), classification="illustrative", method=spend["method"],
        )
        db.add(m)

    settings = dict(acct.settings or {})
    settings["pilot"] = {
        "story_id": "humana_story_v0.7",
        "crm_snapshot_expected": story["crm_snapshot_date"],
        "illustrative_plans": story["illustrative_plans"],
        "leadership_question_templates": story["leadership_question_templates"],
        "sources": story["sources"],
    }
    acct.settings = settings
    audit.record(db, "pilot.humana.seed", "account", acct.id, actor_id=user.id, account_id=acct.id,
                 payload={"created": created})
    db.commit()
    db.refresh(acct)
    return {"account_id": acct.id, "name": acct.name, "created": created, "business_units": len(bus) or db.scalar(
        select(func.count()).select_from(BusinessUnit).where(BusinessUnit.account_id == acct.id))}


def _mapping_bands(db: Session, account_id: str, snaps: list[CrmOpportunitySnapshot]) -> dict:
    high = medium = low = 0
    for s in snaps:
        conf = s.bu_mapping_confidence
        if (s.extra or {}).get("bu_low_confidence") or conf is None or conf < LOW_CONF:
            low += 1
        elif conf >= HIGH_CONF:
            high += 1
        else:
            medium += 1
    return {"high": high, "medium": medium, "low": low, "total": len(snaps)}


def _leadership_questions(account: Account, by_bu: dict[str, dict], qp_total: Decimal, has_crm: bool) -> list[dict]:
    templates = ((account.settings or {}).get("pilot") or {}).get("leadership_question_templates") or load_story()["leadership_question_templates"]
    out = []
    for t in templates:
        bu = t["bu"]
        if bu == "Finance & GBS / GCC":
            fin = by_bu.get("Finance") or {}
            gbs = by_bu.get("GBS / GCC") or {}
            qp = _money(fin.get("qualified") or {}) + _money(gbs.get("qualified") or {})
            uqp = _money(fin.get("unqualified") or {}) + _money(gbs.get("unqualified") or {})
            share = None
        elif bu == "Enterprise IT":
            row = by_bu.get("Enterprise IT") or {}
            qp = _money(row.get("qualified") or {})
            uqp = _money(row.get("unqualified") or {})
            share = f"{(qp / qp_total * 100):.0f}%" if has_crm and qp_total else "unknown"
        else:
            row = by_bu.get(bu) or {}
            qp = _money(row.get("qualified") or {})
            uqp = _money(row.get("unqualified") or {})
            share = None
        if has_crm:
            q = t["question"].format(qp=_fmt_usd(qp), uqp=_fmt_usd(uqp), share=share or "unknown")
            basis = "live_crm"
        else:
            awaiting = {
                "Stars & quality": "A top client priority. QP and UQP stay unknown until the QP Dashboard is loaded. Who owns the Stars play, and what qualifies in 60 days?",
                "Enterprise IT": "What share of account QP sits here once CRM is loaded, and what is the fallback if the largest deal slips?",
                "MA Individual": "Once CRM is loaded, what is UQP versus QP, and what moves unqualified pursuits to qualified?",
                "Medicaid": "New state programs are on the agenda. QP and UQP stay unknown until CRM is loaded. What is the path to qualify?",
                "Finance & GBS / GCC": "Who opens access to the CFO and the GCC head? Pipeline for these horizontals is unknown until CRM is loaded.",
                "Marketing & digital": "Once CRM is loaded, compare UQP and QP and confirm whether digital vendor consolidation is real.",
            }
            q = awaiting.get(bu, t["question"])
            basis = "awaiting_crm"
        out.append({"business_unit": bu, "question": q, "basis": basis,
                    "qualified": str(qp) if has_crm else None, "unqualified": str(uqp) if has_crm else None})
    return out


def _play_from_hypothesis(h: dict) -> str:
    cls = h.get("whitespace_class") or ""
    presence = h.get("tcs_presence") or "unknown"
    if cls in ("conversion", "pipeline", "expansion") and presence in ("confirmed_presence", "limited_presence"):
        return "Accelerate"
    if cls in ("strategic", "ai_transformation") and presence == "unknown":
        return "Shape Domain"
    return "Build / Partner"


def workspace(db: Session, grant: AccountGrant, as_of: date | None = None) -> dict:
    account = db.get(Account, grant.account_id)
    story = load_story()
    baseline = load_baseline()
    bus = list(db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account.id,
                                                     BusinessUnit.review_status != "rejected")))
    bus_by_name = {b.name: b for b in bus}
    priorities = list(db.scalars(select(StrategicPriority).where(StrategicPriority.account_id == account.id)))
    pri_by_bu = {}
    for p in priorities:
        if p.business_unit_id:
            pri_by_bu.setdefault(p.business_unit_id, []).append(p)

    # Stage 1 — business map from live BU rows. Payer template is used only when the account already has that taxonomy.
    map_rows = []
    story_map = {r["name"]: r for r in story["business_map"]}
    use_payer = any(b.name in {u["name"] for u in PAYER_UNITS} for b in bus)
    ordered = PAYER_UNITS if use_payer else [{"name": b.name, "unit_type": b.unit_type} for b in
                                            sorted(bus, key=lambda x: (x.unit_type != "business_unit", x.name))]
    for unit in ordered:
        bu = bus_by_name.get(unit["name"])
        pris = pri_by_bu.get(bu.id, []) if bu else []
        ref = story_map.get(unit["name"]) if account.name.lower() == "humana" else None
        agenda = pris[0].theme if pris else (ref["agenda"] if ref else None)
        evidence = pris[0].description if pris else (ref["evidence"] if ref else None)
        map_rows.append({
            "id": bu.id if bu else None, "name": unit["name"], "unit_type": unit["unit_type"],
            "present": bool(bu), "agenda": agenda, "evidence": evidence,
            "classification": pris[0].classification if pris else ("unverified" if ref else "unknown"),
        })

    summary = pl.summary(db, account.id, as_of) if grant.financial_access else {"has_data": False, "withheld": True}
    by_bu_raw = pl.by_dimension(db, account.id, "business_unit", as_of) if grant.financial_access else {"rows": []}
    by_pr_raw = pl.by_dimension(db, account.id, "practice", as_of) if grant.financial_access else {"rows": []}
    matrix = pl.matrix(db, account.id, as_of) if grant.financial_access else {"cells": []}
    _, _, snaps = pl._ctx(db, account.id, as_of)
    bands = _mapping_bands(db, account.id, snaps) if grant.financial_access else {"withheld": True}

    bu_rows = {r["label"]: r for r in by_bu_raw.get("rows", [])}
    qp_total = _money(summary.get("qualified") or {}) if summary.get("has_data") else Decimal("0")
    uqp_total = _money(summary.get("unqualified") or {}) if summary.get("has_data") else Decimal("0")

    insights = []
    if summary.get("has_data"):
        ranked = sorted(by_bu_raw["rows"], key=lambda r: _money(r["qualified"]), reverse=True)
        if ranked and qp_total:
            top = ranked[0]
            insights.append({"key": "qp_concentration", "label": f"{(_money(top['qualified']) / qp_total * 100):.0f}%",
                             "text": f"of QP maps to {top['label']} — the business lines are thin."})
        zero_qp = [r["label"] for r in by_bu_raw["rows"] if _money(r["qualified"]) == 0 and r["label"] != "Unmapped"]
        if zero_qp:
            insights.append({"key": "zero_qp", "label": "$0 QP",
                             "text": "In " + ", ".join(zero_qp[:6]) + ("…" if len(zero_qp) > 6 else "") + " — all on the client agenda."})
        uqp_ranked = sorted(by_bu_raw["rows"], key=lambda r: _money(r["unqualified"]), reverse=True)
        if uqp_ranked and _money(uqp_ranked[0]["unqualified"]) > 0:
            u = uqp_ranked[0]
            insights.append({"key": "top_uqp", "label": _fmt_usd(_money(u["unqualified"])),
                             "text": f"UQP in {u['label']}."})
    else:
        insights.append({"key": "crm_missing", "label": "CRM not loaded",
                         "text": "Upload the QP Dashboard in Data Studio. Story baseline figures are shown separately and are not computed pipeline."})

    practices = list(db.scalars(select(ServicePractice).order_by(ServicePractice.sort_order, ServicePractice.name)))
    practice_insights = []
    if summary.get("has_data") and qp_total:
        pr_ranked = sorted(by_pr_raw["rows"], key=lambda r: _money(r["qualified"]), reverse=True)
        top2 = pr_ranked[:2]
        share = sum((_money(r["qualified"]) for r in top2), Decimal("0"))
        if top2:
            practice_insights.append({"key": "practice_concentration",
                                      "label": f"{(share / qp_total * 100):.0f}%",
                                      "text": f"of QP sits in {' + '.join(r['label'] for r in top2)}."})
        if pr_ranked:
            practice_insights.append({"key": "top_practice_qp", "label": _fmt_usd(_money(pr_ranked[0]["qualified"])),
                                      "text": f"{pr_ranked[0]['label']} QP. Full-amount attribution is non-additive across practices."})
        uqp_pr = sorted(by_pr_raw["rows"], key=lambda r: _money(r["unqualified"]), reverse=True)
        if uqp_pr:
            practice_insights.append({"key": "top_practice_uqp", "label": _fmt_usd(_money(uqp_pr[0]["unqualified"])),
                                      "text": f"Largest unqualified attribution: {uqp_pr[0]['label']}. Non-additive across practices."})

    revenue = presence.revenue_summary(db, account.id) if grant.financial_access else {"status": "withheld"}
    coverage = presence.coverage(db, account.id)
    metrics = list(db.scalars(select(FinancialMetric).where(FinancialMetric.account_id == account.id)))
    spend_metrics = [{
        "metric_name": m.metric_name, "value": str(m.value) if m.value is not None else None, "currency": m.currency,
        "classification": m.classification, "method": m.method, "period": m.period,
    } for m in metrics]

    hyps = list(db.scalars(select(OpportunityHypothesis).where(
        OpportunityHypothesis.account_id == account.id, OpportunityHypothesis.duplicate_of.is_(None))))
    plays = []
    for h in hyps:
        row = hypothesis_out(db, h, financial=grant.financial_access)
        plays.append({**row, "play": _play_from_hypothesis(row)})
    plays.sort(key=lambda r: -((r.get("score") or {}).get("effective_priority") or -1))

    plans = list(db.scalars(select(PursuitPlan).where(PursuitPlan.account_id == account.id, PursuitPlan.status != "cancelled")))
    live_plans = []
    for p in plans:
        h = db.get(OpportunityHypothesis, p.hypothesis_id)
        actions = list(db.scalars(select(PursuitAction).where(PursuitAction.plan_id == p.id)))
        by_phase = {a.phase: a.title for a in actions}
        bu = db.get(BusinessUnit, h.business_unit_id) if h and h.business_unit_id else None
        live_plans.append({
            "plan_id": p.id, "status": p.status, "business_unit": bu.name if bu else None,
            "hypothesis": h.title if h else None, "play": _play_from_hypothesis(hypothesis_out(db, h, financial=False)) if h else None,
            "day30": by_phase.get("first_engagement"), "day45": by_phase.get("opportunity_creation"),
            "day60": by_phase.get("qualification"), "classification": "proposed" if p.status == "proposed" else p.status,
        })
    illustrative_plans = ((account.settings or {}).get("pilot") or {}).get("illustrative_plans") or (
        story["illustrative_plans"] if account.name.lower() == "humana" else [])

    recon = None
    if account.name.lower() == "humana" and grant.financial_access:
        recon = pl.reconcile_baseline(db, account.id, baseline, as_of)

    return {
        "account": {"id": account.id, "name": account.name, "sub_industry": account.sub_industry},
        "as_of": as_of.isoformat() if as_of else None,
        "inputs": {
            "framework": [
                {"step": 1, "title": "Client business map", "detail": "Where the client grows, transforms, cuts cost or must comply"},
                {"step": 2, "title": "Presence & spend", "detail": "Revenue vs competitor vs in-house / GCC"},
                {"step": 3, "title": "BU × SP heat-map", "detail": "Revenue | QP | UQP by service practice"},
                {"step": 4, "title": "Whitespace & plays", "detail": "Propensity × right to win, tested against coverage"},
                {"step": 5, "title": "30-45-60 plan", "detail": "First motion → opportunity created → qualified"},
            ],
            "then": "Standard leadership validation questions per BU. Deal-level rigor (MEDDIC, relationship maps) starts once an opportunity is qualified.",
            "ownership": [
                {"source": "CRM / QP Dashboard", "mode": "Automated",
                 "items": "Opportunity, SP, Sub-SP, Qualified vs Unqualified, value, stage, close date — plus a suggested client BU for each line"},
                {"source": "CP and ISU PMO", "mode": "Targeted input",
                 "items": "Actual TCS revenue by BU × SP (PMO control totals, CP split); BU-mapping corrections; spend, GCC and competitor estimates; scores; actions"},
                {"source": "Research team / public sources", "mode": "Automated",
                 "items": "Standard BU list by industry; CXO roles; growth, cost and regulatory agenda; M&A and earnings triggers"},
            ],
            "cp_readiness": reports.cp_readiness(db, grant),
            "crm_baseline": {
                "label": baseline["label"], "classification": baseline["classification"],
                "snapshot_date": baseline["snapshot_date"], "metrics": baseline["metrics"],
                "notes": baseline["notes"],
                "reconciliation": recon,
            } if account.name.lower() == "humana" else None,
            "mapping_confidence": bands,
        },
        "stage1_business_map": {
            "title": f"Where {account.name} is investing — and cutting cost",
            "subtitle": "Standard payer taxonomy in fixed order; agenda and evidence from recorded intelligence.",
            "rows": map_rows,
        },
        "stage2_presence_spend": {
            "title": "Presence, addressable spend & whitespace",
            "tcs_revenue": revenue,
            "coverage_cells": len(coverage.get("cells") or []),
            "spend_metrics": spend_metrics,
            "note": "Illustrative spend is labelled. Verified TCS revenue that was not supplied is UNKNOWN, not zero. Whitespace = addressable − TCS revenue − competitor-held / in-house.",
        },
        "stage3_pipeline": {
            "has_crm": bool(summary.get("has_data")),
            "summary": summary,
            "by_business_unit": by_bu_raw,
            "by_practice": by_pr_raw,
            "matrix": matrix,
            "bu_insights": insights,
            "practice_insights": practice_insights,
            "practices": [{"id": p.id, "name": p.name, "code": p.code} for p in practices],
            "business_units": [{"id": b.id, "name": b.name, "unit_type": b.unit_type} for b in bus],
        },
        "stage4_whitespace": {
            "classification": "AI hypotheses — not CRM pipeline",
            "items": plays[:40],
            "count": len(plays),
            "note": "Plays are Accelerate / Build-Partner / Shape Domain suggestions from live hypotheses. Scores stay provisional until CP confirms.",
        },
        "stage5_plan": {
            "live_plans": live_plans,
            "illustrative_plans": [{"classification": "illustrative", **r} for r in illustrative_plans] if not live_plans else [],
            "scope": "This is the top-down “where to play” view. Once an opportunity is qualified, Step 2 applies MEDDIC and relationship mapping.",
        },
        "leadership_questions": _leadership_questions(account, bu_rows, qp_total, bool(summary.get("has_data"))),
        "sources": ((account.settings or {}).get("pilot") or {}).get("sources") or story["sources"],
    }
