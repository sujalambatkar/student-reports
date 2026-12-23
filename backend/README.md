# Backend

FastAPI + PostgreSQL. The database schema is managed with **Alembic** (`alembic/versions/`).
The app does not create or alter tables itself: on startup it checks that the database is at the
latest migration and refuses to start otherwise.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # fill in POSTGRES_URL, SECRET_KEY, SUPERADMIN_*
```

## Database

| Situation | Command (run from this folder) |
|---|---|
| New, empty database | `alembic upgrade head` |
| Existing database that predates migrations (has the tables, no `alembic_version`) | `alembic stamp 0001 && alembic upgrade head` |
| Restore a SQL dump, then bring it current | load the dump, then `alembic stamp 0001 && alembic upgrade head` (or just `upgrade head` if the dump already has `alembic_version`) |
| Make a schema change | edit `models/pg_models.py`, run `alembic revision --autogenerate -m "what changed"`, **read and fix the generated file** (name constraints, protect data), then `alembic upgrade head` |
| Undo the last migration | `alembic downgrade -1` |

Run `alembic upgrade head` as a deploy step *before* starting the app, once per release (not from every
worker). Back up the database first.

Migration `0002` adds foreign keys. It refuses to run, changing nothing, if any row references an id
that does not exist, and tells you which rows. Deleting an organization/lab cascades to everything under
it (schools, subjects, batches, students, reports) but is refused while users are assigned to it.

The leftover `rubrics` table (from the old Mongo-era storage) is not managed by the app or by migrations.

## Run

```bash
.venv/bin/uvicorn main:app --port 8000
```


## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

150 tests, about 15 seconds. They run the real app in-process against a **throwaway PostgreSQL database** that the test setup creates, migrates with Alembic and drops (`tests/conftest.py`). `backend/.env` is never read and the real database is never touched.

- By default it connects to Postgres as the current OS user (`postgresql+psycopg://localhost/postgres`) and creates `reports_test_<random>`. Use `TEST_ADMIN_URL` for a role that may `CREATE DATABASE`.
- Or point `TEST_DATABASE_URL` at an existing **empty** database (for example a CI service container); the migration tests that need extra databases are skipped without `TEST_ADMIN_URL`.
- The database name must contain `test`, or the run refuses to start.

What is covered: login throttling and password rules, ownership/scope checks on every role, foreign keys and cascades, PDF storage and drafts, bulk import (all-or-nothing, row isolation), pagination limits, background PDF jobs including dead-job handling, and the Alembic migrations (upgrade, downgrade, orphan refusal, drift between models and migrations).

When you change the models, write a migration; `test_models_and_migrations_agree` fails until you do.
