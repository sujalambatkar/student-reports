"""Settings shared by main.py and routes/auth.py (kept in one place so they can't disagree)."""
import os
from urllib.parse import urlsplit


def parse_cors_origins(raw: str | None = None) -> list[str]:
    """CORS_ORIGINS is a comma-separated list of exact frontend origins, e.g. "https://app.example.com".

    Browsers send the Origin header without a path or trailing slash, and CORS compares it as an exact string, so
    "https://app.example.com/" would never match. Whitespace and trailing slashes are tolerated here; anything that
    cannot work (wildcard, missing scheme, a path) stops startup with a clear message instead of failing in the browser.
    """
    if raw is None:
        raw = os.getenv("CORS_ORIGINS", "http://localhost:3000")
    origins = []
    for item in raw.split(","):
        item = item.strip().rstrip("/")
        if not item:
            continue
        if item == "*":
            raise RuntimeError("CORS_ORIGINS=* cannot be used: the session cookie requires explicit origins "
                               "(browsers reject a wildcard on credentialed requests). List the frontend origin(s).")
        parts = urlsplit(item)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path or parts.query or parts.fragment:
            raise RuntimeError(f"CORS_ORIGINS entry {item!r} must look like https://app.example.com "
                               "(scheme and host[:port] only, no path).")
        if item not in origins:
            origins.append(item)
    if not origins:
        raise RuntimeError("CORS_ORIGINS is empty: list the frontend origin(s), e.g. https://app.example.com")
    return origins


def database_url(raw: str | None = None) -> str:
    """POSTGRES_URL for SQLAlchemy. Only the psycopg 3 driver is installed, so the common spellings
    "postgresql://..." and "postgres://..." (what RDS/Heroku-style tools hand out) are mapped to
    "postgresql+psycopg://..." instead of failing at startup with 'No module named psycopg2'."""
    if raw is None:
        raw = os.getenv("POSTGRES_URL")
    if not raw or not raw.strip():
        raise RuntimeError("POSTGRES_URL is not set (put it in backend/.env or the environment)")
    raw = raw.strip()
    for prefix in ("postgresql://", "postgres://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix):]
    return raw
