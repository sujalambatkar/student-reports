"""Browser sessions: httpOnly cookie, CSRF defence, logout, and the cookie configuration rules."""
import pytest
from conftest import SA_EMAIL, SA_PASSWORD
from helpers import PASSWORD, make_user

XHR = {"X-Requested-With": "XMLHttpRequest"}


def browser_login(client, email=SA_EMAIL, password=SA_PASSWORD):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r


class TestLogin:
    def test_login_sets_an_httponly_cookie_and_keeps_the_token_out_of_the_body(self, client):
        r = browser_login(client)
        assert "token" not in r.json()
        assert r.json()["role"] == "superadmin"
        cookie = r.headers["set-cookie"].lower()
        assert cookie.startswith("access_token=")
        assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
        assert "max-age=28800" in cookie  # 8 hours, same as the token

    def test_bearer_clients_can_still_ask_for_the_token(self, client):
        r = client.post("/auth/login", json={"email": SA_EMAIL, "password": SA_PASSWORD}, headers={"X-Auth-Mode": "bearer"})
        assert r.json()["token"]

    def test_failed_login_sets_no_cookie(self, client):
        r = client.post("/auth/login", json={"email": SA_EMAIL, "password": "wrong-password-1"})
        assert r.status_code == 401 and "set-cookie" not in r.headers


class TestCookieAuth:
    def test_cookie_authenticates_reads_without_any_extra_header(self, client):
        browser_login(client)
        assert client.get("/auth/me").json()["role"] == "superadmin"
        assert client.get("/auth/users").status_code == 200

    def test_writes_with_a_cookie_need_the_csrf_header(self, client, world):
        browser_login(client)
        body = {"email": "t@x.org", "password": PASSWORD, "role": "teacher", "org_id": "acme", "lab_id": "acme_lab"}
        r = client.post("/auth/create-user", json=body)
        assert r.status_code == 403 and "X-Requested-With" in r.text
        assert client.post("/auth/create-user", json=body, headers={"X-Requested-With": "wrong"}).status_code == 403
        assert client.post("/auth/create-user", json=body, headers=XHR).status_code == 200

    @pytest.mark.parametrize("method,path", [("PUT", "/admin/labs/acme_lab"), ("DELETE", "/admin/schools/acme_school"),
                                              ("POST", "/report/save-draft"), ("POST", "/admin/organizations")])
    def test_every_state_changing_method_is_protected(self, client, world, method, path):
        browser_login(client)
        assert client.request(method, path, json={}).status_code == 403

    def test_file_uploads_are_protected_too(self, client, world):
        """multipart forms are 'simple' cross-site requests, the classic CSRF vector"""
        browser_login(client)
        files = {"file": ("x.csv", b"a,b\n1,2\n")}
        assert client.post("/admin/bulk-import", files=files).status_code == 403
        assert client.post("/admin/bulk-import", files=files, headers=XHR).status_code == 200

    def test_bearer_header_needs_no_csrf_header(self, client, admin_h, world):
        r = client.post("/auth/create-user", headers=admin_h,
                        json={"email": "t@x.org", "password": PASSWORD, "role": "teacher", "org_id": "acme", "lab_id": "acme_lab"})
        assert r.status_code == 200

    def test_a_garbage_or_missing_session_is_401(self, client):
        assert client.get("/auth/me").status_code == 401
        client.cookies.set("access_token", "not-a-jwt")
        assert client.get("/auth/me").status_code == 401
        assert client.post("/auth/create-user", json={}, headers=XHR).status_code == 401

    def test_roles_are_still_enforced_for_cookie_sessions(self, client, admin_h, world):
        make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        browser_login(client, "t@x.org", PASSWORD)
        assert client.get("/admin/labs").status_code == 403
        assert client.get("/teacher/organizations").status_code == 200

    def test_two_browsers_do_not_share_a_session(self, client, app, admin_h, world):
        from fastapi.testclient import TestClient
        make_user(client, admin_h, "t@x.org", "teacher", "acme", "acme_lab")
        other = TestClient(app)
        browser_login(client)
        assert other.get("/auth/me").status_code == 401


class TestLogout:
    def test_logout_expires_the_cookie_and_ends_the_session(self, client):
        browser_login(client)
        assert client.get("/auth/me").status_code == 200
        r = client.post("/auth/logout")
        assert r.status_code == 200
        header = r.headers["set-cookie"].lower()
        assert "access_token=" in header and ("max-age=0" in header or "expires=" in header)
        assert client.get("/auth/me").status_code == 401

    def test_logout_without_a_session_is_harmless(self, client):
        assert client.post("/auth/logout").status_code == 200


class TestCors:
    def test_allowed_origin_may_send_credentials(self, client):
        r = client.options("/auth/login", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "content-type,x-requested-with"})
        assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
        assert r.headers["access-control-allow-credentials"] == "true"
        assert "x-requested-with" in r.headers["access-control-allow-headers"].lower()

    def test_other_origins_get_no_cors_permission(self, client):
        r = client.options("/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "x-requested-with"})
        assert "access-control-allow-origin" not in r.headers


class TestCookieConfiguration:
    def settings(self, monkeypatch, **env):
        for k in ("CORS_ORIGINS", "COOKIE_SECURE", "COOKIE_SAMESITE", "COOKIE_DOMAIN"):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        from routes.auth import _cookie_settings
        return _cookie_settings()

    def test_defaults_for_local_development(self, monkeypatch):
        c = self.settings(monkeypatch)
        assert c["httponly"] is True and c["secure"] is False and c["samesite"] == "lax"

    def test_https_origins_make_the_cookie_secure_automatically(self, monkeypatch):
        assert self.settings(monkeypatch, CORS_ORIGINS="https://app.example.com")["secure"] is True
        assert self.settings(monkeypatch, CORS_ORIGINS="http://localhost:3000,https://app.example.com")["secure"] is True

    def test_secure_can_be_forced_either_way(self, monkeypatch):
        assert self.settings(monkeypatch, COOKIE_SECURE="true")["secure"] is True
        assert self.settings(monkeypatch, CORS_ORIGINS="https://a.example", COOKIE_SECURE="false")["secure"] is False

    def test_samesite_none_requires_secure(self, monkeypatch):
        with pytest.raises(RuntimeError, match="requires COOKIE_SECURE"):
            self.settings(monkeypatch, COOKIE_SAMESITE="none")
        assert self.settings(monkeypatch, COOKIE_SAMESITE="none", COOKIE_SECURE="true")["samesite"] == "none"

    def test_invalid_samesite_is_refused(self, monkeypatch):
        with pytest.raises(RuntimeError, match="COOKIE_SAMESITE"):
            self.settings(monkeypatch, COOKIE_SAMESITE="sometimes")

    def test_domain_is_passed_through(self, monkeypatch):
        assert self.settings(monkeypatch, COOKIE_DOMAIN=".example.com")["domain"] == ".example.com"
