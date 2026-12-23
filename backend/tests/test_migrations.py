"""Alembic migrations on throwaway databases."""
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.util.exc import CommandError

from conftest import alembic_config


@pytest.fixture
def migrate(monkeypatch, temp_db):
    """Returns (url, run) where run(fn) executes an alembic command against a fresh, empty database."""
    url = temp_db()
    cfg = alembic_config(url)

    def run(fn, *args):
        monkeypatch.setenv("POSTGRES_URL", url)  # alembic/env.py reads the target from the environment
        return fn(cfg, *args)
    return url, run


def tables(url):
    eng = sa.create_engine(url)
    with eng.connect() as c:
        names = set(sa.inspect(c).get_table_names())
    eng.dispose()
    return names


def scalar(url, q):
    eng = sa.create_engine(url)
    with eng.connect() as c:
        v = c.execute(sa.text(q)).scalar()
    eng.dispose()
    return v


def test_upgrade_creates_every_table(migrate):
    url, run = migrate
    run(command.upgrade, "head")
    assert {"organizations", "labs", "schools", "subjects", "batches", "students", "users", "reports",
            "login_attempts", "report_jobs", "rubric_subjects", "rubric_phases", "rubric_questions",
            "rubric_responses", "alembic_version"} <= tables(url)


def test_models_and_migrations_agree(migrate):
    """`alembic check` raises if the models need a migration that has not been written."""
    _, run = migrate
    run(command.upgrade, "head")
    try:
        run(command.check)
    except CommandError as e:  # pragma: no cover
        pytest.fail(f"models and migrations have drifted - write a new migration: {e}")


def test_full_downgrade_and_upgrade_roundtrip(migrate):
    url, run = migrate
    run(command.upgrade, "head")
    run(command.downgrade, "base")
    assert tables(url) <= {"alembic_version"}
    run(command.upgrade, "head")
    assert "reports" in tables(url)


def test_foreign_keys_are_installed(migrate):
    url, run = migrate
    run(command.upgrade, "head")
    assert scalar(url, "select count(*) from pg_constraint where conname like 'fk\\_%' and contype='f'") >= 16


def test_fk_migration_refuses_to_run_over_orphans_and_changes_nothing(migrate):
    url, run = migrate
    run(command.upgrade, "0001")
    eng = sa.create_engine(url)
    with eng.begin() as c:  # a lab whose organization does not exist
        c.execute(sa.text("insert into labs(lab_id,lab_name,org_id) values('l1','L1','missing_org')"))
    eng.dispose()

    with pytest.raises(Exception, match="(?i)orphan|missing_org|foreign"):
        run(command.upgrade, "0002")
    assert scalar(url, "select count(*) from pg_constraint where conname like 'fk\\_%' and contype='f'") == 0
    assert scalar(url, "select version_num from alembic_version") == "0001"
    assert scalar(url, "select count(*) from labs") == 1  # data untouched

    eng = sa.create_engine(url)
    with eng.begin() as c:
        c.execute(sa.text("delete from labs"))
    eng.dispose()
    run(command.upgrade, "head")
    assert scalar(url, "select count(*) from pg_constraint where conname like 'fk\\_%' and contype='f'") >= 16


def test_fk_migration_keeps_existing_rows(migrate):
    url, run = migrate
    run(command.upgrade, "0001")
    eng = sa.create_engine(url)
    with eng.begin() as c:
        c.execute(sa.text("insert into organizations(org_id,org_name) values('o','O')"))
        c.execute(sa.text("insert into labs(lab_id,lab_name,org_id) values('l','L','o')"))
    eng.dispose()
    run(command.upgrade, "head")
    assert scalar(url, "select count(*) from labs") == 1


def test_app_refuses_to_start_on_an_outdated_schema(migrate, monkeypatch):
    url, run = migrate
    run(command.upgrade, "0002")  # one revision behind head
    import main
    monkeypatch.setattr(main, "engine", sa.create_engine(url))
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        main.ensure_schema_current()


def test_app_refuses_to_start_on_an_empty_database(migrate, monkeypatch):
    url, _ = migrate
    import main
    monkeypatch.setattr(main, "engine", sa.create_engine(url))
    with pytest.raises(RuntimeError, match="alembic"):
        main.ensure_schema_current()


def test_app_accepts_a_current_schema(migrate, monkeypatch):
    url, run = migrate
    run(command.upgrade, "head")
    import main
    monkeypatch.setattr(main, "engine", sa.create_engine(url))
    main.ensure_schema_current()
