import csv
import io
import pytest
import sqlalchemy as sa
from helpers import make_user

COLS = ["Organisation", "Student_Name", "School", "Academic_Year", "Batch_Name", "Lab_Location"]


def upload(client, headers, rows, qs="", cols=COLS, name="import.csv"):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    return client.post("/admin/bulk-import" + qs, headers=headers, files={"file": (name, buf.getvalue().encode())}).json()


def row(name="Kid 1", org="New Org", school="New School", year="2025-26", batch="New_Robotics_G7B_B1", lab="New Lab"):
    return [org, name, school, year, batch, lab]


@pytest.fixture
def counts(db):
    def get():
        return tuple(db.execute(sa.text(f"select count(*) from {t}")).scalar()
                     for t in ("organizations", "labs", "schools", "subjects", "batches", "students"))
    return get


def test_clean_import_builds_the_hierarchy_and_numbers_students(client, admin_h, counts):
    r = upload(client, admin_h, [row("Kid 1"), row("Kid 2"), row("Kid 3")])
    assert r["imported"] == {"organizations": 1, "labs": 1, "schools": 1, "subjects": 1, "batches": 1, "students": 3}
    assert not r["errors"]
    ids = sorted(s.split(" → ")[1] for s in r["generated_ids"])
    assert ids == ["SS-NS-G7B-0001", "SS-NS-G7B-0002", "SS-NS-G7B-0003"]
    assert counts() == (1, 1, 1, 1, 1, 3)


def test_subject_is_inferred_from_the_batch_name_and_year_is_normalised(client, admin_h, db):
    upload(client, admin_h, [row(year="2025-2026", batch="Robotics_2025_G7B_B1")])
    assert db.execute(sa.text("select subject_name, academic_year from subjects")).one() == ("robotics foundation", "2025-26")


class TestAllOrNothing:
    def test_one_bad_row_cancels_everything(self, client, admin_h, counts):
        before = counts()
        r = upload(client, admin_h, [row("A"), row("B"), row("")])  # third has no student name
        assert r["rolled_back"] is True and "Nothing was imported" in r["error"]
        assert len(r["errors"]) == 1 and "Row 4" in r["errors"][0]
        assert counts() == before  # not even the org/lab/school created by the good rows

    def test_skip_errors_imports_the_valid_rows(self, client, admin_h, counts):
        r = upload(client, admin_h, [row("A"), row("B"), row("")], "?skip_errors=true")
        assert r["imported"]["students"] == 2 and len(r["errors"]) == 1
        assert counts()[5] == 2

    def test_reimporting_the_same_file_skips_duplicates_without_errors(self, client, admin_h, counts):
        upload(client, admin_h, [row("A"), row("B")])
        r = upload(client, admin_h, [row("A"), row("B")])
        assert not r.get("error") and not r["errors"]
        assert len(r["skipped"]) == 2 and r["imported"]["students"] == 0
        assert counts()[5] == 2

    def test_missing_columns_is_reported_and_writes_nothing(self, client, admin_h, counts):
        r = upload(client, admin_h, [["x", "y"]], cols=["Organisation", "Student_Name"])
        assert "Missing columns" in r["error"]
        assert counts() == (0, 0, 0, 0, 0, 0)


class TestRowIsolation:
    def test_a_failing_row_leaves_no_half_created_parents(self, client, admin_h, world, db):
        # lab 'acme lab' already belongs to org 'acme'; this row claims a NEW org owns it
        bad = row("Zed", org="Brand New Org", school="Acme School", lab="acme_lab")
        r = upload(client, admin_h, [bad], "?skip_errors=true")
        assert len(r["errors"]) == 1 and "different organisation" in r["errors"][0]
        assert r["imported"]["organizations"] == 0
        assert db.execute(sa.text("select count(*) from organizations where org_id='brand_new_org'")).scalar() == 0

    def test_rows_after_a_failed_row_still_import(self, client, admin_h, counts):
        rows = [row("First"), row("Poison", batch=""), row("Later")]
        r = upload(client, admin_h, rows, "?skip_errors=true")
        assert r["imported"]["students"] == 2 and len(r["errors"]) == 1

    def test_batch_name_already_used_in_this_school_for_another_subject_is_an_error(self, client, admin_h, world, counts):
        before = counts()
        r = upload(client, admin_h, [row("X", org="acme", school="Acme School", lab="acme_lab", batch="Acme Batch")])
        assert r["rolled_back"] and "different subject" in r["errors"][0]
        assert counts() == before


class TestCellHandling:
    def test_empty_cells_are_errors_not_the_text_nan(self, client, admin_h, db):
        r = upload(client, admin_h, [row("A", batch="")])
        assert any("Missing required" in e for e in r["errors"])
        assert db.execute(sa.text("select count(*) from students where student_name ilike 'nan'")).scalar() == 0

    def test_a_student_really_named_NA_is_imported(self, client, admin_h, db):
        r = upload(client, admin_h, [row("NA")])
        assert r["imported"]["students"] == 1
        assert db.execute(sa.text("select count(*) from students where student_name='NA'")).scalar() == 1

    def test_xlsx_files_work(self, client, admin_h, counts):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(COLS)
        ws.append(row("Excel Kid"))
        buf = io.BytesIO()
        wb.save(buf)
        r = client.post("/admin/bulk-import", headers=admin_h, files={"file": ("t.xlsx", buf.getvalue())}).json()
        assert r["imported"]["students"] == 1

    def test_unreadable_file_is_a_clean_error(self, client, admin_h):
        r = client.post("/admin/bulk-import", headers=admin_h, files={"file": ("t.xlsx", b"not an excel file")}).json()
        assert "Could not read file" in r["error"]

    def test_oversized_file_is_rejected(self, client, admin_h):
        r = client.post("/admin/bulk-import", headers=admin_h, files={"file": ("t.csv", b"x" * (10 * 1024 * 1024 + 1))})
        assert r.status_code == 400


class TestScope:
    def test_scoped_admin_row_outside_their_lab_cancels_the_whole_import(self, client, admin_h, world, counts):
        h = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme_lab")
        before = counts()
        ok = row("Mine", org="acme", school="Acme School", lab="acme_lab", batch="acme_new_batch")
        sneaky = row("Sneaky", org="beta", school="Beta School", lab="beta_lab", batch="beta_new_batch")
        r = upload(client, h, [ok, sneaky])
        assert r["rolled_back"] is True and "outside your assigned org/lab" in r["errors"][0]
        assert counts() == before

    def test_scoped_admin_can_import_inside_their_lab(self, client, admin_h, world):
        h = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme_lab")
        r = upload(client, h, [row("Mine", org="acme", school="Acme School", lab="acme_lab", batch="acme_new_batch")])
        assert r["imported"]["students"] == 1


def test_student_ids_stay_unique_across_imports(client, admin_h, db):
    for i in range(3):
        upload(client, admin_h, [row(f"Kid {i}-{j}") for j in range(4)])
    dupes = db.execute(sa.text("select count(*) - count(distinct student_id) from students")).scalar()
    assert dupes == 0
