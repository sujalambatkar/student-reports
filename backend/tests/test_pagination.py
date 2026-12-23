import pytest
import sqlalchemy as sa
from helpers import make_user, report_payload


@pytest.fixture
def many(world, db):
    """world has 9 students (3 per lab); add 141 more to acme_lab -> acme_lab 144, acme2_lab 3, beta_lab 3, 150 in total."""
    db.execute(sa.text("""
        insert into students(student_id,student_name,school_id,academic_year,subject_id,batch_id)
        select 'BULK-'||g, 'Bulk Student '||lpad(g::text,3,'0'), 'acme_school', '2025-26', 'acme_subject', 'acme_batch'
        from generate_series(1,141) g"""))
    db.commit()
    return world


class TestStudentsTable:
    def test_default_page_shape(self, client, admin_h, many):
        d = client.get("/admin/students", headers=admin_h).json()
        assert len(d["students"]) == 50 and d["total"] == 150 and d["page"] == 1 and d["pages"] == 3

    def test_walking_every_page_returns_every_student_exactly_once(self, client, admin_h, many):
        seen, page = [], 1
        while True:
            d = client.get("/admin/students", headers=admin_h, params={"page": page, "limit": 40}).json()
            seen += [s["student_id"] for s in d["students"]]
            if page >= d["pages"]:
                break
            page += 1
        assert len(seen) == len(set(seen)) == d["total"] == 150

    def test_page_past_the_end_is_empty_not_an_error(self, client, admin_h, many):
        r = client.get("/admin/students", headers=admin_h, params={"page": 99})
        assert r.status_code == 200 and r.json()["students"] == []

    @pytest.mark.parametrize("params", [{"limit": 201}, {"limit": 0}, {"page": 0}, {"page": -1}])
    def test_out_of_range_values_are_422(self, client, admin_h, many, params):
        assert client.get("/admin/students", headers=admin_h, params=params).status_code == 422

    def test_max_page_size_is_allowed(self, client, admin_h, many):
        assert len(client.get("/admin/students", headers=admin_h, params={"limit": 200}).json()["students"]) == 150

    def test_filters(self, client, admin_h, many):
        total = lambda **p: client.get("/admin/students", headers=admin_h, params={**p, "limit": 1}).json()["total"]
        assert total(search="Bulk Student 042") == 1
        assert total(search="bulk student") == 141            # case-insensitive
        assert total(org_id="acme") == 147                    # acme_lab + acme2_lab
        assert total(lab_id="acme_lab") == 144
        assert total(lab_id="acme2_lab") == 3
        assert total(org_id="beta") == 3
        assert total(org_id="nope") == 0
        assert total(batch_id="beta_batch") == 3
        assert total(school_id="acme_school", search="Kid") == 3

    def test_scoped_admin_sees_only_their_totals(self, client, admin_h, many):
        h = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme2_lab")
        assert client.get("/admin/students", headers=h).json()["total"] == 3
        # asking for another lab's students doesn't leak them
        assert client.get("/admin/students", headers=h, params={"lab_id": "acme_lab"}).json()["total"] == 0
        assert client.get("/admin/students", headers=h, params={"lab_id": "beta_lab"}).json()["total"] == 0


class TestPlainLists:
    PATHS = ["/admin/organizations", "/admin/labs", "/admin/schools", "/admin/subjects", "/admin/batches", "/auth/users"]

    @pytest.mark.parametrize("path", PATHS)
    def test_array_with_total_header_and_limit_offset(self, client, admin_h, world, path):
        make_user(client, admin_h, "extra@x.org", "admin")  # so /auth/users has more than the superadmin
        full = client.get(path, headers=admin_h)
        n = len(full.json())
        assert isinstance(full.json(), list) and full.headers["X-Total-Count"] == str(n) and n >= 2
        part = client.get(path, headers=admin_h, params={"limit": 1, "offset": 1})
        assert len(part.json()) == 1 and part.headers["X-Total-Count"] == str(n)
        assert part.json()[0] == full.json()[1]

    @pytest.mark.parametrize("path", PATHS)
    def test_limit_is_capped(self, client, admin_h, world, path):
        assert client.get(path, headers=admin_h, params={"limit": 100000}).status_code == 422
        assert client.get(path, headers=admin_h, params={"limit": 0}).status_code == 422
        assert client.get(path, headers=admin_h, params={"offset": -1}).status_code == 422

    def test_scoped_totals_respect_scope(self, client, admin_h, world):
        h = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme_lab")
        for path in ("/admin/labs", "/admin/organizations", "/admin/schools"):
            r = client.get(path, headers=h)
            assert len(r.json()) == 1 and r.headers["X-Total-Count"] == "1", path

    def test_cors_exposes_the_total_header(self, client, admin_h, world):
        r = client.get("/admin/labs", headers={**admin_h, "Origin": "http://localhost:3000"})
        assert "x-total-count" in r.headers["access-control-expose-headers"].lower()


class TestReports:
    @pytest.fixture
    def reports(self, client, admin_h, world):
        for i in range(3):
            assert client.post("/report/generate", headers=admin_h, json=report_payload(world.acme, i)).status_code == 200

    def test_filter_is_paged_and_validated(self, client, admin_h, reports):
        d = client.get("/report/filter", headers=admin_h, params={"limit": 2}).json()
        assert len(d["reports"]) == 2 and d["total"] == 3 and d["pages"] == 2
        assert client.get("/report/filter", headers=admin_h, params={"page": 2, "limit": 2}).json()["reports"][0]["id"] == 1
        assert client.get("/report/filter", headers=admin_h, params={"limit": 101}).status_code == 422
        assert client.get("/report/filter", headers=admin_h, params={"page": 0}).status_code == 422

    def test_filter_with_no_results_has_one_page(self, client, admin_h, world):
        d = client.get("/report/filter", headers=admin_h).json()
        assert d["total"] == 0 and d["pages"] == 1 and d["reports"] == []

    def test_all_is_capped_with_a_total_header(self, client, admin_h, reports):
        r = client.get("/report/all", headers=admin_h, params={"limit": 2})
        assert len(r.json()) == 2 and r.headers["X-Total-Count"] == "3"
        assert client.get("/report/all", headers=admin_h, params={"limit": 501}).status_code == 422

    def test_student_search_is_capped_at_20(self, client, admin_h, many):
        assert len(client.get("/teacher/search-student", headers=admin_h, params={"name": "Bulk"}).json()) == 20
        assert len(client.get("/teacher/search-student", headers=admin_h, params={"name": "Bulk", "limit": 50}).json()) == 50
        assert client.get("/teacher/search-student", headers=admin_h, params={"name": "Bulk", "limit": 51}).status_code == 422
