"""Deterministic financial analytics over canonical CRM snapshots. No LLM involvement.

Semantics (documented in DATA_MODEL.md / INGESTION_FRAMEWORK.md):
- Scope: for each source system, the latest committed snapshot date <= as_of. A pipeline = that snapshot's opportunities.
- Totals count each canonical opportunity once (distinct), only when amount_status == actual and currency known.
- Different currencies are never summed without an explicit dated FX rate; otherwise totals are reported per currency.
- Practice-level figures: explicitly allocated amounts are additive. Opportunities without allocation have their full
  amount *attributed* to each mapped practice; that measure is NON-ADDITIVE and labeled as such.
- Matrix row/column totals are recomputed from distinct opportunities, never summed from cells.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import (
    Account, BusinessUnit, CrmOpportunity, CrmOpportunitySnapshot, DataQualityIssue, FxRate, IngestionJob, OpportunityPracticeMapping,
    ServicePractice,
)

ZERO = Decimal("0")


def snapshot_scope(db: Session, account_id: str, as_of: date | None = None, source_system: str | None = None) -> list[dict]:
    q = (select(IngestionJob.source_system, func.max(CrmOpportunitySnapshot.snapshot_date))
         .join(CrmOpportunitySnapshot, CrmOpportunitySnapshot.ingestion_job_id == IngestionJob.id)
         .where(IngestionJob.account_id == account_id, IngestionJob.status == "committed"))
    if as_of:
        q = q.where(CrmOpportunitySnapshot.snapshot_date <= as_of)
    if source_system:
        q = q.where(IngestionJob.source_system == source_system)
    return [{"source_system": s, "snapshot_date": d} for s, d in db.execute(q.group_by(IngestionJob.source_system))]


def available_snapshots(db: Session, account_id: str) -> list[dict]:
    rows = db.execute(select(IngestionJob.source_system, CrmOpportunitySnapshot.snapshot_date, IngestionJob.id, IngestionJob.filename,
                             func.count(CrmOpportunitySnapshot.id))
                      .join(CrmOpportunitySnapshot, CrmOpportunitySnapshot.ingestion_job_id == IngestionJob.id)
                      .where(IngestionJob.account_id == account_id, IngestionJob.status == "committed")
                      .group_by(IngestionJob.source_system, CrmOpportunitySnapshot.snapshot_date, IngestionJob.id, IngestionJob.filename)
                      .order_by(CrmOpportunitySnapshot.snapshot_date.desc()))
    return [{"source_system": s, "snapshot_date": d.isoformat(), "job_id": j, "filename": f, "opportunities": n} for s, d, j, f, n in rows]


def load_snapshots(db: Session, account_id: str, scope: list[dict]) -> list[CrmOpportunitySnapshot]:
    if not scope:
        return []
    conds = [and_(IngestionJob.source_system == s["source_system"], CrmOpportunitySnapshot.snapshot_date == s["snapshot_date"]) for s in scope]
    from sqlalchemy import or_
    return list(db.scalars(select(CrmOpportunitySnapshot).join(IngestionJob, CrmOpportunitySnapshot.ingestion_job_id == IngestionJob.id)
                           .where(CrmOpportunitySnapshot.account_id == account_id, IngestionJob.status == "committed", or_(*conds))))


def _mappings(db: Session, snap_ids: list[str]) -> dict[str, list[OpportunityPracticeMapping]]:
    out: dict[str, list] = defaultdict(list)
    if snap_ids:
        for m in db.scalars(select(OpportunityPracticeMapping).where(OpportunityPracticeMapping.snapshot_id.in_(snap_ids))):
            out[m.snapshot_id].append(m)
    return out


class Bucket:
    """Accumulates distinct-opportunity amounts per currency plus exclusion reasons."""

    def __init__(self):
        self.amounts: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self.opps: set[str] = set()
        self.excluded: dict[str, int] = defaultdict(int)

    def add(self, s: CrmOpportunitySnapshot, amount: Decimal | None = None):
        if s.opportunity_id in self.opps:
            return
        self.opps.add(s.opportunity_id)
        amt = s.amount if amount is None else amount
        if s.amount_status != "actual" or amt is None:
            self.excluded[f"amount_{s.amount_status}"] += 1
        elif not s.currency:
            self.excluded["currency_unknown"] += 1
        else:
            self.amounts[s.currency] += amt

    def out(self, fx: "Fx | None" = None, target: str | None = None) -> dict:
        res = {"opportunity_count": len(self.opps), "amount_by_currency": {k: str(v) for k, v in sorted(self.amounts.items())},
               "excluded": dict(self.excluded)}
        if fx and target:
            res["amount_in_reporting_currency"] = fx.convert_total(self.amounts, target)
        return res


class Fx:
    def __init__(self, db: Session, as_of: date | None):
        self.db, self.as_of = db, as_of

    def rate(self, base: str, quote: str) -> FxRate | None:
        q = select(FxRate).where(FxRate.base_currency == base, FxRate.quote_currency == quote)
        if self.as_of:
            q = q.where(FxRate.rate_date <= self.as_of)
        return self.db.scalar(q.order_by(FxRate.rate_date.desc()).limit(1))

    def convert_total(self, amounts: dict[str, Decimal], target: str) -> dict:
        total, sources, missing = ZERO, [], []
        for cur, amt in amounts.items():
            if cur == target:
                total += amt
                continue
            r = self.rate(cur, target)
            if not r:
                missing.append(cur)
                continue
            total += (amt * r.rate).quantize(Decimal("0.01"))
            sources.append({"pair": f"{cur}/{target}", "rate": str(r.rate), "date": r.rate_date.isoformat(), "source": r.source})
        if missing:
            return {"amount": None, "currency": target, "status": "not_computable",
                    "reason": f"No dated FX rate for {sorted(missing)} -> {target}; totals shown per currency"}
        return {"amount": str(total), "currency": target, "status": "ok" if not sources else "converted", "fx": sources}


def _ctx(db: Session, account_id: str, as_of: date | None):
    acct = db.get(Account, account_id)
    scope = snapshot_scope(db, account_id, as_of)
    snaps = load_snapshots(db, account_id, scope)
    return acct, scope, snaps


def _scope_out(scope):
    return [{"source_system": s["source_system"], "snapshot_date": s["snapshot_date"].isoformat()} for s in scope]


def summary(db: Session, account_id: str, as_of: date | None = None) -> dict:
    acct, scope, snaps = _ctx(db, account_id, as_of)
    fx = Fx(db, as_of)
    by_q: dict[str, Bucket] = defaultdict(Bucket)
    combined = Bucket()
    for s in snaps:
        by_q[s.qualification_state].add(s)
        if s.qualification_state in ("qualified", "unqualified"):
            combined.add(s)
    maps = _mappings(db, [s.id for s in snaps])
    n_mappings = sum(len(v) for v in maps.values())
    low_conf = sum(1 for s in snaps if (s.extra or {}).get("bu_low_confidence"))
    bu_ids = {s.business_unit_id for s in snaps if s.business_unit_id}
    open_review = db.scalar(select(func.count()).select_from(DataQualityIssue).where(
        DataQualityIssue.account_id == account_id, DataQualityIssue.is_review_item.is_(True), DataQualityIssue.status == "open")) or 0
    total_bus = db.scalar(select(func.count()).select_from(BusinessUnit).where(BusinessUnit.account_id == account_id)) or 0
    rc = acct.reporting_currency
    return {
        "account_id": account_id,
        "scope": _scope_out(scope),
        "has_data": bool(snaps),
        "qualified": by_q["qualified"].out(fx, rc),
        "unqualified": by_q["unqualified"].out(fx, rc),
        "unknown_qualification": by_q["unknown"].out(fx, rc),
        "combined_reported": {**combined.out(fx, rc), "note": "Arithmetic sum of qualified + unqualified CRM pipeline over distinct opportunities"},
        "opportunity_count": len(snaps),
        "opportunity_practice_records": n_mappings,
        "low_confidence_bu_mappings": low_conf,
        "business_units_in_pipeline": len(bu_ids),
        "business_units_total": total_bus,
        "open_review_items": open_review,
        "semantics": "CRM pipeline only. Excludes AI hypotheses, estimates and whitespace potential.",
    }


def by_dimension(db: Session, account_id: str, dimension: str, as_of: date | None = None) -> dict:
    acct, scope, snaps = _ctx(db, account_id, as_of)
    maps = _mappings(db, [s.id for s in snaps])
    names = _names(db, account_id)
    rows: dict[str, dict] = {}

    def row(key):
        if key not in rows:
            rows[key] = {"key": key, "label": names.get(key, "Unmapped" if key == "__none__" else key),
                         "qualified": Bucket(), "unqualified": Bucket(), "unknown": Bucket(),
                         "allocated": defaultdict(lambda: ZERO), "attributed_full": Bucket()}
        return rows[key]

    if dimension == "business_unit":
        for s in snaps:
            row(s.business_unit_id or "__none__")[_q(s)].add(s)
    elif dimension == "practice":
        for s in snaps:
            ms = maps.get(s.id) or []
            if not ms:
                row("__none__")[_q(s)].add(s)
            for m in ms:
                r = row(m.practice_id)
                r[_q(s)].add(s)
                if m.allocation_method == "explicit" and m.allocated_amount is not None and s.currency:
                    r["allocated"][f"{_q(s)}|{s.currency}"] += m.allocated_amount
                else:
                    r["attributed_full"].add(s)
    else:
        raise ValueError("dimension must be business_unit or practice")
    out = []
    for r in rows.values():
        item = {"key": r["key"], "label": r["label"], "qualified": r["qualified"].out(), "unqualified": r["unqualified"].out(),
                "unknown_qualification": r["unknown"].out()}
        if dimension == "practice":
            item["allocated_amounts"] = {k: str(v) for k, v in sorted(r["allocated"].items())}
            item["unallocated_full_amount_attributed"] = {**r["attributed_full"].out(), "additive": False}
        out.append(item)
    out.sort(key=lambda x: x["label"])
    return {"dimension": dimension, "scope": _scope_out(scope), "rows": out,
            "additivity": "Rows are additive for business_unit. For practice, only allocated_amounts are additive; "
                          "opportunity counts and full-amount attribution are non-additive across practices."}


def _q(s) -> str:
    return s.qualification_state if s.qualification_state in ("qualified", "unqualified") else "unknown"


def _names(db: Session, account_id: str) -> dict[str, str]:
    n = {b.id: b.name for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id))}
    n.update({p.id: p.name for p in db.scalars(select(ServicePractice))})
    return n


def matrix(db: Session, account_id: str, as_of: date | None = None) -> dict:
    """BU x practice pipeline matrix with distinct-opportunity semantics."""
    acct, scope, snaps = _ctx(db, account_id, as_of)
    maps = _mappings(db, [s.id for s in snaps])
    cells: dict[tuple[str, str], dict] = {}
    row_tot: dict[str, dict] = {}
    col_tot: dict[str, dict] = {}

    def mk():
        return {"qualified": Bucket(), "unqualified": Bucket(), "unknown": Bucket(), "allocated": defaultdict(lambda: ZERO),
                "crm_ids": set(), "low_conf": 0, "needs_review": 0}

    for s in snaps:
        bu = s.business_unit_id or "__none__"
        ms = maps.get(s.id) or [None]
        rt = row_tot.setdefault(bu, mk())
        rt[_q(s)].add(s)
        for m in ms:
            pid = m.practice_id if m else "__none__"
            c = cells.setdefault((bu, pid), mk())
            c[_q(s)].add(s)
            c["crm_ids"].add(s.opportunity_id)
            if (s.extra or {}).get("bu_low_confidence"):
                c["low_conf"] += 1
            if m and m.review_status == "needs_review":
                c["needs_review"] += 1
            if m and m.allocation_method == "explicit" and m.allocated_amount is not None and s.currency:
                c["allocated"][f"{_q(s)}|{s.currency}"] += m.allocated_amount
            ct = col_tot.setdefault(pid, mk())
            ct[_q(s)].add(s)

    def ser(c):
        return {"qualified": c["qualified"].out(), "unqualified": c["unqualified"].out(), "unknown_qualification": c["unknown"].out(),
                "allocated_amounts": {k: str(v) for k, v in c["allocated"].items()}, "low_confidence_mappings": c["low_conf"],
                "needs_review": c["needs_review"]}

    return {"scope": _scope_out(scope),
            "cells": [{"business_unit_id": b, "practice_id": p, **ser(c)} for (b, p), c in cells.items()],
            "row_totals": {b: ser(c) for b, c in row_tot.items()}, "column_totals": {p: ser(c) for p, c in col_tot.items()},
            "additivity": "Cells count an opportunity in every practice it maps to; row/column totals are recomputed over distinct opportunities."}


def drilldown(db: Session, account_id: str, as_of: date | None = None, *, business_unit_id: str | None = None,
              practice_id: str | None = None, qualification: str | None = None, limit: int = 500, offset: int = 0) -> dict:
    acct, scope, snaps = _ctx(db, account_id, as_of)
    maps = _mappings(db, [s.id for s in snaps])
    names = _names(db, account_id)
    crm = {o.id: o for o in db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == account_id))}
    rows = []
    for s in snaps:
        if business_unit_id and (s.business_unit_id or "__none__") != business_unit_id:
            continue
        if qualification and _q(s) != qualification:
            continue
        ms = maps.get(s.id) or []
        if practice_id and not any(m.practice_id == practice_id for m in ms) and not (practice_id == "__none__" and not ms):
            continue
        o = crm.get(s.opportunity_id)
        rows.append({
            "opportunity_id": s.opportunity_id, "crm_id": o.crm_id if o else None, "id_resolution": o.id_resolution if o else None,
            "name": s.name, "business_unit": names.get(s.business_unit_id), "business_unit_id": s.business_unit_id,
            "raw_business_unit": s.raw_business_unit, "bu_mapping_confidence": s.bu_mapping_confidence,
            "raw_stage": s.raw_stage, "normalized_stage": s.normalized_stage, "raw_qualification": s.raw_qualification,
            "qualification_state": s.qualification_state, "amount": str(s.amount) if s.amount is not None else None,
            "amount_status": s.amount_status, "amount_type": s.amount_type, "currency": s.currency,
            "close_date": s.close_date.isoformat() if s.close_date else None, "owner": s.owner,
            "snapshot_date": s.snapshot_date.isoformat(), "lineage": s.lineage,
            "practices": [{"practice_id": m.practice_id, "practice": names.get(m.practice_id), "raw": m.raw_practice,
                           "allocated_amount": str(m.allocated_amount) if m.allocated_amount is not None else None,
                           "allocation_method": m.allocation_method, "review_status": m.review_status} for m in ms],
        })
    rows.sort(key=lambda r: (r["business_unit"] or "", r["crm_id"] or ""))
    return {"scope": _scope_out(scope), "total": len(rows), "items": rows[offset:offset + limit]}


def movement(db: Session, account_id: str, from_date: date, to_date: date, source_system: str = "crm") -> dict:
    """Compare two snapshots: new, removed, stage/qualification/amount changes, and total deltas."""
    a = load_snapshots(db, account_id, [{"source_system": source_system, "snapshot_date": from_date}])
    b = load_snapshots(db, account_id, [{"source_system": source_system, "snapshot_date": to_date}])
    if not a or not b:
        return {"available": False, "reason": "Both snapshots must exist", "from": from_date.isoformat(), "to": to_date.isoformat()}
    ia, ib = {s.opportunity_id: s for s in a}, {s.opportunity_id: s for s in b}
    crm = {o.id: o.crm_id for o in db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == account_id))}
    changes = []
    for oid in sorted(set(ia) | set(ib), key=lambda x: crm.get(x, "")):
        sa, sb = ia.get(oid), ib.get(oid)
        if sa and not sb:
            changes.append({"crm_id": crm.get(oid), "change": "removed", "from": _brief(sa)})
        elif sb and not sa:
            changes.append({"crm_id": crm.get(oid), "change": "new", "to": _brief(sb)})
        else:
            diffs = {f: {"from": _v(getattr(sa, f)), "to": _v(getattr(sb, f))} for f in
                     ("qualification_state", "normalized_stage", "amount", "currency", "business_unit_id", "close_date")
                     if getattr(sa, f) != getattr(sb, f)}
            if diffs:
                kind = "qualified" if diffs.get("qualification_state", {}).get("to") == "qualified" else "changed"
                changes.append({"crm_id": crm.get(oid), "change": kind, "diffs": diffs})
    def totals(snaps):
        out = {}
        for q in ("qualified", "unqualified"):
            bk = Bucket()
            for s in snaps:
                if s.qualification_state == q:
                    bk.add(s)
            out[q] = bk.out()
        return out
    ta, tb = totals(a), totals(b)
    delta = {}
    for q in ("qualified", "unqualified"):
        curs = set(ta[q]["amount_by_currency"]) | set(tb[q]["amount_by_currency"])
        delta[q] = {c: str(Decimal(tb[q]["amount_by_currency"].get(c, "0")) - Decimal(ta[q]["amount_by_currency"].get(c, "0"))) for c in sorted(curs)}
    counts = defaultdict(int)
    for c in changes:
        counts[c["change"]] += 1
    return {"available": True, "from": from_date.isoformat(), "to": to_date.isoformat(), "totals_from": ta, "totals_to": tb,
            "delta": delta, "counts": dict(counts), "changes": changes}


def _brief(s):
    return {"name": s.name, "qualification_state": s.qualification_state, "amount": _v(s.amount), "currency": s.currency}


def _v(x):
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, date):
        return x.isoformat()
    return x


def reconcile_baseline(db: Session, account_id: str, baseline: dict, as_of: date | None = None) -> dict:
    """Compare computed metrics with a labeled reference baseline. Reports discrepancies; never forces agreement."""
    s = summary(db, account_id, as_of)
    cur = baseline.get("currency", "USD")
    scale = Decimal(str(baseline.get("amount_scale", 1)))

    def amt(bucket):
        v = s[bucket]["amount_by_currency"].get(cur)
        return Decimal(v) if v is not None else None

    checks = []

    def check(metric, expected, actual, tolerance=Decimal("0")):
        if expected is None:
            return
        if actual is None:
            status = "missing"
        else:
            diff = Decimal(str(actual)) - Decimal(str(expected))
            status = "match" if abs(diff) <= tolerance else "discrepancy"
        checks.append({"metric": metric, "baseline": str(expected), "computed": None if actual is None else str(actual),
                       "difference": None if actual is None else str(Decimal(str(actual)) - Decimal(str(expected))), "status": status})

    tol = Decimal(str(baseline.get("amount_tolerance", "0.01"))) * scale
    m = baseline.get("metrics", {})
    if "qualified_pipeline" in m:
        check("qualified_pipeline", Decimal(str(m["qualified_pipeline"])) * scale, amt("qualified"), tol)
    if "unqualified_pipeline" in m:
        check("unqualified_pipeline", Decimal(str(m["unqualified_pipeline"])) * scale, amt("unqualified"), tol)
    if "combined_pipeline" in m:
        check("combined_pipeline", Decimal(str(m["combined_pipeline"])) * scale, amt("combined_reported"), tol)
    if "opportunity_practice_records" in m:
        check("opportunity_practice_records", m["opportunity_practice_records"], s["opportunity_practice_records"])
    if "low_confidence_bu_mappings" in m:
        check("low_confidence_bu_mappings", m["low_confidence_bu_mappings"], s["low_confidence_bu_mappings"])
    if "business_units" in m:
        check("business_units", m["business_units"], s["business_units_total"])
    return {"baseline_label": baseline.get("label"), "baseline_classification": baseline.get("classification", "reference"),
            "scope": s["scope"], "checks": checks,
            "status": "no_data" if not s["has_data"] else ("reconciled" if all(c["status"] == "match" for c in checks) else "discrepancies"),
            "notes": ["Computed values come from committed canonical records; baseline values are not used in any calculation.",
                      "opportunity_practice_records counts mapping records, which differ from unique CRM opportunities."]}
