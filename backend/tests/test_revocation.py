"""Server-side session revocation: logout, password reset and deletion end sessions immediately."""
import pytest
import sqlalchemy as sa
from conftest import SA_EMAIL, SA_PASSWORD, alembic_config, TEST_URL
from helpers import PASSWORD, auth, make_user

XHR = {"X-Requested-With": "XMLHttpRequest"}


def bearer(client, email, password=PASSWORD):
    return auth(client, email, password)


def token_of(headers):
    return headers["Authorization"].split(" ", 1)[1]


@pytest.fixture
def teacher_h(client, admin_h, world):
    return make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")


class TestLogout:
    def test_logout_revokes_the_bearer_token_itself(self, client, teacher_h):
        assert client.get("/auth/me", headers=teacher_h).status_code == 200
        assert client.post("/auth/logout", headers=teacher_h).status_code == 200
        r = client.get("/auth/me", headers=teacher_h)  # a copied token no longer works
        assert r.status_code == 401

    def test_logout_via_the_browser_cookie_revokes_a_copy_of_the_cookie(self, client, teacher_h):
        r = client.post("/auth/login", json={"email": "t@x.org", "password": PASSWORD})
        stolen = r.cookies.get("access_token")
        assert stolen
        assert client.post("/auth/logout", headers=XHR).status_code == 200
        assert client.get("/auth/me").status_code == 401  # the cookie was cleared
        client.cookies.clear()
        r = client.get("/auth/me", headers={"Authorization": f"Bearer {stolen}"})
        assert r.status_code == 401  # ...and the token itself is dead, not just forgotten by the browser

    def test_logout_without_the_csrf_header_cannot_be_forged_into_revoking(self, client, teacher_h):
        client.post("/auth/login", json={"email": "t@x.org", "password": PASSWORD})
        cookie = client.cookies.get("access_token")
        assert client.post("/auth/logout").status_code == 200  # cookie cleared, but no revocation without the header
        client.cookies.clear()
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {cookie}"}).status_code == 200

    def test_logout_ends_all_sessions_of_that_user_only(self, client, admin_h, teacher_h):
        second_device = bearer(client, "t@x.org")
        other = make_user(client, admin_h, "t2@x.org", "teacher", "acme", "acme_lab")
        client.post("/auth/logout", headers=teacher_h)
        assert client.get("/auth/me", headers=second_device).status_code == 401
        assert client.get("/auth/me", headers=other).status_code == 200
        assert client.get("/auth/me", headers=admin_h).status_code == 200

    def test_logging_in_again_after_logout_works(self, client, teacher_h):
        client.post("/auth/logout", headers=teacher_h)
        fresh = bearer(client, "t@x.org")
        assert client.get("/auth/me", headers=fresh).status_code == 200

    @pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not.a.token"}])
    def test_logout_without_a_valid_session_is_harmless(self, client, headers):
        assert client.post("/auth/logout", headers=headers).status_code == 200

    def test_double_logout_is_harmless_and_does_not_revoke_newer_sessions(self, client, teacher_h):
        client.post("/auth/logout", headers=teacher_h)
        fresh = bearer(client, "t@x.org")
        assert client.post("/auth/logout", headers=teacher_h).status_code == 200  # replay of the dead token
        assert client.get("/auth/me", headers=fresh).status_code == 200


class TestPasswordResetAndDeletion:
    def test_password_reset_signs_the_user_out_everywhere(self, client, admin_h, teacher_h):
        r = client.post("/auth/reset-password", headers=admin_h, json={"email": "t@x.org", "new_password": "a-brand-new-pass-9"})
        assert r.status_code == 200
        assert client.get("/auth/me", headers=teacher_h).status_code == 401
        fresh = bearer(client, "t@x.org", "a-brand-new-pass-9")
        assert client.get("/auth/me", headers=fresh).status_code == 200

    def test_reset_does_not_touch_other_users(self, client, admin_h, teacher_h):
        other = make_user(client, admin_h, "t2@x.org", "teacher", "acme", "acme_lab")
        client.post("/auth/reset-password", headers=admin_h, json={"email": "t@x.org", "new_password": "a-brand-new-pass-9"})
        assert client.get("/auth/me", headers=other).status_code == 200
        assert client.get("/auth/me", headers=admin_h).status_code == 200

    def test_deleted_user_loses_access_immediately(self, client, admin_h, teacher_h):
        assert client.delete("/auth/users/t@x.org", headers=admin_h).status_code == 200
        assert client.get("/auth/me", headers=teacher_h).status_code == 401
        assert client.get("/teacher/organizations", headers=teacher_h).status_code == 401

    def test_recreated_user_does_not_inherit_the_old_token(self, client, admin_h, teacher_h):
        client.delete("/auth/users/t@x.org", headers=admin_h)
        new_h = make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")  # same email, new account, version 0 again
        assert client.get("/auth/me", headers=teacher_h).status_code == 401
        assert client.get("/auth/me", headers=new_h).status_code == 200


class TestFreshClaims:
    def test_scope_changes_apply_to_existing_tokens(self, client, db, teacher_h):
        assert client.get("/auth/me", headers=teacher_h).json()["lab_id"] == "acme_lab"
        from models.pg_models import User
        db.query(User).filter_by(email="t@x.org").update({"assigned_lab_id": "acme2_lab"})
        db.commit()
        assert client.get("/auth/me", headers=teacher_h).json()["lab_id"] == "acme2_lab"

    def test_role_change_applies_to_existing_tokens(self, client, db, teacher_h):
        assert client.get("/auth/users", headers=teacher_h).status_code == 403
        from models.pg_models import User
        db.query(User).filter_by(email="t@x.org").update({"role": "admin"})
        db.commit()
        assert client.get("/auth/users", headers=teacher_h).status_code == 200

    def test_tokens_issued_before_the_upgrade_carry_no_version_and_still_work(self, client, db, teacher_h):
        from routes.auth import create_token
        legacy = {"Authorization": "Bearer " + create_token({"email": "t@x.org", "role": "teacher", "org_id": "acme", "lab_id": "acme_lab"})}
        assert client.get("/auth/me", headers=legacy).status_code == 200
        client.post("/auth/logout", headers=teacher_h)  # bump to 1
        assert client.get("/auth/me", headers=legacy).status_code == 401

    def test_token_for_an_unknown_email_is_rejected(self, client):
        from routes.auth import create_token
        ghost = {"Authorization": "Bearer " + create_token({"email": "ghost@x.org", "role": "superadmin", "tv": 0})}
        assert client.get("/auth/me", headers=ghost).status_code == 401

    def test_a_token_with_a_future_version_is_rejected(self, client, admin_h):
        from routes.auth import create_token
        forged = {"Authorization": "Bearer " + create_token({"email": SA_EMAIL, "role": "superadmin", "tv": 99})}
        assert client.get("/auth/me", headers=forged).status_code == 401


class TestMigration0005:
    def test_column_definition(self, db):
        col = {c["name"]: c for c in sa.inspect(db.get_bind()).get_columns("users")}["token_version"]
        assert col["nullable"] is False and "0" in str(col["default"])

    def test_upgrade_keeps_existing_users_at_version_zero_and_downgrade_is_clean(self, app, db):
        from alembic import command
        from models.pg_database import engine
        cfg = alembic_config(TEST_URL)
        db.close()
        engine.dispose()
        try:
            command.downgrade(cfg, "0004")
            assert "token_version" not in {c["name"] for c in sa.inspect(engine).get_columns("users")}
            with engine.begin() as c:
                c.execute(sa.text("INSERT INTO users (email, password, role) VALUES ('old@x.org', 'x', 'teacher')"))
            command.upgrade(cfg, "0005")
            with engine.connect() as c:
                rows = dict(c.execute(sa.text("SELECT email, token_version FROM users")).all())
            assert rows["old@x.org"] == 0 and rows[SA_EMAIL] == 0
        finally:
            command.upgrade(cfg, "head")
            engine.dispose()
