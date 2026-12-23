"""Batch names are unique per school, not globally."""
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from conftest import alembic_config, TEST_URL
from test_bulk_import import upload, row


def batches(db, name_like):
    return db.execute(sa.text("select batch_id, school_id from batches where lower(batch_name) = :n order by batch_id"),
                      {"n": name_like.lower()}).all()


class TestBulkImport:
    def test_two_schools_can_use_the_same_batch_name(self, client, admin_h, db):
        r = upload(client, admin_h, [row("A", school="First School", batch="Robotics_2025_G7B_B1"),
                                     row("B", school="Second School", batch="Robotics_2025_G7B_B1", lab="Other Lab")])
        assert not r["errors"] and r["imported"]["batches"] == 2 and r["imported"]["students"] == 2
        got = batches(db, "Robotics_2025_G7B_B1")
        assert sorted(s for _, s in got) == ["first_school", "second_school"]
        assert len({b for b, _ in got}) == 2  # distinct ids
        # each student sits in its own school's batch
        rows = db.execute(sa.text("select s.school_id, s.batch_id, b.school_id from students s join batches b on b.batch_id = s.batch_id")).all()
        assert all(school == bschool for school, _, bschool in rows)

    def test_students_of_same_named_batches_stay_separate(self, client, admin_h, db):
        upload(client, admin_h, [row("A", school="First School", batch="B1"), row("A2", school="First School", batch="B1"),
                                 row("B", school="Second School", batch="B1", lab="Other Lab")])
        by_batch = dict(db.execute(sa.text("select batch_id, count(*) from students group by batch_id")).all())
        assert sorted(by_batch.values()) == [1, 2]

    def test_reimport_into_the_same_school_reuses_the_batch(self, client, admin_h, db):
        upload(client, admin_h, [row("A", batch="B1")])
        r = upload(client, admin_h, [row("B", batch="b1")])  # same name, different case
        assert not r["errors"] and r["imported"]["batches"] == 0 and r["imported"]["students"] == 1
        assert len(batches(db, "b1")) == 1

    def test_old_style_batch_ids_are_found_by_school_and_name(self, client, admin_h, db):
        upload(client, admin_h, [row("A", batch="Legacy_Batch")])
        sub, sch = db.execute(sa.text("select subject_id, school_id from batches")).one()
        # a batch created before this change: its id is derived from the name alone (same school and subject)
        db.execute(sa.text("insert into batches (batch_id, batch_name, school_id, subject_id, academic_year) "
                           "values ('legacy_old_style', 'Legacy_Old_Style', :sch, :sub, '2025-26')"), {"sch": sch, "sub": sub})
        db.commit()
        r = upload(client, admin_h, [row("B", batch="Legacy_Old_Style")])
        assert not r["errors"] and r["imported"]["batches"] == 0
        assert db.execute(sa.text("select batch_id from students where student_name = 'B'")).scalar() == "legacy_old_style"

    def test_existing_batches_keep_their_ids(self, client, admin_h, world, db):
        assert db.execute(sa.text("select batch_id from batches where school_id = 'acme_school'")).scalar() == "acme_batch"


class TestApi:
    def body(self, world, side, name, **extra):
        return {"batch_name": name, "school_id": side.school, "subject_id": side.subject, "academic_year": "2025-26", **extra}

    def test_same_name_in_two_schools(self, client, admin_h, world, db):
        a = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "Shared Name"))
        b = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.beta, "Shared Name"))
        assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
        assert sorted(s for _, s in batches(db, "shared name")) == ["acme_school", "beta_school"]

    @pytest.mark.parametrize("name", ["Shared Name", "shared name", "  SHARED NAME ", "shared  name"])
    def test_same_name_twice_in_one_school_is_refused(self, client, admin_h, world, name):
        assert client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "Shared Name")).status_code == 200
        r = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, name))
        assert r.status_code == 400 and "already has a batch" in r.json()["detail"]

    def test_legacy_named_batch_blocks_a_duplicate_name(self, client, admin_h, world):
        r = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "Acme Batch"))  # id acme_batch exists
        assert r.status_code == 400

    def test_explicit_batch_id_is_still_honoured_and_must_be_new(self, client, admin_h, world, db):
        r = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "Custom", batch_id="my-id"))
        assert r.status_code == 200
        assert db.execute(sa.text("select batch_id from batches where batch_name = 'Custom'")).scalar() == "my-id"
        r = client.post("/admin/batches", headers=admin_h, json=self.body(world, world.beta, "Other", batch_id="my-id"))
        assert r.status_code == 400

    def test_renaming_to_a_sibling_name_is_refused_but_other_schools_name_is_fine(self, client, admin_h, world):
        client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "Second"))
        bid = [b["batch_id"] for b in client.get("/admin/batches?school_id=acme_school", headers=admin_h).json() if b["batch_name"] == "Second"][0]
        assert client.put(f"/admin/batches/{bid}", headers=admin_h, json=self.body(world, world.acme, "acme batch")).status_code == 400
        assert client.put(f"/admin/batches/{bid}", headers=admin_h, json=self.body(world, world.acme, "Beta Batch")).status_code == 200
        assert client.put(f"/admin/batches/{bid}", headers=admin_h, json=self.body(world, world.acme, "Second")).status_code == 200  # own name

    def test_blank_name_is_refused(self, client, admin_h, world):
        assert client.post("/admin/batches", headers=admin_h, json=self.body(world, world.acme, "   ")).status_code == 400

    def test_scoped_admin_cannot_add_batches_to_other_labs_schools(self, client, admin_h, world):
        from helpers import make_user
        h = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme_lab")
        assert client.post("/admin/batches", headers=h, json=self.body(world, world.beta, "Sneaky")).status_code == 403


class TestDatabaseRule:
    def test_database_rejects_duplicate_names_in_a_school(self, world, db):
        with pytest.raises(IntegrityError):
            db.execute(sa.text("insert into batches (batch_id, batch_name, school_id, subject_id, academic_year) "
                               "values ('sneaky', 'ACME BATCH', 'acme_school', 'acme_subject', '2025-26')"))
            db.commit()
        db.rollback()

    def test_database_allows_the_same_name_in_another_school(self, world, db):
        db.execute(sa.text("insert into batches (batch_id, batch_name, school_id, subject_id, academic_year) "
                           "values ('fine', 'Acme Batch', 'beta_school', 'beta_subject', '2025-26')"))
        db.commit()


class TestMigration0006:
    def test_upgrade_refuses_existing_duplicates_changes_nothing_then_succeeds_once_fixed(self, app, world, db):
        from alembic import command
        from models.pg_database import engine
        cfg = alembic_config(TEST_URL)
        db.close(); engine.dispose()
        try:
            command.downgrade(cfg, "0005")
            with engine.begin() as c:
                c.execute(sa.text("insert into batches (batch_id, batch_name, school_id, subject_id, academic_year) "
                                  "values ('dupe', 'ACME BATCH', 'acme_school', 'acme_subject', '2025-26')"))
            with pytest.raises(RuntimeError, match=r"(?s)duplicate names.*acme_school.*acme_batch, dupe"):
                command.upgrade(cfg, "0006")
            with engine.connect() as c:
                assert c.execute(sa.text("select version_num from alembic_version")).scalar() == "0005"
                assert c.execute(sa.text("select count(*) from batches where school_id = 'acme_school'")).scalar() == 2
            with engine.begin() as c:
                c.execute(sa.text("delete from batches where batch_id = 'dupe'"))
            command.upgrade(cfg, "0006")
            with engine.connect() as c:
                ids = {r[0] for r in c.execute(sa.text("select batch_id from batches"))}
                assert ids == {"acme_batch", "acme2_batch", "beta_batch"}  # nothing renamed or removed
                assert c.execute(sa.text("select count(*) from students")).scalar() == 9
        finally:
            with engine.begin() as c:
                c.execute(sa.text("delete from batches where batch_id = 'dupe'"))
            command.upgrade(cfg, "head"); engine.dispose()

    def test_downgrade_removes_the_index(self, app, db):
        from alembic import command
        from models.pg_database import engine
        cfg = alembic_config(TEST_URL)
        db.close(); engine.dispose()
        try:
            command.downgrade(cfg, "0005")
            assert "uq_batches_school_name" not in {i["name"] for i in sa.inspect(engine).get_indexes("batches")}
        finally:
            command.upgrade(cfg, "head"); engine.dispose()
