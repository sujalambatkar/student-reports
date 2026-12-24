import pytest
from config import database_url, parse_cors_origins


class TestParseCorsOrigins:
    def test_single_and_multiple(self):
        assert parse_cors_origins("https://app.example.com") == ["https://app.example.com"]
        assert parse_cors_origins("http://localhost:3000,https://app.example.com") == \
            ["http://localhost:3000", "https://app.example.com"]

    def test_whitespace_trailing_slash_blanks_and_duplicates_are_tolerated(self):
        assert parse_cors_origins(" https://a.example/ , https://b.example,, https://a.example ") == \
            ["https://a.example", "https://b.example"]

    def test_default_is_localhost(self, monkeypatch):
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        assert parse_cors_origins() == ["http://localhost:3000"]

    def test_reads_the_environment(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "https://x.example/")
        assert parse_cors_origins() == ["https://x.example"]

    def test_wildcard_is_refused(self):
        with pytest.raises(RuntimeError, match="cannot be used"):
            parse_cors_origins("*")
        with pytest.raises(RuntimeError, match="cannot be used"):
            parse_cors_origins("https://a.example,*")

    @pytest.mark.parametrize("bad", ["app.example.com", "ftp://a.example", "https://a.example/app", "https://", "localhost:3000"])
    def test_malformed_entries_are_refused(self, bad):
        with pytest.raises(RuntimeError, match="must look like"):
            parse_cors_origins(bad)

    @pytest.mark.parametrize("empty", ["", " , ,"])
    def test_empty_is_refused(self, empty):
        with pytest.raises(RuntimeError, match="empty"):
            parse_cors_origins(empty)

    def test_cookie_settings_use_the_same_parser(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "https://a.example/ , http://localhost:3000")
        monkeypatch.delenv("COOKIE_SECURE", raising=False)
        from routes.auth import _cookie_settings
        assert _cookie_settings()["secure"] is True
        monkeypatch.setenv("CORS_ORIGINS", "*")
        with pytest.raises(RuntimeError):
            _cookie_settings()


class TestDatabaseUrl:
    @pytest.mark.parametrize("raw,expected", [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
        ("postgres://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("  postgresql://u:p@host/db  ", "postgresql+psycopg://u:p@host/db"),
    ])
    def test_spellings_map_to_the_installed_driver(self, raw, expected):
        assert database_url(raw) == expected

    def test_reads_the_environment(self, monkeypatch):
        monkeypatch.setenv("POSTGRES_URL", "postgresql://u@h/db")
        assert database_url() == "postgresql+psycopg://u@h/db"

    @pytest.mark.parametrize("raw", ["", "   ", None])
    def test_missing_url_is_refused_with_a_clear_message(self, raw, monkeypatch):
        monkeypatch.delenv("POSTGRES_URL", raising=False)
        with pytest.raises(RuntimeError, match="POSTGRES_URL is not set"):
            database_url(raw)
