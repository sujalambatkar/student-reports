"""Database-level integrity: foreign keys, RESTRICT on users, CASCADE down the hierarchy."""
import pytest
import sqlalchemy as sa
from helpers import make_user, report_payload


def test_database_rejects_orphan_rows(db, world):
    for stmt in (
        "insert into labs(lab_id,lab_name,org_id) values('x','x','nope')",
        "insert into students(student_id,student_name,school_id,academic_year,subject_id,batch_id) "
        "values('s9','s','nope','y','nope','nope')",
    ):
        with pytest.raises(sa.exc.IntegrityError):
            db.execute(sa.text(stmt))
            db.commit()
        db.rollback()


class TestApiTurnsViolationsIntoClientErrors:
    def test_unknown_parents(self, client, admin_h, world):
        r = client.post("/admin/batches", headers=admin_h,
                        json={"batch_name": "b", "school_id": "nope", "subject_id": "nope", "academic_year": "2025-26"})
        assert r.status_code in (400, 403, 409)
        r = client.post("/admin/students", headers=admin_h,
                        json={"student_name": "z", "school_id": "nope", "academic_year": "2025-26", "subject_id": "nope", "batch_id": "nope"})
        assert r.status_code in (400, 403, 409)

    def test_moving_a_lab_to_a_missing_org(self, client, admin_h, world):
        r = client.put("/admin/labs/acme_lab", headers=admin_h, json={"lab_name": "x", "org_id": "nope"})
        assert r.status_code in (400, 409)

    def test_report_for_unknown_student_or_subject(self, client, admin_h, world):
        a = world.acme
        assert client.post("/report/save-draft", headers=admin_h, json=report_payload(a, student_id="NOPE")).status_code == 400
        assert client.post("/report/save-draft", headers=admin_h, json=report_payload(a, subject_id="nope")).status_code == 400
        assert client.post("/report/save-draft", headers=admin_h, json=report_payload(a)).status_code == 200


class TestUsersBlockDeletes:
    def test_lab_with_assigned_users_cannot_be_deleted(self, client, admin_h, world, db):
        make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        r = client.delete("/admin/labs/acme_lab", headers=admin_h)
        assert r.status_code == 409
        assert db.execute(sa.text("select count(*) from labs where lab_id='acme_lab'")).scalar() == 1

    def test_org_with_assigned_users_cannot_be_deleted(self, client, admin_h, world, db):
        make_user(client, admin_h, "a@x.org", "admin", "beta", "")
        assert client.delete("/admin/organizations/beta", headers=admin_h).status_code == 409
        assert db.execute(sa.text("select count(*) from organizations where org_id='beta'")).scalar() == 1

    def test_deleting_the_user_unblocks_it(self, client, admin_h, world):
        make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        assert client.delete("/auth/users/t@x.org", headers=admin_h).status_code == 200
        assert client.delete("/admin/labs/acme_lab", headers=admin_h).status_code == 200

    def test_database_itself_refuses_when_users_point_at_the_lab(self, client, admin_h, world, db):
        make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        with pytest.raises(sa.exc.IntegrityError):
            db.execute(sa.text("delete from labs where lab_id='acme_lab'"))
            db.commit()
        db.rollback()


class TestCascade:
    def test_deleting_a_lab_removes_everything_under_it_and_nothing_else(self, client, admin_h, world, db):
        a = world.acme
        for i in range(2):
            assert client.post("/report/generate", headers=admin_h, json=report_payload(a, i)).status_code == 200
        client.post("/report/generate", headers=admin_h, json=report_payload(world.beta))
        # a report with no batch is missed by hand-written delete chains; the FK cascade must catch it
        db.execute(sa.text("update reports set batch_id=NULL where id=(select min(id) from reports)"))
        db.commit()

        assert client.delete("/admin/labs/acme_lab", headers=admin_h).status_code == 200

        count = lambda q: db.execute(sa.text(q)).scalar()
        assert count("select count(*) from reports where lab_id='acme_lab'") == 0
        assert count("select count(*) from students where school_id='acme_school'") == 0
        assert count("select count(*) from batches where school_id='acme_school'") == 0
        assert count("select count(*) from subjects where school_id='acme_school'") == 0
        assert count("select count(*) from schools where lab_id='acme_lab'") == 0
        # other labs untouched (including acme2, same org)
        assert count("select count(*) from reports where lab_id='beta_lab'") == 1
        assert count("select count(*) from students") == 6
        assert count("select count(*) from labs") == 2

    def test_deleting_an_org_removes_its_labs(self, client, admin_h, world, db):
        assert client.delete("/admin/organizations/acme", headers=admin_h).status_code == 200
        left = db.execute(sa.text("select lab_id from labs")).scalars().all()
        assert left == ["beta_lab"]
