"""Phase 2: data intelligence - ingestion, workbook understanding, reconciliation, snapshots, idempotency, rollback."""
import io
import zipfile
from datetime import date
from decimal import Decimal

import openpyxl
import pytest

from synthetic import OPP_PRACTICE_ROWS, build_crm_workbook, build_csv

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def upload(client, h, aid, data, name="synthetic_crm.xlsx", snapshot="2026-11-27", source="crm"):
    files = {"file": (name, data, XLSX if name.endswith("xlsx") else "text/csv")}
    form = {"source_system": source}
    if snapshot:
        form["snapshot_date"] = snapshot
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files=files, data=form, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def commit(client, h, aid, job_id, **params):
    return client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job_id}/commit", params=params, headers=h)


def full_import(client, h, aid, data=None, **kw):
    job = upload(client, h, aid, data or build_crm_workbook(), **kw)
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/preview", headers=h)
    assert r.status_code == 200, r.text
    r = commit(client, h, aid, job["id"])
    assert r.status_code == 200, r.text
    return job, r.json()


def summary(client, h, aid, **params):
    r = client.get(f"/api/v1/accounts/{aid}/pipeline/summary", params=params, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------------------------------------------
def test_profile_detects_roles_headers_and_fields(client, admin, account):
    job = upload(client, admin, account["id"], build_crm_workbook())
    sheets = {s["sheet_name"]: s for s in job["profile"]["sheets"]}
    assert sheets["README"]["sheet_role"] == "ignore"
    opp = sheets["Opp x Practice"]
    assert opp["sheet_role"] == "crm_opportunities"
    assert opp["header_rows"] == [3, 4]  # merged group row + header row
    fields = {c["header"].split(" / ")[-1]: c["field"] for c in opp["columns"]}
    assert fields["Opportunity ID"] == "crm_id"
    assert fields["TCV (USD M)"] == "tcv"
    assert fields["Practice Value (USD M)"] == "practice_amount"
    assert fields["Qualified/Unqualified"] == "qualification"
    assert fields["Mapping Confidence"] == "bu_mapping_confidence"
    tcv = next(c for c in opp["columns"] if c["field"] == "tcv")
    assert tcv["scale"] == "1000000" and tcv["currency_hint"] == "USD"
    assert opp["formula_cells"] >= 1 and opp["summary_rows_detected"] == 1
    assert sheets["BU Reference"]["sheet_role"] == "business_units"


def test_commit_reconciles_without_double_counting(client, admin, account):
    aid = account["id"]
    _, res = full_import(client, admin, aid)
    assert res["opportunities_created"] == 6  # 5 CRM ids + 1 synthesized
    assert res["quarantined"] == 1            # Grand Total row
    s = summary(client, admin, aid)
    # qualified: OPP-1001 12M (mapped to 2 practices, counted once) + OPP-1003 3M
    assert s["qualified"]["amount_by_currency"] == {"USD": "15000000.00"}
    assert s["qualified"]["opportunity_count"] == 2
    # unqualified: 5.5M + 2.25M + 1M; OPP-1005 (amount 'TBD') excluded as missing, not zero
    assert s["unqualified"]["amount_by_currency"] == {"USD": "8750000.00"}
    assert s["unqualified"]["excluded"] == {"amount_missing": 1}
    assert s["combined_reported"]["amount_by_currency"] == {"USD": "23750000.00"}
    assert s["opportunity_practice_records"] == 8  # OPP-1004 duplicate row not double-inserted
    assert s["low_confidence_bu_mappings"] == 2    # Low (0.3) and Medium (0.6) < 0.7 threshold
    # practice view: allocations additive, full amounts attributed are flagged non-additive
    bp = client.get(f"/api/v1/accounts/{aid}/pipeline/by/practice", headers=admin).json()
    rows = {r["label"]: r for r in bp["rows"]}
    assert rows["Business Process Services"]["allocated_amounts"] == {"qualified|USD": "8000000.00"}
    assert rows["AI and Data"]["allocated_amounts"] == {"qualified|USD": "4000000.00"}
    assert rows["Business Process Services"]["unallocated_full_amount_attributed"]["additive"] is False
    alloc_total = sum(Decimal(v) for r in bp["rows"] for v in r["allocated_amounts"].values())
    assert alloc_total == Decimal("12000000.00")  # equals the opportunity amount, not 2x
    # BU view sums to the same distinct totals
    bb = client.get(f"/api/v1/accounts/{aid}/pipeline/by/business_unit", headers=admin).json()
    q_total = sum(Decimal(r["qualified"]["amount_by_currency"].get("USD", "0")) for r in bb["rows"])
    assert q_total == Decimal("15000000.00")


def test_issues_review_queue_and_lineage(client, admin, account):
    aid = account["id"]
    job, _ = full_import(client, admin, aid)
    issues = client.get(f"/api/v1/accounts/{aid}/ingestion/issues", params={"status": "open"}, headers=admin).json()["items"]
    types = {i["issue_type"] for i in issues}
    assert {"duplicate_row", "unresolved_crm_id", "unparseable_amount", "low_confidence_bu_mapping", "missing_amount"} <= types
    review = client.get(f"/api/v1/accounts/{aid}/ingestion/issues", params={"review_only": True}, headers=admin).json()["items"]
    assert any(i["issue_type"] == "unresolved_crm_id" for i in review)
    q = client.get(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/quarantine", headers=admin).json()
    assert q[0]["reasons"] == ["summary/total row (report artifact)"]
    opps = client.get(f"/api/v1/accounts/{aid}/pipeline/opportunities", headers=admin).json()["items"]
    o = next(o for o in opps if o["crm_id"] == "OPP-1001")
    assert o["lineage"][0]["sheet"] == "Opp x Practice" and o["lineage"][0]["row"] == 5
    assert {p["allocation_method"] for p in o["practices"]} == {"explicit"}
    syn = next(o for o in opps if o["id_resolution"] == "synthesized")
    assert syn["crm_id"].startswith("SYN-")


def test_resolve_low_confidence_mapping_learns_alias(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    bus = {b["name"]: b["id"] for b in client.get(f"/api/v1/accounts/{aid}/business-units", headers=admin).json()}
    item = next(i for i in client.get(f"/api/v1/accounts/{aid}/ingestion/issues", params={"issue_type": "low_confidence_bu_mapping"},
                                       headers=admin).json()["items"] if "Pharmacy" in i["message"])
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/issues/{item['id']}/resolve",
                    json={"action": "reassign_bu", "business_unit_id": bus["Medicare Advantage"], "comment": "verified with account lead"},
                    headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    ma = next(b for b in client.get(f"/api/v1/accounts/{aid}/business-units", headers=admin).json() if b["name"] == "Medicare Advantage")
    assert "Pharmacy Services" in ma["aliases"]


def test_repeated_upload_is_idempotent(client, admin, account):
    aid = account["id"]
    data = build_crm_workbook()  # identical bytes (openpyxl embeds timestamps, so build once)
    full_import(client, admin, aid, data=data)
    before = summary(client, admin, aid)
    job2 = upload(client, admin, aid, data)
    r = commit(client, admin, aid, job2["id"])
    assert r.status_code == 200 and r.json()["idempotent_replay"] is True
    after = summary(client, admin, aid)
    assert before["qualified"] == after["qualified"] and before["opportunity_practice_records"] == after["opportunity_practice_records"]
    # committing the same job again is also a replay, never a second import
    r = commit(client, admin, aid, job2["id"])
    assert r.status_code == 200 and r.json()["idempotent_replay"] is True
    assert summary(client, admin, aid)["opportunity_practice_records"] == before["opportunity_practice_records"]


def test_rollback_restores_previous_state(client, admin, account, db):
    from app.models import BusinessUnit, CrmOpportunity
    aid = account["id"]
    job, _ = full_import(client, admin, aid)
    assert db.query(CrmOpportunity).filter_by(account_id=aid).count() == 6
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/rollback", headers=admin)
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.query(CrmOpportunity).filter_by(account_id=aid).count() == 0
    assert db.query(BusinessUnit).filter_by(account_id=aid).count() == 0
    s = summary(client, admin, aid)
    assert s["has_data"] is False and s["qualified"]["amount_by_currency"] == {}
    assert client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/rollback", headers=admin).status_code == 409


def test_crm_refresh_preserves_history_and_reports_movement(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid, snapshot="2026-11-27")
    rows2 = [list(r) for r in OPP_PRACTICE_ROWS if r[0] != "OPP-1004"]  # OPP-1004 dropped from CRM
    for r in rows2:
        if r[0] == "OPP-1002":
            r[6], r[7] = "Qualified", "Qualified"  # converted
    rows2.append(("OPP-1006", "Provider data platform", "Provider Network", "AI & Data", 4.0, None, "Prospect", "Unqualified",
                  date(2027, 8, 1), "Owner G", "High"))
    full_import(client, admin, aid, data=build_crm_workbook(rows2), snapshot="2026-12-11")
    latest = summary(client, admin, aid)
    assert latest["scope"][0]["snapshot_date"] == "2026-12-11"
    assert latest["qualified"]["amount_by_currency"] == {"USD": "20500000.00"}  # 12 + 3 + 5.5
    old = summary(client, admin, aid, as_of="2026-11-30")
    assert old["qualified"]["amount_by_currency"] == {"USD": "15000000.00"}  # history intact
    mv = client.get(f"/api/v1/accounts/{aid}/pipeline/movement", params={"from_date": "2026-11-27", "to_date": "2026-12-11"},
                    headers=admin).json()
    assert mv["counts"]["removed"] == 1 and mv["counts"]["new"] == 1 and mv["counts"]["qualified"] == 1
    assert mv["delta"]["qualified"]["USD"] == "5500000.00"
    snaps = client.get(f"/api/v1/accounts/{aid}/pipeline/snapshots", headers=admin).json()
    assert [s["snapshot_date"] for s in snaps] == ["2026-12-11", "2026-11-27"]


def test_same_snapshot_requires_explicit_replacement(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    rows2 = [list(r) for r in OPP_PRACTICE_ROWS]
    rows2[4][4] = 4.0  # OPP-1003 amount changed
    job = upload(client, admin, aid, build_crm_workbook(rows2))
    r = commit(client, admin, aid, job["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "snapshot_exists"
    r = commit(client, admin, aid, job["id"], replace_existing=True)
    assert r.status_code == 200
    assert summary(client, admin, aid)["qualified"]["amount_by_currency"] == {"USD": "16000000.00"}


def test_conflicting_opportunity_amounts_not_summed_and_fixable_by_remap(client, admin, account):
    aid = account["id"]
    data = build_csv([
        ["Opp #", "Deal Name", "Business Unit", "Practice", "Deal Value", "Currency", "Stage"],
        ["X-100", "Analytics", "Claims", "AI & Data", "3,000,000", "USD", "Qualified"],
        ["X-100", "Analytics", "Claims", "Cloud", "1,000,000", "USD", "Qualified"],
    ])
    job = upload(client, admin, aid, data, name="unseen_layout.csv", snapshot="2026-10-01")
    cols = {c["header"]: c for c in job["profile"]["sheets"][0]["columns"]}
    assert cols["Opp #"]["field"] == "crm_id" and cols["Deal Value"]["field"] == "amount"
    prev = client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/preview", headers=admin).json()
    assert prev["opportunities"][0]["amount_status"] == "conflicting"
    assert "conflicting_amount" in prev["summary"]["issues_by_type"]
    # user correction: the column is actually a practice-level allocation
    sheet = job["profile"]["sheets"][0]["sheet_name"]
    r = client.put(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/mappings/{sheet}",
                   json={"columns": [{"index": cols["Deal Value"]["index"], "field": "practice_amount"}]}, headers=admin)
    assert r.status_code == 200, r.text
    prev = client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/preview", headers=admin).json()
    o = prev["opportunities"][0]
    assert o["amount_status"] == "actual" and Decimal(o["amount"]) == Decimal("4000000.00")
    assert commit(client, admin, aid, job["id"]).status_code == 200
    assert summary(client, admin, aid)["qualified"]["amount_by_currency"] == {"USD": "4000000.00"}


def test_multi_currency_not_aggregated_without_fx(client, admin, account, db):
    from app.models import FxRate
    aid = account["id"]
    data = build_csv([
        ["Opportunity ID", "Opportunity Name", "BU", "Amount", "Currency", "Qualification"],
        ["E-1", "EU program", "Europe Ops", "1000", "EUR", "Qualified"],
        ["U-1", "US program", "US Ops", "500", "USD", "Qualified"],
    ])
    job = upload(client, admin, aid, data, name="fx.csv", snapshot="2026-11-01")
    assert commit(client, admin, aid, job["id"]).status_code == 200
    s = summary(client, admin, aid)
    assert s["qualified"]["amount_by_currency"] == {"EUR": "1000.00", "USD": "500.00"}
    assert s["qualified"]["amount_in_reporting_currency"]["amount"] is None
    db.add(FxRate(base_currency="EUR", quote_currency="USD", rate=Decimal("1.10"), rate_date=date(2026, 10, 31), source="synthetic-test-rate"))
    db.commit()
    s = summary(client, admin, aid)
    conv = s["qualified"]["amount_in_reporting_currency"]
    assert conv["amount"] == "1600.00" and conv["fx"][0]["source"] == "synthetic-test-rate"


def test_revenue_sheet_missing_values_quarantined_not_zero(client, admin, account):
    aid = account["id"]
    data = build_csv([
        ["Business Unit", "Practice", "Recognized Revenue", "Currency", "Fiscal Year"],
        ["Claims", "BPS", "1,200,000", "USD", "FY2026"],
        ["Pharmacy", "Cloud", "", "USD", "FY2026"],
    ])
    job = upload(client, admin, aid, data, name="revenue.csv", snapshot=None)
    sheet = job["profile"]["sheets"][0]
    assert sheet["sheet_role"] == "revenue"
    r = commit(client, admin, aid, job["id"])
    assert r.status_code == 200, r.text
    assert r.json()["revenue_rows"] == 1 and r.json()["quarantined"] == 1


def test_unsafe_files_rejected(client, admin, account):
    aid = account["id"]
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("legacy.xls", ole, "application/vnd.ms-excel")}, headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsafe_file"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * 30_000_000)
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("bomb.xlsx", buf.getvalue(), XLSX)}, headers=admin)
    assert r.status_code == 422 and "zip bomb" in r.json()["error"]["message"]
    r = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("notes.pdf", b"%PDF-1.4 x", "application/pdf")}, headers=admin)
    assert r.status_code == 422


def test_prompt_injection_text_in_workbook_is_inert(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    s = summary(client, admin, aid)
    assert s["unqualified"]["opportunity_count"] == 4  # nothing was "marked qualified" by README text


def test_financial_access_and_segregation(client, admin, account, make_user, login, grant):
    aid = account["id"]
    full_import(client, admin, aid)
    u = make_user("nofin@synthetic.example.com")
    grant(aid, u.id, "read", financial=False)
    h = login("nofin@synthetic.example.com")
    assert client.get(f"/api/v1/accounts/{aid}/pipeline/summary", headers=h).status_code == 403
    assert client.get(f"/api/v1/accounts/{aid}/pipeline/export.csv", headers=h).status_code == 403
    other = make_user("other@synthetic.example.com")
    ho = login("other@synthetic.example.com")
    assert client.get(f"/api/v1/accounts/{aid}/pipeline/summary", headers=ho).status_code == 404
    assert client.get(f"/api/v1/accounts/{aid}/ingestion/jobs", headers=ho).status_code == 404


def test_reconcile_against_reference_baseline(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    lst = client.get(f"/api/v1/accounts/{aid}/pipeline/baselines", headers=admin).json()
    assert any(b["id"] == "humana_crm_2026-11-27" for b in lst)
    r = client.post(f"/api/v1/accounts/{aid}/pipeline/reconcile", json={"baseline_id": "humana_crm_2026-11-27"}, headers=admin).json()
    assert r["status"] == "discrepancies"  # synthetic data must NOT be forced to match the Humana baseline
    q = next(c for c in r["checks"] if c["metric"] == "qualified_pipeline")
    assert q["baseline"] == "308470000.00" and q["computed"] == "15000000.00"
    own = {"label": "synthetic", "currency": "USD", "amount_scale": 1000000,
           "metrics": {"qualified_pipeline": "15", "unqualified_pipeline": "8.75", "opportunity_practice_records": 8, "low_confidence_bu_mappings": 2}}
    r = client.post(f"/api/v1/accounts/{aid}/pipeline/reconcile", json={"baseline": own}, headers=admin).json()
    assert r["status"] == "reconciled", r["checks"]


def test_export_csv_includes_lineage(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    r = client.get(f"/api/v1/accounts/{aid}/pipeline/export.csv", headers=admin)
    assert r.status_code == 200 and "Opp x Practice!5" in r.text
    assert r.text.count("OPP-1001") == 2


def test_matrix_row_totals_are_distinct(client, admin, account):
    aid = account["id"]
    full_import(client, admin, aid)
    m = client.get(f"/api/v1/accounts/{aid}/pipeline/matrix", headers=admin).json()
    cells_sum = sum(Decimal(c["qualified"]["amount_by_currency"].get("USD", "0")) for c in m["cells"])
    rows_sum = sum(Decimal(r["qualified"]["amount_by_currency"].get("USD", "0")) for r in m["row_totals"].values())
    assert cells_sum == Decimal("27000000.00")  # OPP-1001 appears in 2 cells (non-additive)
    assert rows_sum == Decimal("15000000.00")   # distinct row totals


@pytest.mark.parametrize("raw,expected", [("$1.2M", "1200000.00"), ("USD 3.4 mn", "3400000.00"), ("(1,000)", "-1000.00"),
                                          ("1.234.567,89", "1234567.89"), ("2.5", "2.50")])
def test_amount_parsing(raw, expected):
    from app.ingestion.normalize import parse_amount
    assert str(parse_amount(raw)[0]) == expected


def test_date_and_stage_normalization():
    from app.ingestion.normalize import parse_date, parse_qualification
    assert parse_date(46000)[0] == date(2025, 12, 9)
    assert parse_date("Q2 FY27")[0] == date(2027, 6, 1)
    assert parse_qualification("Not Qualified") == "unqualified"
    assert parse_qualification("Qualified") == "qualified"
