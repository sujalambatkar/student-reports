"""Ownership / scope checks: who may read, write or delete what.

Scopes used: t_acme/t_acme2 (teachers in two labs of the SAME org), t_beta (other org), a_lab (admin of one lab),
a_org (admin of the whole org 'acme'), a_free (admin with no org/lab = unrestricted), t_none (teacher with nothing assigned).
"""
import pytest
from helpers import PASSWORD, auth, make_user, report_payload


@pytest.fixture
def people(client, admin_h, world, db):
    from models.pg_models import User
    from routes.auth import hash_password
    p = {
        "super": admin_h,
        "t_acme": make_user(client, admin_h, "t_acme@x.org", "teacher", "acme", "acme_lab"),
        "t_acme2": make_user(client, admin_h, "t_acme2@x.org", "teacher", "acme", "acme2_lab"),
        "t_beta": make_user(client, admin_h, "t_beta@x.org", "teacher", "beta", "beta_lab"),
        "a_lab": make_user(client, admin_h, "a_lab@x.org", "admin", "acme", "acme2_lab"),
        "a_org": make_user(client, admin_h, "a_org@x.org", "admin", "acme"),
        "a_free": make_user(client, admin_h, "a_free@x.org", "admin"),
    }
    # The API refuses to create a teacher with no scope, so insert one directly
    db.add(User(email="t_none@x.org", password=hash_password(PASSWORD), role="teacher", created_at="x"))
    db.commit()
    p["t_none"] = auth(client, "t_none@x.org")
    return p


@pytest.fixture
def acme_report(client, people, world):
    r = client.post("/report/generate", headers=people["t_acme"], json=report_payload(world.acme))
    assert r.status_code == 200, r.text
    rid = client.get("/report/filter", headers=people["t_acme"]).json()["reports"][0]["id"]
    return rid


class TestReadingReports:
    def test_each_user_sees_only_their_scope(self, client, people, world, acme_report):
        total = lambda who, q="": client.get(f"/report/filter{q}", headers=people[who]).json()["total"]
        assert total("t_acme") == 1
        assert total("t_acme2") == 0                       # same org, other lab
        assert total("t_beta") == 0
        assert total("t_acme2", "?lab_id=acme_lab") == 0   # asking for another lab's data doesn't help
        assert total("a_org") == 1                         # org admin sees every lab of the org
        assert total("a_lab") == 0
        assert total("a_free") == total("super") == 1      # unrestricted

    def test_unassigned_teacher_sees_nothing(self, client, people, acme_report):
        assert client.get("/report/all", headers=people["t_none"]).json() == []
        assert client.get("/report/filter", headers=people["t_none"]).json()["total"] == 0

    def test_student_report_list_is_scoped(self, client, people, world, acme_report):
        sid = world.acme.students[0]
        assert len(client.get(f"/report/student/{sid}", headers=people["t_acme"]).json()) == 1
        assert client.get(f"/report/student/{sid}", headers=people["t_acme2"]).json() == []


class TestByIdEndpoints:
    def test_pdf_download(self, client, people, acme_report):
        url = f"/report/{acme_report}/pdf"
        assert client.get(url, headers=people["t_acme"]).status_code == 200
        assert client.get(url, headers=people["a_org"]).status_code == 200
        for who in ("t_acme2", "t_beta", "t_none", "a_lab"):
            assert client.get(url, headers=people[who]).status_code == 403, who

    def test_delete(self, client, people, acme_report):
        url = f"/report/{acme_report}"
        for who in ("t_acme2", "t_beta", "a_lab", "t_none"):
            assert client.delete(url, headers=people[who]).status_code == 403, who
        assert client.delete(url, headers=people["t_acme"]).status_code == 200

    def test_batch_endpoints(self, client, people, world, acme_report):
        b = world.acme.batch
        assert client.get(f"/report/pending-students/{b}", headers=people["t_acme"]).status_code == 200
        assert client.get(f"/report/pending-students/{b}", headers=people["t_acme2"]).status_code == 403
        other = client.get(f"/report/batch-download/{b}", headers=people["t_beta"])
        assert other.headers["content-type"].startswith("application/json") and "error" in other.json()  # no zip leaked
        own = client.get(f"/report/batch-download/{b}", headers=people["t_acme"])
        assert own.headers["content-type"] == "application/zip"
        assert client.post(f"/report/generate-all-drafts/{b}", headers=people["t_beta"]).status_code in (403, 404)


class TestWritingReports:
    def test_cannot_write_into_another_lab(self, client, people, world):
        payload = report_payload(world.acme)
        assert client.post("/report/save-draft", headers=people["t_acme2"], json=payload).status_code == 403
        assert client.post("/report/generate", headers=people["t_acme2"], json=payload).status_code == 403
        assert client.post("/report/save-draft", headers=people["t_none"], json=payload).status_code == 403

    @pytest.mark.parametrize("forged", [{"lab_id": "acme2_lab"}, {"lab_id": "beta_lab"}, {"org_id": "beta"}])
    def test_forged_lab_or_org_is_rejected(self, client, people, world, forged):
        r = client.post("/report/save-draft", headers=people["t_acme"], json=report_payload(world.acme, **forged))
        assert r.status_code in (400, 403), r.text

    def test_draft_workflow_for_the_owner_only(self, client, people, world):
        r = client.post("/report/save-draft", headers=people["t_acme"], json=report_payload(world.acme))
        assert r.status_code == 200
        did = r.json()["id"]
        assert client.post(f"/report/generate-from-draft/{did}", headers=people["t_acme2"]).status_code == 403
        assert client.post(f"/report/generate-from-draft/{did}", headers=people["t_acme"]).status_code == 200

    def test_student_and_subject_must_belong_to_the_school(self, client, people, world):
        # a student of the other lab, under our school
        r = client.post("/report/save-draft", headers=people["t_acme"],
                        json=report_payload(world.acme, student_id=world.beta.students[0]))
        assert r.status_code == 400
        r = client.post("/report/save-draft", headers=people["t_acme"],
                        json=report_payload(world.acme, subject_id=world.beta.subject))
        assert r.status_code == 400


class TestTeacherDropdowns:
    def test_org_and_lab_lists_are_scoped(self, client, people, world):
        orgs = lambda who: [o["org_id"] for o in client.get("/teacher/organizations", headers=people[who]).json()]
        assert orgs("t_acme") == ["acme"]
        assert orgs("t_beta") == ["beta"]
        assert orgs("t_none") == []
        assert sorted(orgs("super")) == ["acme", "beta"]
        labs = [l["lab_id"] for l in client.get("/teacher/labs/acme", headers=people["t_acme"]).json()]
        assert labs == ["acme_lab"]

    def test_other_labs_are_forbidden(self, client, people, world):
        assert client.get("/teacher/schools/acme_lab", headers=people["t_acme"]).status_code == 200
        assert client.get("/teacher/schools/acme2_lab", headers=people["t_acme"]).status_code == 403
        assert client.get(f"/teacher/academic-years/{world.beta.school}", headers=people["t_acme"]).status_code == 403

    def test_student_search_is_scoped(self, client, people, world):
        names = lambda who: [s["student_id"] for s in client.get("/teacher/search-student?name=Kid", headers=people[who]).json()]
        assert sorted(names("t_acme")) == sorted(world.acme.students)
        assert names("t_none") == []


class TestAdminScope:
    def test_lists_are_scoped(self, client, people, world):
        labs = lambda who: sorted(l["lab_id"] for l in client.get("/admin/labs", headers=people[who]).json())
        assert labs("a_lab") == ["acme2_lab"]
        assert labs("a_org") == ["acme2_lab", "acme_lab"]
        assert labs("a_free") == ["acme2_lab", "acme_lab", "beta_lab"]
        assert client.get("/admin/stats", headers=people["a_lab"]).json()["students"] == 3

    def test_teacher_cannot_use_admin_routes(self, client, people):
        assert client.get("/admin/labs", headers=people["t_acme"]).status_code == 403

    @pytest.mark.parametrize("method,path", [
        ("DELETE", "/admin/schools/{acme.school}"),
        ("DELETE", "/admin/batches/{acme.batch}"),
        ("DELETE", "/admin/students/{acme.students[0]}"),
        ("DELETE", "/admin/labs/acme_lab"),
        ("DELETE", "/admin/organizations/acme"),
        ("DELETE", "/admin/organizations/beta"),
    ])
    def test_lab_admin_cannot_touch_anything_outside_their_lab(self, client, people, world, method, path):
        r = client.request(method, path.format(acme=world.acme), headers=people["a_lab"])
        assert r.status_code == 403, r.text

    def test_lab_admin_cannot_edit_other_labs_data(self, client, people, world):
        a = world.acme
        r = client.put(f"/admin/students/{a.students[0]}", headers=people["a_lab"],
                       json={"student_name": "x", "school_id": a.school, "academic_year": "2025-26",
                             "subject_id": a.subject, "batch_id": a.batch})
        assert r.status_code == 403

    def test_lab_admin_cannot_create_in_other_labs_or_make_orgs_or_rubrics(self, client, people, world):
        h = people["a_lab"]
        assert client.post("/admin/organizations", headers=h, json={"org_name": "zzz"}).status_code == 403
        assert client.post("/admin/upload-rubric", headers=h, files={"file": ("x.xlsx", b"x")}).status_code == 403
        r = client.post("/admin/schools", headers=h, json={"school_name": "zzz", "lab_id": "acme_lab", "medium": "english"})
        assert r.status_code == 403

    def test_lab_admin_cannot_move_their_lab_to_another_org(self, client, people):
        r = client.put("/admin/labs/acme2_lab", headers=people["a_lab"], json={"lab_name": "x", "org_id": "beta"})
        assert r.status_code == 403

    def test_org_admin_cannot_delete_another_org(self, client, people):
        assert client.delete("/admin/organizations/beta", headers=people["a_org"]).status_code == 403

    def test_unrestricted_admin_is_not_limited(self, client, people, world):
        assert client.get("/admin/stats", headers=people["a_free"]).status_code == 200
        assert client.delete("/admin/schools/does_not_exist", headers=people["a_free"]).status_code == 200
        assert client.get("/admin/students", headers=people["a_free"]).json()["total"] == 9
