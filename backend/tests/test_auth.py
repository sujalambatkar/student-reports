import pytest
from helpers import PASSWORD, auth, make_user
from conftest import SA_EMAIL, SA_PASSWORD


def login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_login_success_returns_role_and_starts_a_session(client):
    r = login(client, SA_EMAIL, SA_PASSWORD)
    assert r.status_code == 200
    assert r.json()["role"] == "superadmin" and "token" not in r.json()  # the token lives in the httpOnly cookie
    assert client.get("/auth/me").json()["email"] == SA_EMAIL


def test_wrong_password_and_unknown_email_look_identical(client):
    a = login(client, SA_EMAIL, "wrong-password-1")
    b = login(client, "nobody@example.org", "wrong-password-1")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_protected_route_needs_a_token(client):
    assert client.get("/auth/users").status_code in (401, 403)
    assert client.get("/auth/users", headers={"Authorization": "Bearer junk"}).status_code == 401


class TestBruteForceThrottle:
    def test_five_failures_lock_the_account_even_for_the_right_password(self, client, admin_h):
        make_user(client, admin_h, "a@x.org", "admin")
        assert [login(client, "a@x.org", "bad-password-123").status_code for _ in range(5)] == [401] * 5
        r = login(client, "a@x.org", PASSWORD)
        assert r.status_code == 429
        assert r.headers["Retry-After"] == "900"

    def test_lock_is_case_insensitive_and_per_account(self, client, admin_h):
        make_user(client, admin_h, "a@x.org", "admin")
        make_user(client, admin_h, "b@x.org", "admin")
        for _ in range(5):
            login(client, "a@x.org", "bad-password-123")
        assert login(client, "A@X.ORG", PASSWORD).status_code == 429
        assert login(client, "b@x.org", PASSWORD).status_code == 200

    def test_unknown_emails_are_throttled_too(self, client):
        codes = [login(client, "ghost@x.org", "whatever-whatever").status_code for _ in range(6)]
        assert codes == [401] * 5 + [429]

    def test_successful_login_resets_the_counter(self, client, admin_h):
        make_user(client, admin_h, "b@x.org", "admin")
        for _ in range(3):
            login(client, "b@x.org", "bad-password-123")
        assert login(client, "b@x.org", PASSWORD).status_code == 200
        assert [login(client, "b@x.org", "bad-password-123").status_code for _ in range(4)] == [401] * 4

    def test_admin_password_reset_lifts_a_lock(self, client, admin_h):
        make_user(client, admin_h, "a@x.org", "admin")
        for _ in range(5):
            login(client, "a@x.org", "bad-password-123")
        assert login(client, "a@x.org", PASSWORD).status_code == 429
        r = client.post("/auth/reset-password", headers=admin_h, json={"email": "a@x.org", "new_password": "brand-new-password-1"})
        assert r.status_code == 200
        assert login(client, "a@x.org", "brand-new-password-1").status_code == 200


class TestPasswordRules:
    @pytest.mark.parametrize("password,ok", [("a" * 11, False), ("a" * 12, True), ("a" * 72, True), ("a" * 73, False)])
    def test_create_user_length_limits(self, client, admin_h, password, ok):
        r = client.post("/auth/create-user", headers=admin_h,
                        json={"email": "u@x.org", "password": password, "role": "admin"})
        assert (r.status_code == 200) is ok, r.text

    def test_reset_password_enforces_the_same_limits(self, client, admin_h):
        make_user(client, admin_h, "u@x.org", "admin")
        for bad in ("short", "a" * 73):
            r = client.post("/auth/reset-password", headers=admin_h, json={"email": "u@x.org", "new_password": bad})
            assert r.status_code == 400


class TestSuperadminSeeding:
    @pytest.mark.parametrize("email,password", [
        ("", "correct-horse-battery-9"),
        ("superadmin@app.com", "correct-horse-battery-9"),
        ("me@yourdomain.com", "correct-horse-battery-9"),
        ("me@example.org", ""),
        ("me@example.org", "changethis123"),
        ("me@example.org", "StrongPassword@2026"),
        ("me@example.org", "short1"),
        ("me@example.org", "replace_with_a_unique_password_of_12+_chars"),
        ("me@example.org", "x" * 73),
    ])
    def test_weak_or_placeholder_credentials_are_refused(self, email, password):
        from routes.auth import _superadmin_credential_problem
        assert _superadmin_credential_problem(email, password)

    def test_strong_credentials_are_accepted(self):
        from routes.auth import _superadmin_credential_problem
        assert _superadmin_credential_problem("me@example.org", "correct-horse-battery-9") is None

    def test_seeding_fails_loudly_instead_of_using_defaults(self, db, monkeypatch):
        from models.pg_models import User
        from routes.auth import seed_superadmin
        db.query(User).delete(); db.commit()
        monkeypatch.delenv("SUPERADMIN_PASSWORD")
        with pytest.raises(RuntimeError, match="SUPERADMIN_PASSWORD"):
            seed_superadmin()
        assert db.query(User).count() == 0

    def test_seeding_does_nothing_when_a_superadmin_exists(self, db, monkeypatch):
        from routes.auth import seed_superadmin
        monkeypatch.setenv("SUPERADMIN_PASSWORD", "changethis123")  # would be refused if it were used
        seed_superadmin()


class TestUserCreationRules:
    def test_admin_can_only_create_teachers(self, client, admin_h, world):
        a = make_user(client, admin_h, "a@x.org", "admin")
        r = client.post("/auth/create-user", headers=a, json={"email": "b@x.org", "password": PASSWORD, "role": "admin"})
        assert r.status_code == 403

    def test_teacher_cannot_create_users(self, client, admin_h, world):
        t = make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        r = client.post("/auth/create-user", headers=t, json={"email": "z@x.org", "password": PASSWORD, "role": "teacher"})
        assert r.status_code == 403

    def test_teacher_needs_an_org_or_lab(self, client, admin_h):
        r = client.post("/auth/create-user", headers=admin_h, json={"email": "t@x.org", "password": PASSWORD, "role": "teacher"})
        assert r.status_code == 400

    def test_lab_must_belong_to_the_org(self, client, admin_h, world):
        r = client.post("/auth/create-user", headers=admin_h,
                        json={"email": "t@x.org", "password": PASSWORD, "role": "teacher", "org_id": "beta", "lab_id": "acme_lab"})
        assert r.status_code == 400

    def test_unknown_org_is_rejected(self, client, admin_h):
        r = client.post("/auth/create-user", headers=admin_h,
                        json={"email": "t@x.org", "password": PASSWORD, "role": "teacher", "org_id": "nope"})
        assert r.status_code == 400

    def test_duplicate_email_is_rejected(self, client, admin_h):
        make_user(client, admin_h, "a@x.org", "admin")
        r = client.post("/auth/create-user", headers=admin_h, json={"email": "a@x.org", "password": PASSWORD, "role": "admin"})
        assert r.status_code == 400

    def test_scoped_admin_inherits_scope_and_cannot_escape_it(self, client, admin_h, world, db):
        from models.pg_models import User
        a = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme2_lab")
        ok = client.post("/auth/create-user", headers=a, json={"email": "t1@x.org", "password": PASSWORD, "role": "teacher"})
        assert ok.status_code == 200
        u = db.query(User).filter_by(email="t1@x.org").one()
        assert (u.assigned_org_id, u.assigned_lab_id) == ("acme", "acme2_lab")
        other = client.post("/auth/create-user", headers=a, json={"email": "t2@x.org", "password": PASSWORD, "role": "teacher",
                                                                   "org_id": "acme", "lab_id": "acme_lab"})
        assert other.status_code == 403

    def test_user_lists_respect_who_created_whom(self, client, admin_h, world):
        free = make_user(client, admin_h, "free@x.org", "admin")
        scoped = make_user(client, admin_h, "scoped@x.org", "admin", "acme", "acme_lab")
        client.post("/auth/create-user", headers=scoped, json={"email": "mine@x.org", "password": PASSWORD, "role": "teacher"})
        emails = lambda h: sorted(u["email"] for u in client.get("/auth/users", headers=h).json())
        assert emails(scoped) == ["mine@x.org"]
        assert SA_EMAIL not in emails(free) and "mine@x.org" in emails(free)
        assert SA_EMAIL in emails(admin_h)

    def test_delete_rules(self, client, admin_h, world):
        a = make_user(client, admin_h, "a@x.org", "admin", "acme", "acme_lab")
        client.post("/auth/create-user", headers=a, json={"email": "mine@x.org", "password": PASSWORD, "role": "teacher"})
        make_user(client, admin_h, "theirs@x.org", "teacher", "beta", "beta_lab")
        assert client.delete("/auth/users/theirs@x.org", headers=a).status_code == 403
        assert client.delete(f"/auth/users/{SA_EMAIL}", headers=a).status_code == 403
        assert client.delete("/auth/users/mine@x.org", headers=a).status_code == 200
