import os
import pytest
from helpers import report_payload


def test_generate_stores_the_pdf_once_in_the_database_only(client, admin_h, world, db, tmp_path, monkeypatch):
    from models.pg_models import Report
    monkeypatch.chdir(tmp_path)
    r = client.post("/report/generate", headers=admin_h, json=report_payload(world.acme))
    assert r.status_code == 200
    row = db.query(Report).one()
    assert row.pdf_base64 == r.json()["pdf_base64"]
    assert row.pdf_path is None and row.pdf_filename.endswith(".pdf") and row.status == "generated"
    assert os.listdir(tmp_path) == []  # nothing written to disk


def test_pdf_endpoint_serves_a_real_pdf(client, admin_h, world):
    client.post("/report/generate", headers=admin_h, json=report_payload(world.acme))
    r = client.get("/report/1/pdf", headers=admin_h)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_missing_report_is_404(client, admin_h):
    assert client.get("/report/999/pdf", headers=admin_h).status_code == 404
    assert client.delete("/report/999", headers=admin_h).status_code == 404


def test_list_responses_never_carry_the_pdf(client, admin_h, world):
    client.post("/report/generate", headers=admin_h, json=report_payload(world.acme))
    sid = world.acme.students[0]
    listings = [
        client.get("/report/filter", headers=admin_h).json()["reports"],
        client.get("/report/all", headers=admin_h).json(),
        client.get(f"/report/student/{sid}", headers=admin_h).json(),
    ]
    for rows in listings:
        assert len(rows) == 1
        assert "pdf_base64" not in rows[0] and "pdf_path" not in rows[0]
        assert rows[0]["has_pdf"] is True and rows[0]["pdf_filename"]


def test_unknown_subject_or_phase_is_a_clear_400(client, admin_h, world):
    r = client.post("/report/generate", headers=admin_h, json=report_payload(world.acme, subject_name="underwater basket weaving"))
    assert r.status_code == 400 and "No rubric" in r.text
    r = client.post("/report/generate", headers=admin_h, json=report_payload(world.acme, selected_phases=["Phase 9"]))
    assert r.status_code == 400 and "Phase 9" in r.text


def test_nothing_is_saved_when_generation_fails(client, admin_h, world, db):
    from models.pg_models import Report
    client.post("/report/generate", headers=admin_h, json=report_payload(world.acme, selected_phases=["Phase 9"]))
    assert db.query(Report).count() == 0


class TestDrafts:
    def test_draft_has_no_pdf_until_generated(self, client, admin_h, world, db):
        from models.pg_models import Report
        did = client.post("/report/save-draft", headers=admin_h, json=report_payload(world.acme)).json()["id"]
        d = db.query(Report).get(did)
        assert d.status == "draft" and d.pdf_base64 is None and d.pdf_filename is None
        assert client.get(f"/report/{did}/pdf", headers=admin_h).status_code == 404

        r = client.post(f"/report/generate-from-draft/{did}", headers=admin_h)
        assert r.status_code == 200 and r.json()["pdf_base64"].startswith("JVBER")
        db.expire_all()
        d = db.query(Report).get(did)
        assert d.status == "generated" and d.pdf_base64 and d.pdf_filename
        assert client.get(f"/report/{did}/pdf", headers=admin_h).content.startswith(b"%PDF")

    def test_generate_from_an_already_generated_report_is_404(self, client, admin_h, world):
        did = client.post("/report/save-draft", headers=admin_h, json=report_payload(world.acme)).json()["id"]
        client.post(f"/report/generate-from-draft/{did}", headers=admin_h)
        assert client.post(f"/report/generate-from-draft/{did}", headers=admin_h).status_code == 404

    def test_corrupted_draft_is_a_422_not_a_500(self, client, admin_h, world, db):
        from models.pg_models import Report
        did = client.post("/report/save-draft", headers=admin_h, json=report_payload(world.acme)).json()["id"]
        d = db.query(Report).get(did)
        d.phase_results = {"Phase 1": 1}
        db.commit()
        r = client.post(f"/report/generate-from-draft/{did}", headers=admin_h)
        assert r.status_code == 422 and "corrupted" in r.text

    def test_pending_students_lists_who_still_needs_a_report(self, client, admin_h, world):
        a = world.acme
        client.post("/report/generate", headers=admin_h, json=report_payload(a, 0))
        client.post("/report/save-draft", headers=admin_h, json=report_payload(a, 1))
        rows = client.get(f"/report/pending-students/{a.batch}", headers=admin_h).json()
        by_id = {r["student_id"]: r for r in rows}
        assert a.students[0] not in by_id            # already has a generated report
        assert by_id[a.students[1]]["has_draft"] is True
        assert by_id[a.students[2]]["has_draft"] is False


def test_pdf_filename_is_safe_and_names_the_student_and_batch():
    from routes.report import make_pdf_filename
    name = make_pdf_filename("SS-X 1", "batch one")
    assert " " not in name and name.startswith("SS-X_1_batch_one_") and name.endswith(".pdf")
