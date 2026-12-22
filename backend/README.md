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
