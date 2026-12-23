"""Clickable Data Studio sample files. Every sample is SYNTHETIC and labelled as such.

These are not Humana CRM records and must never be treated as the 27-Nov-2026 QP Dashboard.
"""
from __future__ import annotations

import csv
import io
from datetime import date

import openpyxl

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv"

CRM_ROWS = [
    ["SAMPLE-1001", "Claims operations modernization", "Claims & PI", "Business Process Services", 8500000, "USD", "Proposal", "Qualified", date(2027, 3, 31), "Sample Owner A", "High", date(2026, 11, 27)],
    ["SAMPLE-1002", "Member contact centre AI", "Member experience", "Business Process Services", 4200000, "USD", "Discovery", "Unqualified", date(2027, 6, 30), "Sample Owner B", "High", date(2026, 11, 27)],
    ["SAMPLE-1003", "Stars analytics platform", "Stars & quality", "AI and Data", 3100000, "USD", "Qualifying", "Unqualified", date(2027, 4, 15), "Sample Owner C", "Medium", date(2026, 11, 27)],
    ["SAMPLE-1004", "Pharmacy data platform", "Pharmacy", "Cloud Transformation", 2700000, "USD", "Qualified", "Qualified", date(2027, 1, 20), "Sample Owner D", "High", date(2026, 11, 27)],
    ["SAMPLE-1005", "Enterprise IT workplace refresh", "Enterprise IT", "Infrastructure Services", 1900000, "USD", "Prospect", "Unqualified", date(2027, 9, 30), "Sample Owner E", "High", date(2026, 11, 27)],
    ["SAMPLE-1006", "MA member acquisition analytics", "MA Individual", "AI and Data", 3600000, "USD", "Proposal", "Qualified", date(2027, 2, 28), "Sample Owner F", "High", date(2026, 11, 27)],
]
CRM_HEADERS = ["Opportunity ID", "Opportunity Name", "Customer BU", "Service Practice", "TCV", "Currency", "Sales Stage",
               "Qualified/Unqualified", "Expected Close Date", "Opportunity Owner", "Mapping Confidence", "Snapshot Date"]

REVENUE_ROWS = [
    ["Claims & PI", "Business Process Services", 1200000, "FY2026", "USD"],
    ["Enterprise IT", "Infrastructure Services", 800000, "FY2026", "USD"],
    ["Pharmacy", "Cloud Transformation", 450000, "FY2026", "USD"],
]
REVENUE_HEADERS = ["Business Unit", "Service Practice", "TCS Revenue", "Period", "Currency"]

ENGAGEMENT_ROWS = [
    ["Claims run support", "Claims & PI", "Business Process Services", date(2025, 4, 1), date(2027, 3, 31), 2400000],
    ["IT service desk", "Enterprise IT", "Infrastructure Services", date(2024, 7, 1), date(2026, 6, 30), 1100000],
]
ENGAGEMENT_HEADERS = ["Engagement Name", "Business Unit", "Service Practice", "Start Date", "End Date", "TCV"]


def _xlsx(sheets: list[tuple[str, list[list]]]) -> bytes:
    wb = openpyxl.Workbook()
    first = True
    for title, rows in sheets:
        ws = wb.active if first else wb.create_sheet(title)
        ws.title = title
        first = False
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(headers: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for row in rows:
        w.writerow([v.isoformat() if isinstance(v, date) else v for v in row])
    return buf.getvalue().encode()


def _crm_xlsx() -> bytes:
    readme = [
        ["SYNTHETIC SAMPLE — not Humana CRM and not the 27-Nov-2026 QP Dashboard."],
        ["Use this file to try Data Studio upload, mapping, preview and commit."],
        ["Do not treat committed sample totals as real account pipeline."],
    ]
    return _xlsx([("README", readme), ("Opportunities", [CRM_HEADERS, *CRM_ROWS])])


SAMPLES: dict[str, dict] = {
    "crm_xlsx": {
        "id": "crm_xlsx", "filename": "synthetic_crm_sample.xlsx", "content_type": XLSX,
        "source_system": "crm", "title": "CRM opportunities workbook",
        "detail": "Six synthetic opportunities across payer BUs. Qualified and unqualified mixed.",
        "builder": _crm_xlsx,
    },
    "crm_csv": {
        "id": "crm_csv", "filename": "synthetic_crm_sample.csv", "content_type": CSV,
        "source_system": "crm", "title": "CRM opportunities CSV",
        "detail": "Same synthetic CRM rows as the workbook, in CSV form.",
        "builder": lambda: _csv(CRM_HEADERS, CRM_ROWS),
    },
    "revenue_xlsx": {
        "id": "revenue_xlsx", "filename": "synthetic_revenue_sample.xlsx", "content_type": XLSX,
        "source_system": "revenue", "title": "TCS revenue workbook",
        "detail": "Three synthetic recognized-revenue rows by BU and practice.",
        "builder": lambda: _xlsx([("Revenue", [REVENUE_HEADERS, *REVENUE_ROWS])]),
    },
    "engagements_xlsx": {
        "id": "engagements_xlsx", "filename": "synthetic_engagements_sample.xlsx", "content_type": XLSX,
        "source_system": "engagements", "title": "Engagements workbook",
        "detail": "Two synthetic active engagements for presence coverage.",
        "builder": lambda: _xlsx([("Engagements", [ENGAGEMENT_HEADERS, *ENGAGEMENT_ROWS])]),
    },
}


def list_samples() -> list[dict]:
    return [{k: v for k, v in s.items() if k != "builder"} | {"classification": "synthetic"} for s in SAMPLES.values()]


def get_sample(sample_id: str) -> tuple[dict, bytes]:
    sample = SAMPLES.get(sample_id)
    if not sample:
        raise KeyError(sample_id)
    return sample, sample["builder"]()
