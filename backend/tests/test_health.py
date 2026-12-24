"""/health: used by the container healthcheck and the load balancer."""


def test_health_is_public_and_reports_ok(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_health_is_503_when_the_database_is_unreachable(client, monkeypatch):
    from models import pg_database

    def broken(*a, **k):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(pg_database.engine, "connect", broken)
    r = client.get("/health")
    assert r.status_code == 503 and "unavailable" in r.json()["status"]
