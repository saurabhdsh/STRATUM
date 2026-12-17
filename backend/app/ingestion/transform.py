"""Deterministic transform of profiled sheets + confirmed mappings into canonical records (dry run).

Rules (see INGESTION_FRAMEWORK.md):
- Canonical opportunity = rows grouped by CRM id. Practice mappings are separate many-to-many records.
- An opportunity-level amount column repeated across practice rows is NOT summed. Differing values -> conflicting.
- Practice-level (allocated) amounts are only those from a column explicitly mapped as practice_amount; allocations are
  verified against the opportunity amount.
- Missing amounts are missing (None), never zero. Unparseable values are preserved raw and reported.
- Rows with no identifier are quarantined with reasons; summary/total rows are quarantined as report artifacts.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.services.competition import split_names
from app.ingestion.normalize import (
    extract_crm_id, is_blank, norm_text, parse_amount, parse_confidence, parse_currency, parse_date, parse_qualification,
)
from app.ingestion.profiler import SUMMARY_ROW_RX
from app.ingestion.readers import Grid
from app.ingestion.resolver import AUTO_ACCEPT, Match, Resolver

ALLOCATION_TOLERANCE = Decimal("0.01")


def _issue(issues, issue_type, severity, message, lineage=None, review=False, **details):
    issues.append({"issue_type": issue_type, "severity": severity, "message": message, "lineage": lineage or {},
                   "is_review_item": review, "details": details})


def _cell(row, idx):
    return row[idx] if idx is not None and idx < len(row) else None


class StageLookup:
    def __init__(self, mappings: dict[str, tuple[str, str]]):
        self.m = mappings  # norm raw -> (normalized_stage, qualification_state)

    def get(self, raw) -> tuple[str, str] | None:
        if is_blank(raw):
            return None
        n = norm_text(raw)
        if n in self.m:
            return self.m[n]
        # tolerate prefixes like "3 - Proposal" / "Stage 4: Negotiation"
        stripped = norm_text(" ".join(t for t in n.split() if not t.isdigit() and t != "stage"))
        return self.m.get(stripped)


def synthesize_id(account_id: str, name: str) -> str:
    return "SYN-" + hashlib.sha256(f"{account_id}|{norm_text(name)}".encode()).hexdigest()[:10].upper()


def transform(account_id: str, filename: str, grids: dict[str, Grid], mappings: list[dict], *, bu_res: Resolver,
              practice_res: Resolver, stages: StageLookup, low_conf_threshold: float = 0.7,
              default_snapshot: date | None = None) -> dict:
    issues: list[dict] = []
    quarantine: list[dict] = []
    groups: dict[str, dict] = {}
    revenue: list[dict] = []
    engagements: list[dict] = []
    bu_refs: list[dict] = []
    stats = defaultdict(int)
    unmapped_stage_seen: set[str] = set()
    snapshot_dates: set[date] = set()

    for m in mappings:
        role = m["sheet_role"]
        if role == "ignore":
            continue
        g = grids.get(m["sheet_name"])
        if g is None:
            _issue(issues, "missing_sheet", "error", f"Sheet '{m['sheet_name']}' not found in workbook")
            continue
        col = {c["field"]: c for c in m["columns"] if c.get("field")}
        idx = {f: c["index"] for f, c in col.items()}
        scale = {f: (Decimal(c["scale"]) if c.get("scale") else None) for f, c in col.items()}
        defaults = m.get("defaults") or {}
        default_currency = defaults.get("currency")
        start = m["data_start_row"] - 1

        for r_i in range(start, g.n_rows):
            row = g.rows[r_i]
            if not any(not is_blank(v) for v in row):
                continue
            lineage = {"workbook": filename, "sheet": g.name, "row": r_i + 1}
            raw = {(m["columns"][c]["header"] if c < len(m["columns"]) else f"col{c+1}"): _json(v) for c, v in enumerate(row) if not is_blank(v)}
            stats[f"rows:{role}"] += 1
            if any(isinstance(v, str) and SUMMARY_ROW_RX.match(v) for v in row[:4]):
                quarantine.append({"sheet_name": g.name, "row_number": r_i + 1, "raw": raw, "reasons": ["summary/total row (report artifact)"]})
                stats["quarantined"] += 1
                continue

            if role == "business_units":
                name = _cell(row, idx.get("business_unit"))
                if not is_blank(name):
                    bu_refs.append({"name": str(name).strip(), "description": str(_cell(row, idx.get("description")) or ""), "lineage": lineage})
                continue

            if role in ("revenue", "engagements"):
                _transform_presence_row(role, row, idx, scale, default_currency, lineage, raw, bu_res, practice_res, revenue,
                                        engagements, issues, quarantine, stats)
                continue

            # ---- CRM opportunities ------------------------------------------------------------------
            raw_id = _cell(row, idx.get("crm_id"))
            name = _cell(row, idx.get("opportunity_name"))
            crm_id = extract_crm_id(raw_id)
            id_resolution = "source"
            if not crm_id:
                if is_blank(name):
                    quarantine.append({"sheet_name": g.name, "row_number": r_i + 1, "raw": raw,
                                       "reasons": ["no CRM opportunity id and no opportunity name"]})
                    stats["quarantined"] += 1
                    continue
                crm_id = synthesize_id(account_id, str(name))
                id_resolution = "synthesized"
            amount_col = next((f for f in ("tcv", "acv", "amount") if f in idx), None)
            raw_amount = _cell(row, idx.get(amount_col)) if amount_col else None
            amount, cur_hint, amount_err = parse_amount(raw_amount, scale.get(amount_col)) if amount_col else (None, None, None)
            raw_alloc = _cell(row, idx.get("practice_amount"))
            alloc, alloc_cur, alloc_err = parse_amount(raw_alloc, scale.get("practice_amount")) if "practice_amount" in idx else (None, None, None)
            currency = (parse_currency(_cell(row, idx.get("currency"))) or cur_hint or alloc_cur
                        or (col[amount_col]["currency_hint"] if amount_col else None) or default_currency)
            snap, _ = parse_date(_cell(row, idx.get("snapshot_date")))
            if snap:
                snapshot_dates.add(snap)
            close, close_err = parse_date(_cell(row, idx.get("close_date")))
            if close_err:
                _issue(issues, "invalid_date", "warning", f"Close date not recognized: {close_err}", lineage)
            raw_stage = _cell(row, idx.get("stage"))
            raw_qual = _cell(row, idx.get("qualification"))
            src_conf = parse_confidence(_cell(row, idx.get("bu_mapping_confidence")))
            raw_bu = _cell(row, idx.get("business_unit"))
            raw_practice = _cell(row, idx.get("service_practice"))

            grp = groups.get(crm_id)
            row_sig = json.dumps(raw, sort_keys=True, default=str)
            if grp is None:
                grp = groups[crm_id] = {
                    "crm_id": crm_id, "id_resolution": id_resolution, "names": set(), "raw_bus": [], "amounts": [], "raw_amounts": [],
                    "currencies": set(), "raw_stages": set(), "raw_quals": set(), "closes": set(), "owners": set(), "competitors": [],
                    "src_confs": [], "practices": {}, "lineage": [], "row_sigs": set(),
                    "amount_type": {"tcv": "tcv", "acv": "acv"}.get(amount_col or "", "unspecified"),
                }
                if id_resolution == "synthesized":
                    _issue(issues, "unresolved_crm_id", "warning",
                           f"No CRM id for '{name}'; synthesized id {crm_id} pending review", lineage, review=True, crm_id=crm_id)
            if row_sig in grp["row_sigs"]:
                _issue(issues, "duplicate_row", "warning", f"Exact duplicate row for {crm_id} ignored", lineage, crm_id=crm_id)
                stats["duplicate_rows"] += 1
                continue
            grp["row_sigs"].add(row_sig)
            grp["lineage"].append(lineage)
            if not is_blank(name):
                grp["names"].add(str(name).strip())
            if not is_blank(raw_bu):
                grp["raw_bus"].append((str(raw_bu).strip(), src_conf, lineage))
            if amount_err:
                _issue(issues, "unparseable_amount", "error", f"{crm_id}: amount '{raw_amount}' could not be parsed ({amount_err}); treated as missing",
                       lineage, crm_id=crm_id, raw=str(raw_amount))
                grp["raw_amounts"].append(str(raw_amount))
            elif amount is not None:
                grp["amounts"].append(amount)
            if currency:
                grp["currencies"].add(currency)
            if not is_blank(raw_stage):
                grp["raw_stages"].add(str(raw_stage).strip())
            if not is_blank(raw_qual):
                grp["raw_quals"].add(str(raw_qual).strip())
            if close:
                grp["closes"].add(close)
            if not is_blank(_cell(row, idx.get("owner"))):
                grp["owners"].add(str(_cell(row, idx.get("owner"))).strip())
            for cn in split_names(_cell(row, idx.get("competitor"))):
                if cn not in grp["competitors"]:
                    grp["competitors"].append(cn)
            if src_conf is not None:
                grp["src_confs"].append(src_conf)
            if alloc_err:
                _issue(issues, "unparseable_amount", "error", f"{crm_id}: practice amount '{raw_alloc}' unparseable", lineage, crm_id=crm_id)
            if not is_blank(raw_practice):
                pm = practice_res.resolve(str(raw_practice))
                key = pm.id or f"new:{norm_text(raw_practice)}"
                if key in grp["practices"]:
                    prev = grp["practices"][key]
                    _issue(issues, "duplicate_practice_mapping", "warning",
                           f"{crm_id}: practice '{raw_practice}' mapped more than once; first mapping kept", lineage, crm_id=crm_id)
                    if alloc is not None and prev["allocated_amount"] is not None and alloc != prev["allocated_amount"]:
                        _issue(issues, "conflicting_allocation", "error", f"{crm_id}: conflicting allocations for '{raw_practice}'",
                               lineage, crm_id=crm_id, values=[str(prev["allocated_amount"]), str(alloc)])
                else:
                    grp["practices"][key] = {"raw": str(raw_practice).strip(), "match": pm.as_dict(), "allocated_amount": alloc,
                                             "source_confidence": src_conf, "lineage": [lineage]}

    # ---- finalize opportunity groups ---------------------------------------------------------------
    opportunities = []
    snapshot = default_snapshot
    if len(snapshot_dates) == 1:
        snapshot = next(iter(snapshot_dates))
    elif len(snapshot_dates) > 1:
        _issue(issues, "multiple_snapshot_dates", "error", f"Multiple snapshot dates in one file: {sorted(map(str, snapshot_dates))}; "
               "split the file or set a snapshot date explicitly")
    if snapshot is None:
        snapshot = date.today()
        _issue(issues, "snapshot_date_defaulted", "warning", f"No snapshot date supplied; using import date {snapshot.isoformat()}")

    for crm_id, gdata in groups.items():
        lineage0 = gdata["lineage"][0]
        names = sorted(gdata["names"])
        if len(names) > 1:
            _issue(issues, "conflicting_name", "warning", f"{crm_id}: multiple names {names}; first used", lineage0, crm_id=crm_id)
        distinct_amounts = sorted(set(gdata["amounts"]))
        allocs = [p["allocated_amount"] for p in gdata["practices"].values() if p["allocated_amount"] is not None]
        amount, amount_status = None, "missing"
        if len(distinct_amounts) == 1:
            amount, amount_status = distinct_amounts[0], "actual"
        elif len(distinct_amounts) > 1:
            amount_status = "conflicting"
            _issue(issues, "conflicting_amount", "error",
                   f"{crm_id}: opportunity-level amount differs across rows {list(map(str, distinct_amounts))}. Not summed. "
                   "If this column holds practice-level allocations, remap it to 'practice_amount'.",
                   lineage0, review=True, crm_id=crm_id, values=list(map(str, distinct_amounts)))
        elif allocs and len(allocs) == len(gdata["practices"]):
            amount, amount_status = sum(allocs, Decimal("0")), "actual"
            _issue(issues, "amount_derived_from_allocations", "info", f"{crm_id}: amount derived from explicit practice allocations", lineage0, crm_id=crm_id)
        else:
            _issue(issues, "missing_amount", "warning", f"{crm_id}: no amount available (unknown, not zero)", lineage0, crm_id=crm_id)
        if allocs and amount is not None and amount_status == "actual":
            total = sum(allocs, Decimal("0"))
            if len(allocs) < len(gdata["practices"]):
                _issue(issues, "partial_allocation", "warning", f"{crm_id}: only {len(allocs)}/{len(gdata['practices'])} practice mappings carry allocations",
                       lineage0, crm_id=crm_id)
            if abs(total - amount) > ALLOCATION_TOLERANCE and len(allocs) == len(gdata["practices"]):
                _issue(issues, "allocation_mismatch", "error", f"{crm_id}: allocations sum {total} != opportunity amount {amount}",
                       lineage0, review=True, crm_id=crm_id, allocated_total=str(total), amount=str(amount))
        currency = None
        if len(gdata["currencies"]) == 1:
            currency = next(iter(gdata["currencies"]))
        elif len(gdata["currencies"]) > 1:
            _issue(issues, "conflicting_currency", "error", f"{crm_id}: multiple currencies {sorted(gdata['currencies'])}", lineage0, crm_id=crm_id)
        if amount is not None and not currency:
            _issue(issues, "missing_currency", "error", f"{crm_id}: amount has no currency; excluded from aggregates until resolved",
                   lineage0, review=True, crm_id=crm_id)

        # stage + qualification (explicit CRM qualification preserved; stage mapping is a fallback)
        raw_stage = sorted(gdata["raw_stages"])[0] if gdata["raw_stages"] else None
        if len(gdata["raw_stages"]) > 1:
            _issue(issues, "conflicting_stage", "warning", f"{crm_id}: multiple stages {sorted(gdata['raw_stages'])}", lineage0, crm_id=crm_id)
        st = stages.get(raw_stage)
        normalized_stage = st[0] if st else "unknown"
        if raw_stage and not st and norm_text(raw_stage) not in unmapped_stage_seen:
            unmapped_stage_seen.add(norm_text(raw_stage))
            _issue(issues, "unmapped_stage", "warning", f"CRM stage '{raw_stage}' has no stage mapping", lineage0, review=True, raw_stage=raw_stage)
        raw_qual = sorted(gdata["raw_quals"])[0] if gdata["raw_quals"] else None
        qual = parse_qualification(raw_qual) if raw_qual else None
        if raw_qual and not qual:
            _issue(issues, "unrecognized_qualification", "warning", f"{crm_id}: qualification value '{raw_qual}' not recognized", lineage0, crm_id=crm_id)
        if qual and st and st[1] != "unknown" and st[1] != qual:
            _issue(issues, "stage_qualification_inconsistent", "warning",
                   f"{crm_id}: CRM qualification '{raw_qual}' disagrees with stage '{raw_stage}' mapping ({st[1]}); CRM value preserved",
                   lineage0, crm_id=crm_id)
        qualification = qual or (st[1] if st else "unknown")

        # business unit resolution
        bu_match, raw_bu, src_conf = None, None, None
        if gdata["raw_bus"]:
            raw_bu, src_conf, _ = gdata["raw_bus"][0]
            if len({b[0] for b in gdata["raw_bus"]}) > 1:
                _issue(issues, "conflicting_bu", "warning", f"{crm_id}: rows reference different BUs {sorted({b[0] for b in gdata['raw_bus']})}",
                       lineage0, review=True, crm_id=crm_id)
            bu_match = bu_res.resolve(raw_bu)
        low_conf = (src_conf is not None and src_conf < low_conf_threshold) or (
            bu_match is not None and bu_match.method == "fuzzy" and bu_match.confidence < AUTO_ACCEPT)
        if low_conf:
            _issue(issues, "low_confidence_bu_mapping", "warning",
                   f"{crm_id}: BU '{raw_bu}' mapping is low confidence (source={src_conf}, match={bu_match.as_dict() if bu_match else None})",
                   lineage0, review=True, crm_id=crm_id, raw_bu=raw_bu, source_confidence=src_conf,
                   match=bu_match.as_dict() if bu_match else None)
        if not raw_bu:
            _issue(issues, "missing_bu", "warning", f"{crm_id}: no business unit", lineage0, review=True, crm_id=crm_id)

        practices = []
        for p in gdata["practices"].values():
            pm = p["match"]
            if pm["method"] == "new":
                _issue(issues, "unknown_practice", "warning", f"Practice '{p['raw']}' not in catalog; created as unapproved", p["lineage"][0],
                       review=True, raw_practice=p["raw"])
            elif pm["method"] == "fuzzy" and pm["confidence"] < AUTO_ACCEPT:
                _issue(issues, "low_confidence_practice_mapping", "warning", f"{crm_id}: practice '{p['raw']}' ~ '{pm['name']}' ({pm['confidence']})",
                       p["lineage"][0], review=True, crm_id=crm_id)
            practices.append({**p, "allocated_amount": _s(p["allocated_amount"]),
                              "needs_review": pm["method"] == "new" or (pm["method"] == "fuzzy" and pm["confidence"] < AUTO_ACCEPT)})

        opportunities.append({
            "crm_id": crm_id, "id_resolution": gdata["id_resolution"], "name": names[0] if names else None,
            "raw_business_unit": raw_bu, "bu_match": bu_match.as_dict() if bu_match else None, "bu_low_confidence": bool(low_conf),
            "source_confidence": src_conf, "raw_stage": raw_stage, "normalized_stage": normalized_stage, "raw_qualification": raw_qual,
            "qualification_state": qualification, "amount": _s(amount), "amount_status": amount_status, "amount_type": gdata["amount_type"],
            "raw_amount": gdata["raw_amounts"][0] if gdata["raw_amounts"] else None,
            "currency": currency, "close_date": min(gdata["closes"]).isoformat() if gdata["closes"] else None,
            "owner": sorted(gdata["owners"])[0] if gdata["owners"] else None, "practices": practices, "lineage": gdata["lineage"],
            "competitors": gdata["competitors"],
        })
    stats["opportunities"] = len(opportunities)
    stats["practice_mappings"] = sum(len(o["practices"]) for o in opportunities)
    stats["issues"] = len(issues)
    stats["review_items"] = sum(1 for i in issues if i["is_review_item"])
    return {"snapshot_date": snapshot.isoformat(), "opportunities": opportunities, "revenue": revenue, "engagements": engagements,
            "business_units": bu_refs, "issues": issues, "quarantine": quarantine, "stats": dict(stats)}


def _transform_presence_row(role, row, idx, scale, default_currency, lineage, raw, bu_res, practice_res, revenue, engagements,
                            issues, quarantine, stats):
    bu = _cell(row, idx.get("business_unit"))
    pr = _cell(row, idx.get("service_practice"))
    bu_m = bu_res.resolve(str(bu)) if not is_blank(bu) else Match(None, None, 0, "none")
    pr_m = practice_res.resolve(str(pr)) if not is_blank(pr) else Match(None, None, 0, "none")
    if role == "revenue":
        amt, cur, err = parse_amount(_cell(row, idx.get("revenue_amount")), scale.get("revenue_amount"))
        cur = parse_currency(_cell(row, idx.get("currency"))) or cur or default_currency
        ps, _ = parse_date(_cell(row, idx.get("period_start")))
        pe, _ = parse_date(_cell(row, idx.get("period_end")))
        period = _cell(row, idx.get("period"))
        if (not ps or not pe) and not is_blank(period):
            ps, pe = _period_bounds(str(period))
        reasons = []
        if amt is None:
            reasons.append("revenue amount missing or unparseable" + (f" ({err})" if err else ""))
        if not cur:
            reasons.append("no currency")
        if not ps or not pe:
            reasons.append("revenue period not determinable")
        if reasons:
            quarantine.append({"sheet_name": lineage["sheet"], "row_number": lineage["row"], "raw": raw, "reasons": reasons})
            stats["quarantined"] += 1
            return
        revenue.append({"amount": str(amt), "currency": cur, "period_start": ps.isoformat(), "period_end": pe.isoformat(),
                        "raw_bu": None if is_blank(bu) else str(bu), "bu_match": bu_m.as_dict(),
                        "raw_practice": None if is_blank(pr) else str(pr), "practice_match": pr_m.as_dict(), "lineage": lineage, "raw": raw})
    else:
        name = _cell(row, idx.get("engagement_name"))
        if is_blank(name):
            quarantine.append({"sheet_name": lineage["sheet"], "row_number": lineage["row"], "raw": raw, "reasons": ["engagement name missing"]})
            stats["quarantined"] += 1
            return
        sd, _ = parse_date(_cell(row, idx.get("start_date")))
        ed, _ = parse_date(_cell(row, idx.get("end_date")))
        tcv, cur, _ = parse_amount(_cell(row, idx.get("tcv")), scale.get("tcv")) if "tcv" in idx else (None, None, None)
        engagements.append({"name": str(name).strip(), "start_date": sd.isoformat() if sd else None, "end_date": ed.isoformat() if ed else None,
                            "tcv": _s(tcv), "currency": parse_currency(_cell(row, idx.get("currency"))) or cur or default_currency,
                            "raw_bu": None if is_blank(bu) else str(bu), "bu_match": bu_m.as_dict(),
                            "raw_practice": None if is_blank(pr) else str(pr), "practice_match": pr_m.as_dict(), "lineage": lineage,
                            "description": str(_cell(row, idx.get("description")) or "")})


def _period_bounds(p: str) -> tuple[date | None, date | None]:
    import re
    t = p.strip().upper()
    m = re.match(r"^FY\s*'?(\d{2,4})$", t)
    if m:
        y = int(m.group(1))
        y = y + 2000 if y < 100 else y
        return date(y, 1, 1), date(y, 12, 31)
    m = re.match(r"^(\d{4})$", t)
    if m:
        y = int(m.group(1))
        return date(y, 1, 1), date(y, 12, 31)
    m = re.match(r"^Q([1-4])\s*[- ]?\s*(?:FY)?\s*'?(\d{2,4})$", t) or re.match(r"^(?:FY)?\s*'?(\d{2,4})\s*[- ]?\s*Q([1-4])$", t)
    if m:
        a, b = m.groups()
        q, y = (int(a), int(b)) if len(a) == 1 else (int(b), int(a))
        y = y + 2000 if y < 100 else y
        import calendar
        end_month = q * 3
        return date(y, end_month - 2, 1), date(y, end_month, calendar.monthrange(y, end_month)[1])
    return None, None


def _s(d):
    return None if d is None else str(d)


def _json(v):
    from datetime import datetime
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v if isinstance(v, (int, float, str, bool)) or v is None else str(v)
