import io
from conftest import DOCX, GOOD_CARD, docx_bytes, get_request, pay_translation, register, upload, verified_advocate


def completed_paid_request(client, C):
    rid = upload(client, C).json()["request"]["id"]; get_request(client, C, rid)
    assert pay_translation(client, C, rid).status_code == 200
    return rid


def order(client, C, rid, kind):
    return client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, "certification_type": kind, **GOOD_CARD})


def test_certification_marketplace_end_to_end(client, fake_ai):
    C, _ = register(client, "customer")
    rid = completed_paid_request(client, C)
    r = order(client, C, rid, "court_certified"); assert r.status_code == 200
    assert r.json()["payment"]["amount"] == 799 and r.json()["certification_id"]
    assert order(client, C, rid, "court_certified").status_code == 409            # already ordered
    assert order(client, C, rid, "certified").status_code == 200                   # a different type is fine
    assert client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, **GOOD_CARD}).status_code == 422

    # advocates: locked until KYC; then they see anonymous open jobs
    NEW, _ = register(client, "advocate")
    assert client.get("/api/advocate/jobs", headers=NEW).status_code == 403
    A1, _ = verified_advocate(client); A2, _ = verified_advocate(client)
    jobs = client.get("/api/advocate/jobs", headers=A1).json()["jobs"]
    assert {j["type"] for j in jobs} >= {"court_certified", "certified"}
    only = client.get("/api/advocate/jobs?type=court_certified", headers=A1).json()["jobs"]
    assert only and all(j["type"] == "court_certified" for j in only) and "original_filename" not in only[0]
    assert client.get("/api/advocate/jobs?type=bogus", headers=A1).status_code == 422
    job = next(j for j in only if j["payout"] == 559)                               # 70 % of 799

    # first advocate wins the job, second gets a clear conflict; only the winner can see the files
    assert client.post(f"/api/advocate/jobs/{job['id']}/accept", headers=A1).status_code == 200
    assert client.post(f"/api/advocate/jobs/{job['id']}/accept", headers=A2).status_code == 409
    assert client.get(f"/api/advocate/jobs/{job['id']}/original", headers=A2).status_code == 404
    assert client.get(f"/api/advocate/jobs/{job['id']}/original", headers=A1).status_code == 200
    assert client.get(f"/api/advocate/jobs/{job['id']}/draft", headers=A1).content[:2] == b"PK"
    mine = client.get("/api/advocate/jobs?scope=mine", headers=A1).json()["jobs"][0]
    assert mine["original_filename"] == "a.docx" and mine["customer_ref"].startswith("Customer #")

    bad = client.post(f"/api/advocate/jobs/{job['id']}/complete", headers=A1, files={"certified_file": ("x.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
    assert bad.status_code == 400
    ok = client.post(f"/api/advocate/jobs/{job['id']}/complete", headers=A1, data={"notes": "Checked against original."},
                     files={"certified_file": ("certified.docx", io.BytesIO(docx_bytes()), DOCX)})
    assert ok.status_code == 200 and "559" in ok.json()["message"]
    assert client.post(f"/api/advocate/jobs/{job['id']}/complete", headers=A1, files={"certified_file": ("c.docx", io.BytesIO(docx_bytes()), DOCX)}).status_code == 409

    e = client.get("/api/advocate/earnings", headers=A1).json()
    assert e["total"] == 559 and e["this_month"] == 559 and e["jobs_completed"] == 1 and e["ledger"][0]["fee"] == 240
    assert e["series"][-1]["amount"] == 559 and len(e["series"]) == 6
    assert client.get("/api/advocate/earnings", headers=A2).json()["total"] == 0

    certs = client.get("/api/customer/certifications", headers=C).json()["certifications"]
    done = next(c for c in certs if c["status"] == "completed")
    assert done["label"] == "Court-Certified Translation" and done["has_file"] and done["advocate_name"] and done["notes"] == "Checked against original."
    dl = client.get(f"/api/customer/certifications/{done['id']}/file", headers=C); assert dl.status_code == 200 and dl.content[:2] == b"PK"
    other, _ = register(client, "customer")
    assert client.get(f"/api/customer/certifications/{done['id']}/file", headers=other).status_code == 404
    s = client.get("/api/customer/summary", headers=C).json()
    assert s["total_spent"] == 39 + 799 + 399 and s["certifications_done"] == 1 and s["certifications_active"] == 1


def test_cannot_certify_unfinished_document(client):
    C, _ = register(client, "customer")
    rid = upload(client, C, b"Some words here.", "a.txt", "text/plain").json()["request"]["id"]   # no AI key -> not_configured
    r = client.post("/api/customer/payments/checkout", headers=C, json={"kind": "certification", "request_id": rid, "certification_type": "certified", **GOOD_CARD})
    assert r.status_code == 409


def test_other_features_locked_until_verified(client):
    NEW, _ = register(client, "advocate")
    for path in ("/api/advocate/cases", "/api/advocate/leads", "/api/advocate/drafts", "/api/advocate/jobs"):
        assert client.get(path, headers=NEW).status_code == 403, path
    V, _ = verified_advocate(client)
    for path in ("/api/advocate/cases", "/api/advocate/leads", "/api/advocate/drafts", "/api/advocate/jobs"):
        assert client.get(path, headers=V).status_code == 200, path
    r = client.post("/api/advocate/cases", headers=V, json={"case_name": "Alpha v Beta"}); cid = r.json()["case"]["id"]
    assert client.post(f"/api/advocate/cases/{cid}/seal", headers=V).json()["case"]["sealed"] is True
    lid = client.get("/api/advocate/leads", headers=V).json()["leads"][0]["id"]
    assert client.post(f"/api/advocate/leads/{lid}/unlock", headers=V).json()["tokens"] == 4
    assert client.post(f"/api/advocate/leads/{lid}/unlock", headers=V).json()["message"] == "Already unlocked"
    assert client.post("/api/advocate/drafts", headers=V, json={"instrument_type": "NDA", "context": "facts"}).status_code == 201
