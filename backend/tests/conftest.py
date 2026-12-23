"""Test setup.

The suite runs the real app in-process (FastAPI TestClient) against a THROWAWAY PostgreSQL database that is
created, migrated with Alembic and dropped by this file. It never reads backend/.env and can never touch the
real database: POSTGRES_URL is overwritten before the app is imported.

Which Postgres:
* TEST_DATABASE_URL  - an existing, EMPTY database to use as is (e.g. a CI service container), or
* TEST_ADMIN_URL     - a role that may CREATE DATABASE (default: postgresql+psycopg://localhost/postgres, i.e. the
                       current OS user); a database named reports_test_<random> is created and dropped.
"""
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SA_EMAIL = "root@example.org"
SA_PASSWORD = "superadmin-test-pass-1"

_created_db = None
_admin_url = os.getenv("TEST_ADMIN_URL", "postgresql+psycopg://localhost/postgres")


def _setup_database() -> str:
    global _created_db
    explicit = os.getenv("TEST_DATABASE_URL")
    if explicit:
        return explicit
    name = f"reports_test_{uuid.uuid4().hex[:8]}"
    try:
        eng = sa.create_engine(_admin_url, isolation_level="AUTOCOMMIT")
        with eng.connect() as c:
            c.execute(sa.text(f'CREATE DATABASE "{name}"'))
        eng.dispose()
    except Exception as e:  # pragma: no cover
        pytest.exit(
            "Cannot create a throwaway test database. Set TEST_ADMIN_URL to a role that can CREATE DATABASE, "
            f"or TEST_DATABASE_URL to an empty database.\n{e}", returncode=2)
    _created_db = name
    return str(make_url(_admin_url).set(database=name).render_as_string(hide_password=False))


TEST_URL = _setup_database()
# Must happen before any app module is imported (they read the environment at import time)
os.environ["POSTGRES_URL"] = TEST_URL
os.environ["SECRET_KEY"] = "t" * 64
os.environ["SUPERADMIN_EMAIL"] = SA_EMAIL
os.environ["SUPERADMIN_PASSWORD"] = SA_PASSWORD
assert "test" in make_url(TEST_URL).database, "refusing to run: database name must contain 'test'"


def alembic_config(url: str):
    from alembic.config import Config
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def pytest_sessionfinish(session, exitstatus):
    if _created_db:
        try:
            from models.pg_database import engine
            engine.dispose()
        except Exception:
            pass
        eng = sa.create_engine(_admin_url, isolation_level="AUTOCOMMIT")
        with eng.connect() as c:
            c.execute(sa.text(f'DROP DATABASE IF EXISTS "{_created_db}" WITH (FORCE)'))
        eng.dispose()


@pytest.fixture(scope="session")
def app():
    from alembic import command
    command.upgrade(alembic_config(TEST_URL), "head")
    import main
    from routes.auth import pwd_context
    pwd_context.update(bcrypt__rounds=4)  # tests only: cheap hashing keeps the suite fast
    return main.app


@pytest.fixture(scope="session")
def tables(app):
    from models.pg_database import engine
    names = [t for t in sa.inspect(engine).get_table_names() if t != "alembic_version"]
    return names


@pytest.fixture(autouse=True)
def clean_db(app, tables):
    """Every test starts from an empty database containing only the seeded superadmin."""
    from models.pg_database import engine
    from routes.auth import seed_superadmin
    with engine.begin() as c:
        c.execute(sa.text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))
    seed_superadmin()
    yield


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app)


@pytest.fixture
def db():
    from models.pg_database import SessionLocal
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def admin_h(client):
    """Auth headers of the superadmin."""
    from helpers import auth
    return auth(client, SA_EMAIL, SA_PASSWORD)


@pytest.fixture
def world(db):
    """Three labs: acme (org acme), acme2 (a second lab in the SAME org) and beta (org beta). Each has
    school > subject > batch > 3 students. Plus a rubric for 'robotics foundation'."""
    from models.pg_models import (Organization, Lab, School, Subject, Batch, Student,
                                  RubricSubject, RubricPhase, RubricQuestion, RubricResponse)
    ns = SimpleNamespace()
    for key, org in (("acme", "acme"), ("acme2", "acme"), ("beta", "beta")):
        o = Organization(org_id=org, org_name=org.title())
        l = Lab(lab_id=f"{key}_lab", lab_name=f"{key} lab", org_id=org)
        sc = School(school_id=f"{key}_school", school_name=f"{key.title()} School", lab_id=l.lab_id, medium="english")
        su = Subject(subject_id=f"{key}_subject", subject_name="robotics foundation", school_id=sc.school_id, academic_year="2025-26")
        b = Batch(batch_id=f"{key}_batch", batch_name=f"{key.title()} Batch", school_id=sc.school_id,
                  subject_id=su.subject_id, academic_year="2025-26")
        if not db.query(Organization).filter_by(org_id=org).first():
            db.add(o); db.flush()
        db.add(l); db.flush()
        db.add(sc); db.flush()
        db.add(su); db.flush()
        db.add(b); db.flush()
        students = [Student(student_id=f"{key.upper()}-00{i}", student_name=f"{key.title()} Kid {i}", school_id=sc.school_id,
                            academic_year="2025-26", subject_id=su.subject_id, batch_id=b.batch_id) for i in (1, 2, 3)]
        db.add_all(students)
        setattr(ns, key, SimpleNamespace(org=org, lab=l.lab_id, school=sc.school_id, subject=su.subject_id,
                                         batch=b.batch_id, students=[s.student_id for s in students]))
    rs = RubricSubject(subject_name="robotics foundation", has_phases=True)
    ph = RubricPhase(subject=rs, phase_name="Phase 1")
    q = RubricQuestion(phase=ph, dimension="Understanding", question_key="Is it Q1", multi_select=False)
    q.responses = [RubricResponse(response="Yes", score=3), RubricResponse(response="No", score=0)]
    db.add(rs)
    db.commit()
    return ns


@pytest.fixture
def temp_db():
    """Factory for extra empty databases (migration tests). Dropped afterwards. Skips if no admin connection."""
    created = []

    def make() -> str:
        name = f"reports_test_{uuid.uuid4().hex[:8]}"
        try:
            eng = sa.create_engine(_admin_url, isolation_level="AUTOCOMMIT")
            with eng.connect() as c:
                c.execute(sa.text(f'CREATE DATABASE "{name}"'))
            eng.dispose()
        except Exception as e:
            pytest.skip(f"cannot create a database (set TEST_ADMIN_URL): {e}")
        created.append(name)
        return str(make_url(_admin_url).set(database=name).render_as_string(hide_password=False))

    yield make
    eng = sa.create_engine(_admin_url, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        for name in created:
            c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    eng.dispose()
