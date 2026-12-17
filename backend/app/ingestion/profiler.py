"""Workbook understanding: header detection (incl. multi-row/merged headers), semantic column classification,
type inference and sheet-role inference. Produces a structured profile + proposed mapping; never commits data."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from app.ingestion.normalize import (
    currency_from_text, extract_crm_id, is_blank, norm_text, parse_amount, parse_confidence, parse_currency, parse_date,
    parse_qualification, scale_from_text,
)
from app.ingestion.readers import Grid

# canonical field -> (synonyms, value kind)
FIELDS: dict[str, tuple[list[str], str]] = {
    "crm_id": (["opportunity id", "opp id", "crm id", "opportunity number", "opp number", "opportunity no", "opp no", "opportunity code",
                "deal id", "opportunity ref", "sfdc id", "crm opportunity id", "opty id", "pursuit id"], "id"),
    "opportunity_name": (["opportunity name", "opportunity", "opp name", "deal name", "pursuit name", "opportunity title",
                          "opportunity description", "deal", "pursuit"], "text"),
    "account_name": (["account", "account name", "customer", "customer name", "client", "client name"], "text"),
    "business_unit": (["business unit", "bu", "customer bu", "client bu", "segment", "business area", "division", "line of business",
                       "lob", "bu function", "business function", "function", "bu horizontal function", "mapped bu", "customer business unit"], "text"),
    "service_practice": (["service practice", "practice", "service line", "tcs practice", "offering", "unit practice", "iou practice",
                          "service", "practice name", "service unit", "mapped practice"], "text"),
    "amount": (["amount", "value", "deal value", "opportunity value", "opp value", "total value", "pipeline value",
                "pipeline", "opportunity amount", "deal size", "size"], "money"),
    "tcv": (["tcv", "total contract value", "tcv usd", "tcv value"], "money"),
    "acv": (["acv", "annual contract value", "acv usd"], "money"),
    "practice_amount": (["practice value", "practice amount", "allocated value", "allocated amount", "practice tcv",
                         "practice share", "split value", "allocation"], "money"),
    "currency": (["currency", "ccy", "currency code", "deal currency"], "currency"),
    "stage": (["stage", "sales stage", "opportunity stage", "status", "deal stage", "phase", "pipeline stage"], "text"),
    "qualification": (["qualified unqualified", "qualification", "qualification status", "pipeline type", "qualified",
                       "pipeline category", "q uq", "qualified flag", "pipeline status"], "qualification"),
    "close_date": (["close date", "expected close date", "closing date", "decision date", "expected close", "close month",
                    "target close", "close quarter"], "date"),
    "owner": (["owner", "opportunity owner", "account owner", "client partner", "deal owner", "sales owner", "pursuit lead"], "text"),
    "competitor": (["competitor", "competitors", "primary competitor", "main competitor", "key competitor", "competition", "incumbent",
                    "incumbent vendor", "competing vendor", "competitor name"], "text"),
    "snapshot_date": (["snapshot date", "as of", "as of date", "report date", "extract date", "data as of"], "date"),
    "bu_mapping_confidence": (["mapping confidence", "confidence", "bu mapping confidence", "bu confidence", "match confidence",
                               "mapping quality"], "confidence"),
    "revenue_amount": (["revenue", "recognized revenue", "actual revenue", "tcs revenue", "billed revenue", "revenue usd"], "money"),
    "period_start": (["period start", "from date", "start of period"], "date"),
    "period_end": (["period end", "to date", "end of period"], "date"),
    "period": (["period", "fiscal year", "fy", "quarter", "fiscal period", "year"], "text"),
    "engagement_name": (["engagement", "engagement name", "project", "project name", "contract", "contract name", "program"], "text"),
    "start_date": (["start date", "contract start", "engagement start"], "date"),
    "end_date": (["end date", "contract end", "engagement end", "expiry date", "renewal date"], "date"),
    "description": (["description", "notes", "comments", "remarks", "summary"], "text"),
}

ROLE_SIGNATURES = {
    "crm_opportunities": ({"crm_id", "opportunity_name"}, {"amount", "tcv", "acv", "stage", "qualification", "practice_amount"}),
    "revenue": ({"revenue_amount"}, {"period", "period_start", "period_end", "business_unit", "service_practice"}),
    "engagements": ({"engagement_name"}, {"start_date", "end_date", "business_unit", "service_practice", "tcv"}),
    "business_units": ({"business_unit"}, {"description"}),
}

SUMMARY_ROW_RX = re.compile(r"^\s*(grand\s+)?(sub\s*)?totals?\b|^\s*sum\b", re.I)


@dataclass
class ColumnProfile:
    index: int
    header: str
    field: str | None
    confidence: float
    reason: str
    kind_stats: dict
    scale: str | None
    currency_hint: str | None
    sample_values: list
    candidates: list


def _value_kind(v) -> str:
    if is_blank(v):
        return "blank"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (datetime, date)):
        return "date"
    if isinstance(v, (int, float)):
        return "number"
    s = str(v).strip()
    if parse_amount(s)[0] is not None and re.fullmatch(r"[\s\$€£₹(),.\-0-9A-Za-z]*", s) and re.search(r"\d", s) and len(s) < 25 \
            and not re.search(r"[A-Za-z]{4,}", s):
        return "number"
    if parse_date(s)[0] is not None:
        return "date"
    return "text"


def _row_header_score(row: list, next_rows: list[list]) -> float:
    vals = [v for v in row if not is_blank(v)]
    if len(vals) < 2:
        return 0.0
    texty = sum(1 for v in vals if isinstance(v, str) and _value_kind(v) == "text")
    distinct = len({norm_text(v) for v in vals}) / len(vals)
    syn_hits = sum(1 for v in vals if isinstance(v, str) and _best_field(norm_text(v))[1] >= 0.8)
    data_numeric = 0
    for nr in next_rows:
        data_numeric += sum(1 for v in nr if _value_kind(v) in ("number", "date"))
    return (texty / len(vals)) * 2 + distinct + syn_hits * 0.8 + min(data_numeric, 10) * 0.1 + min(len(vals), 12) * 0.05


def _best_field(h: str) -> tuple[str | None, float, list]:
    if not h:
        return None, 0.0, []
    scored = []
    toks = set(h.split())
    for f, (syns, _) in FIELDS.items():
        best = 0.0
        for syn in syns:
            if h == syn:
                best = max(best, 1.0)
            elif re.search(rf"\b{re.escape(syn)}\b", h):
                best = max(best, (0.8 + min(0.15, 0.05 * len(syn.split()))) if len(syn) > 3 else 0.7)
            else:
                st = set(syn.split())
                if st and toks:
                    j = len(st & toks) / len(st | toks)
                    if j >= 0.5:
                        best = max(best, 0.5 + 0.3 * j)
        if best:
            scored.append((f, round(best, 3)))
    scored.sort(key=lambda x: -x[1])
    return (scored[0][0], scored[0][1], scored[:4]) if scored else (None, 0.0, [])


def _value_fit(field: str, values: list) -> float:
    kind = FIELDS[field][1]
    vals = [v for v in values if not is_blank(v)]
    if not vals:
        return 0.5
    n = len(vals)
    if kind == "money":
        return sum(1 for v in vals if parse_amount(v)[0] is not None and _value_kind(v) != "date") / n
    if kind == "date":
        return sum(1 for v in vals if parse_date(v)[0] is not None) / n
    if kind == "currency":
        return sum(1 for v in vals if parse_currency(v)) / n
    if kind == "qualification":
        return sum(1 for v in vals if parse_qualification(v)) / n
    if kind == "confidence":
        return sum(1 for v in vals if parse_confidence(v) is not None) / n
    if kind == "id":
        ok = sum(1 for v in vals if extract_crm_id(v))
        uniq = len({str(v) for v in vals}) / n
        return (ok / n) * 0.7 + min(uniq * 2, 1) * 0.3
    # text
    return sum(1 for v in vals if _value_kind(v) == "text") / n


def detect_header(grid: Grid, scan: int = 30) -> tuple[list[int], int]:
    """Return (header_row_indices, data_start_row) 0-based. Supports a group row above the header (multi-row)."""
    rows = grid.rows
    best_i, best_s = 0, -1.0
    for i in range(min(scan, len(rows))):
        s = _row_header_score(rows[i], rows[i + 1:i + 6])
        if s > best_s + 1e-9:
            best_i, best_s = i, s
    header_rows = [best_i]
    if best_i > 0:
        above = rows[best_i - 1]
        non_blank = [c for c, v in enumerate(above) if not is_blank(v)]
        merged_above = any(r0 <= best_i - 1 <= r1 and c1 > c0 for (r0, c0, r1, c1) in grid.merged_ranges)
        if non_blank and (merged_above or len(non_blank) < len([v for v in rows[best_i] if not is_blank(v)]) / 2) \
                and all(isinstance(above[c], str) for c in non_blank):
            header_rows = [best_i - 1, best_i]
    return header_rows, best_i + 1


def header_labels(grid: Grid, header_rows: list[int]) -> list[str]:
    labels = []
    for c in range(grid.n_cols):
        parts = []
        for r in header_rows:
            row = grid.rows[r]
            v = row[c] if c < len(row) else None
            if not is_blank(v):
                sv = str(v).strip()
                if not parts or parts[-1] != sv:
                    parts.append(sv)
        labels.append(" / ".join(parts) if parts else f"Column {c + 1}")
    return labels


def classify_columns(grid: Grid, header_rows: list[int], data_start: int, sample: int = 200) -> list[ColumnProfile]:
    labels = header_labels(grid, header_rows)
    data = grid.rows[data_start:data_start + sample]
    proposals = []
    for c, label in enumerate(labels):
        values = [r[c] if c < len(r) else None for r in data]
        kinds = Counter(_value_kind(v) for v in values)
        h = norm_text(label)
        # use the most specific header part first (last row of multi-row header), then the combined label
        last = norm_text(label.split(" / ")[-1])
        f1, s1, cands = _best_field(last)
        f2, s2, cands2 = _best_field(h)
        if s2 > s1:
            f1, s1, cands = f2, s2, cands2
        scored = []
        for f, hs in cands:
            fit = _value_fit(f, values)
            scored.append((f, round(hs * 0.65 + fit * 0.35, 3), hs, fit))
        scored.sort(key=lambda x: -x[1])
        field, conf, reason = None, 0.0, "no header synonym match"
        if scored and scored[0][1] >= 0.5:
            field, conf = scored[0][0], scored[0][1]
            reason = f"header '{label}' ~ {field} (header {scored[0][2]:.2f}, values {scored[0][3]:.2f})"
        proposals.append(ColumnProfile(
            index=c, header=label, field=field, confidence=conf, reason=reason, kind_stats=dict(kinds),
            scale=str(scale_from_text(label)) if scale_from_text(label) else None, currency_hint=currency_from_text(label),
            sample_values=[_jsonable(v) for v in values if not is_blank(v)][:5],
            candidates=[{"field": f, "score": s} for f, s, _, _ in scored],
        ))
    # resolve duplicates: each canonical field assigned to its best column only
    by_field: dict[str, ColumnProfile] = {}
    for p in sorted(proposals, key=lambda p: -p.confidence):
        if not p.field:
            continue
        if p.field in by_field:
            alt = next((cand for cand in p.candidates if cand["field"] not in by_field and cand["score"] >= 0.5), None)
            if alt:
                p.field, p.confidence = alt["field"], alt["score"]
                p.reason += f"; reassigned to {alt['field']} (primary taken)"
                by_field[p.field] = p
            else:
                p.reason += f"; unassigned ({p.field} already mapped to column '{by_field[p.field].header}')"
                p.field, p.confidence = None, 0.0
        else:
            by_field[p.field] = p
    return proposals


def infer_role(fields: set[str]) -> tuple[str, float]:
    best, score = "ignore", 0.0
    for role, (required_any, supporting) in ROLE_SIGNATURES.items():
        if fields & required_any:
            s = 0.6 + 0.1 * len(fields & supporting)
            if role == "business_units" and len(fields) > 3:
                s = 0.3
            if s > score:
                best, score = role, min(s, 1.0)
    return best, round(score, 2)


def profile_grid(grid: Grid) -> dict:
    if grid.n_rows == 0 or grid.n_cols == 0:
        return {"sheet_name": grid.name, "sheet_role": "ignore", "role_confidence": 1.0, "reason": "empty sheet",
                "header_rows": [], "data_start_row": 0, "columns": [], "row_count": 0}
    header_rows, data_start = detect_header(grid)
    cols = classify_columns(grid, header_rows, data_start)
    fields = {c.field for c in cols if c.field}
    role, rconf = infer_role(fields)
    data_rows = [r for r in grid.rows[data_start:] if any(not is_blank(v) for v in r)]
    summary_rows = sum(1 for r in data_rows if any(isinstance(v, str) and SUMMARY_ROW_RX.match(v) for v in r[:4]))
    return {
        "sheet_name": grid.name,
        "hidden": grid.hidden,
        "sheet_role": role,
        "role_confidence": rconf,
        "header_rows": [h + 1 for h in header_rows],  # 1-based for humans
        "data_start_row": data_start + 1,
        "row_count": len(data_rows),
        "summary_rows_detected": summary_rows,
        "merged_ranges": len(grid.merged_ranges),
        "formula_cells": len(grid.formula_cells),
        "formulas_without_cached_values": len(grid.formulas_without_cache),
        "columns": [c.__dict__ for c in cols],
    }


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (int, float, str)) or v is None:
        return v
    return str(v)


def profile_workbook(grids: list[Grid]) -> dict:
    sheets = [profile_grid(g) for g in grids]
    # cross-sheet relationships: shared id columns between sheets
    rels = []
    id_values: dict[str, set] = {}
    for g, sp in zip(grids, sheets):
        idcol = next((c for c in sp["columns"] if c["field"] == "crm_id"), None)
        if idcol:
            start = sp["data_start_row"] - 1
            id_values[g.name] = {extract_crm_id(r[idcol["index"]]) for r in g.rows[start:] if idcol["index"] < len(r)} - {None}
    names = list(id_values)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = id_values[names[i]], id_values[names[j]]
            if a and b:
                overlap = len(a & b) / min(len(a), len(b))
                if overlap > 0.2:
                    rels.append({"from": names[i], "to": names[j], "key": "crm_id", "overlap": round(overlap, 3)})
    return {"sheets": sheets, "relationships": rels}
