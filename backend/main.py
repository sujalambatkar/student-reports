from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.migration import MigrationContext
from fastapi.middleware.cors import CORSMiddleware
from models.pg_database import engine
from routes import teacher, admin, report
from routes.auth import router as auth_router, seed_superadmin
from config import parse_cors_origins
from dotenv import load_dotenv
import os

load_dotenv()

def ensure_schema_current():
    """The schema is managed by Alembic. Refuse to start against a missing/outdated schema
    instead of silently creating or altering tables."""
    cfg = Config(os.path.join(os.path.dirname(os.path.abspath(__file__)), "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(os.path.abspath(__file__)), "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    if current != head:
        raise RuntimeError(
            f"Database schema is at revision {current!r} but the code expects {head!r}.\n"
            "  New/empty database : alembic upgrade head\n"
            "  Existing database that predates migrations : alembic stamp 0001 && alembic upgrade head\n"
            "  (run these from the backend folder)"
        )


ensure_schema_current()

# Seed superadmin user only
seed_superadmin()

app = FastAPI()


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    """A database constraint (foreign key / unique) rejected the write: report it as a client error."""
    msg = str(getattr(exc, "orig", exc))
    if "foreign key" in msg.lower():
        detail = ("This change references something that does not exist, or it would remove "
                  "something that is still in use (for example an organization or lab that users are assigned to).")
    else:
        detail = "This change conflicts with existing data."
    return JSONResponse(status_code=409, content={"detail": detail})

CORS_ORIGINS = parse_cors_origins()

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

app.include_router(teacher.router, prefix="/teacher", tags=["Teacher"])
app.include_router(admin.router, prefix="/admin", tags=["Admin"])
app.include_router(report.router, prefix="/report", tags=["Report"])
app.include_router(auth_router, prefix="/auth")

@app.get("/")
def root():
    return {"message": "Student Report API is running!"}


@app.get("/health")
def health():
    """Liveness and database check for the container healthcheck / load balancer. No auth, returns no data."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "database unavailable"})
    return {"status": "ok"}
