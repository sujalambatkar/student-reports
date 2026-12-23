from fastapi import APIRouter, HTTPException, Depends, Request, Response, Query
from routes.pagination import capped
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from models.pg_database import get_db
from models.pg_models import User, Lab, Organization, LoginAttempt
from pydantic import BaseModel
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
import os
from routes.access import unrestricted

router = APIRouter()

# --- Config ---
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY environment variable is not set")
if len(SECRET_KEY) < 32 or SECRET_KEY.startswith("replace_with"):
    raise RuntimeError(
        "SECRET_KEY is too short or still the placeholder. Generate one with: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 8

# Brute-force throttle: failed logins are recorded in the DB (works across workers/restarts)
LOGIN_WINDOW = timedelta(minutes=15)
MAX_FAILS_PER_EMAIL = 5     # then that email is locked for the rest of the window
MAX_FAILS_PER_IP = 30       # many different emails from one address
MIN_PASSWORD_LENGTH = 12

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer()

# --- Models ---
class LoginRequest(BaseModel):
    email: str
    password: str

class CreateUserRequest(BaseModel):
    email: str
    password: str
    role: str
    org_id: str = ""
    lab_id: str = ""

# --- Helpers ---
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)

def create_token(data: dict) -> str:
    payload = data.copy()
    payload["exp"] = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> dict:
    return decode_token(credentials.credentials)

def require_superadmin(user: dict = Depends(get_current_user)):
    if user.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin access required")
    return user

def require_admin_or_above(user: dict = Depends(get_current_user)):
    if user.get("role") not in ["superadmin", "admin"]:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

def require_any_role(user: dict = Depends(get_current_user)):
    if user.get("role") not in ["superadmin", "admin", "teacher"]:
        raise HTTPException(status_code=403, detail="Access denied")
    return user

# --- Seed Superadmin ---
_WEAK_PASSWORDS = {"changethis123", "strongpassword@2026", "password", "admin123", "yourpassword"}

def _superadmin_credential_problem(email: str, password: str):
    """Why these credentials must not be used to create the first superadmin, or None if fine."""
    if not email or "@" not in email or email.lower().endswith(("@app.com", "@yourdomain.com")):
        return "set SUPERADMIN_EMAIL to a real email address in the environment (.env)."
    if not password:
        return "set SUPERADMIN_PASSWORD in the environment (.env); there is no default."
    if len(password) < 12 or password.lower() in _WEAK_PASSWORDS or "replace_with" in password.lower():
        return "SUPERADMIN_PASSWORD must be at least 12 characters and not a known/placeholder password."
    if len(password.encode()) > 72:
        return "SUPERADMIN_PASSWORD must be at most 72 bytes (bcrypt limit)."
    return None

def seed_superadmin():
    from models.pg_database import SessionLocal
    db = SessionLocal()
    try:
        existing = db.query(User).filter_by(role="superadmin").first()
        if existing:
            return
        email = os.getenv("SUPERADMIN_EMAIL", "").strip()
        password = os.getenv("SUPERADMIN_PASSWORD", "")
        problem = _superadmin_credential_problem(email, password)
        if problem:
            raise RuntimeError(f"Cannot create the first superadmin: {problem}")
        db.add(User(
            email=email,
            password=hash_password(password),
            role="superadmin",
            created_at=datetime.utcnow().isoformat()
        ))
        db.commit()
        print(f"Superadmin created: {email}")
    finally:
        db.close()

# --- Routes ---
# bcrypt hash of a random string: verified when the email is unknown so response time doesn't reveal which emails exist
_DUMMY_HASH = pwd_context.hash("not-a-real-password")

def _too_many_failures(db: Session, email: str, ip: str) -> bool:
    since = datetime.utcnow() - LOGIN_WINDOW
    by_email = db.query(LoginAttempt).filter(LoginAttempt.email == email, LoginAttempt.attempted_at >= since).count()
    by_ip = db.query(LoginAttempt).filter(LoginAttempt.ip == ip, LoginAttempt.attempted_at >= since).count()
    return by_email >= MAX_FAILS_PER_EMAIL or by_ip >= MAX_FAILS_PER_IP

@router.post("/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email_key = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"

    if _too_many_failures(db, email_key, ip):
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Try again in 15 minutes.",
            headers={"Retry-After": str(int(LOGIN_WINDOW.total_seconds()))},
        )

    user = db.query(User).filter_by(email=body.email).first()
    ok = verify_password(body.password, user.password if user else _DUMMY_HASH) and user is not None
    if not ok:
        db.add(LoginAttempt(email=email_key, ip=ip))
        # opportunistic cleanup so the table doesn't grow forever
        db.query(LoginAttempt).filter(LoginAttempt.attempted_at < datetime.utcnow() - 24 * LOGIN_WINDOW).delete()
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")

    db.query(LoginAttempt).filter(LoginAttempt.email == email_key).delete()
    db.commit()
    token = create_token({
        "email": user.email, "role": user.role,
        "org_id": user.assigned_org_id or "", "lab_id": user.assigned_lab_id or "",
    })
    return {
        "token": token, "role": user.role, "email": user.email,
        "org_id": user.assigned_org_id or "", "lab_id": user.assigned_lab_id or "",
    }

@router.post("/create-user")
def create_user(body: CreateUserRequest, current_user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user["role"] == "superadmin":
        if body.role not in ["admin", "teacher"]:
            raise HTTPException(status_code=400, detail="Role must be 'admin' or 'teacher'")
    elif current_user["role"] == "admin":
        if body.role != "teacher":
            raise HTTPException(status_code=403, detail="Admins can only create teachers")
    else:
        raise HTTPException(status_code=403, detail="Not authorized to create users")

    if len(body.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if len(body.password.encode()) > 72:
        raise HTTPException(status_code=400, detail="Password must be at most 72 bytes long")

    # Scope of the new user: a restricted admin can only hand out access inside their own scope
    org_id, lab_id = body.org_id, body.lab_id
    if current_user["role"] == "admin" and not unrestricted(current_user):
        scope_org, scope_lab = current_user.get("org_id") or "", current_user.get("lab_id") or ""
        org_id = org_id or scope_org
        lab_id = lab_id or scope_lab
        if (scope_org and org_id != scope_org) or (scope_lab and lab_id != scope_lab):
            raise HTTPException(status_code=403, detail="You can only create users inside your own org/lab")
    if lab_id:
        lab = db.query(Lab).filter_by(lab_id=lab_id).first()
        if not lab or (org_id and lab.org_id != org_id):
            raise HTTPException(status_code=400, detail="Lab does not exist in that organization")
        org_id = org_id or lab.org_id
    elif org_id and not db.query(Organization).filter_by(org_id=org_id).first():
        raise HTTPException(status_code=400, detail="Organization does not exist")
    if body.role == "teacher" and not (org_id or lab_id):
        # A teacher with no org/lab can't access anything, so don't create one by accident
        raise HTTPException(status_code=400, detail="Teachers must be assigned an organization and lab")

    if db.query(User).filter_by(email=body.email).first():
        raise HTTPException(status_code=400, detail="Email already exists")

    db.add(User(
        email=body.email,
        password=hash_password(body.password),
        role=body.role,
        created_by=current_user["email"],
        created_at=datetime.utcnow().isoformat(),
        assigned_org_id=org_id or None,
        assigned_lab_id=lab_id or None,
    ))
    db.commit()
    return {"message": f"{body.role.capitalize()} created successfully", "email": body.email}

@router.get("/users")
def get_users(response: Response, limit: int = Query(500, ge=1, le=500), offset: int = Query(0, ge=0),
              current_user: dict = Depends(require_admin_or_above), db: Session = Depends(get_db)):
    query = db.query(User).order_by(User.id)
    if current_user["role"] == "superadmin":
        pass
    elif unrestricted(current_user):
        query = query.filter(User.role != "superadmin")
    else:
        # Admins tied to an org/lab only see the users they created
        query = query.filter(User.created_by == current_user["email"])
    users = capped(query, response, limit, offset)
    return [u.to_dict() for u in users]

@router.delete("/users/{email}")
def delete_user(email: str, current_user: dict = Depends(require_admin_or_above), db: Session = Depends(get_db)):
    target = db.query(User).filter_by(email=email).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.role == "superadmin":
        raise HTTPException(status_code=403, detail="Cannot delete superadmin")
    if current_user["role"] == "admin" and target.created_by != current_user["email"]:
        raise HTTPException(status_code=403, detail="You can only delete users you created")
    db.delete(target)
    db.commit()
    return {"message": "User deleted"}

@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user

class ResetPasswordRequest(BaseModel):
    email: str
    new_password: str

@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, current_user: dict = Depends(require_admin_or_above), db: Session = Depends(get_db)):
    target = db.query(User).filter_by(email=body.email).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.role == "superadmin":
        raise HTTPException(status_code=403, detail="Cannot reset superadmin password")
    if current_user["role"] == "admin" and target.created_by != current_user["email"]:
        raise HTTPException(status_code=403, detail="You can only reset passwords of users you created")
    if len(body.new_password) < MIN_PASSWORD_LENGTH or len(body.new_password.encode()) > 72:
        raise HTTPException(status_code=400, detail=f"Password must be {MIN_PASSWORD_LENGTH}-72 characters long")
    target.password = hash_password(body.new_password)
    db.query(LoginAttempt).filter(LoginAttempt.email == target.email.lower()).delete()  # lift any lockout
    db.commit()
    return {"message": "Password reset successfully"}
