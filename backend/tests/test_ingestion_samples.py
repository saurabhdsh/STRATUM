"""Data Studio synthetic sample files are labelled, downloadable and ingestible."""


def test_samples_listed_and_downloadable(client, admin):
    r = client.get("/api/v1/ingestion/samples", headers=admin)
    assert r.status_code == 200, r.text
    ids = {s["id"] for s in r.json()}
    assert ids == {"crm_xlsx", "crm_csv", "revenue_xlsx", "engagements_xlsx"}
    assert all(s["classification"] == "synthetic" for s in r.json())
    dl = client.get("/api/v1/ingestion/samples/crm_xlsx", headers=admin)
    assert dl.status_code == 200
    assert dl.content[:2] == b"PK"
    assert "synthetic_crm_sample.xlsx" in dl.headers["content-disposition"]
    missing = client.get("/api/v1/ingestion/samples/not_a_sample", headers=admin)
    assert missing.status_code == 404


def test_sample_crm_uploads_and_profiles(client, admin, account):
    sample = client.get("/api/v1/ingestion/samples/crm_xlsx", headers=admin)
    r = client.post(f"/api/v1/accounts/{account['id']}/ingestion/uploads", headers=admin,
                    files={"file": ("synthetic_crm_sample.xlsx", sample.content,
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    data={"source_system": "crm"})
    assert r.status_code == 201, r.text
    sheets = {s["sheet_name"]: s for s in r.json()["profile"]["sheets"]}
    assert sheets["Opportunities"]["sheet_role"] == "crm_opportunities"


def test_one_click_sample_upload_profiles_without_committing(client, admin, account):
    r = client.post(f"/api/v1/accounts/{account['id']}/ingestion/samples/crm_csv", headers=admin)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["filename"] == "synthetic_crm_sample.csv"
    assert job["status"] == "profiled"
    jobs = client.get(f"/api/v1/accounts/{account['id']}/ingestion/jobs", headers=admin).json()
    assert any(j["id"] == job["id"] and j["status"] != "committed" for j in jobs)
    preview = client.post(f"/api/v1/accounts/{account['id']}/ingestion/jobs/{job['id']}/preview", headers=admin)
    assert preview.status_code == 200, preview.text
    stored = client.get(f"/api/v1/accounts/{account['id']}/ingestion/jobs/{job['id']}", headers=admin).json()
    assert stored["preview"]["summary"]["stats"]["opportunities"] == 6
    assert "missing_currency" not in (stored["preview"]["summary"].get("issues_by_type") or {})
    commit = client.post(f"/api/v1/accounts/{account['id']}/ingestion/jobs/{job['id']}/commit", headers=admin)
    assert commit.status_code == 200, commit.text
    summary = client.get(f"/api/v1/accounts/{account['id']}/pipeline/summary", headers=admin).json()
    assert summary["opportunity_count"] == 6
    assert summary["qualified"]["opportunity_count"] == 3
    assert summary["unqualified"]["opportunity_count"] == 3


def test_revenue_and_engagement_samples_profile(client, admin, account):
    for sample_id, role in (("revenue_xlsx", "revenue"), ("engagements_xlsx", "engagements")):
        r = client.post(f"/api/v1/accounts/{account['id']}/ingestion/samples/{sample_id}", headers=admin)
        assert r.status_code == 201, r.text
        sheets = r.json()["profile"]["sheets"]
        assert any(s["sheet_role"] == role for s in sheets), sheets


def test_samples_require_ingest_permission(client, make_user, login):
    make_user("viewer2@synthetic.example.com", "viewer")
    h = login("viewer2@synthetic.example.com")
    # viewers have export but not ingest
    assert client.get("/api/v1/ingestion/samples", headers=h).status_code == 403
    assert client.get("/api/v1/ingestion/samples/crm_xlsx", headers=h).status_code == 403
