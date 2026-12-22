"""Ownership / scope checks shared by the report, teacher, admin and auth routes.

Scope comes from the JWT (`org_id`, `lab_id`), which is copied from the user's
`assigned_org_id` / `assigned_lab_id` at login.

  superadmin                      -> unrestricted
  admin with no org/lab assigned  -> unrestricted (the original behaviour)
  admin with org and/or lab       -> limited to that org / lab
  teacher with org and/or lab     -> limited to that org / lab
  teacher with nothing assigned   -> no access (fail closed)
"""
from fastapi import HTTPException
from sqlalchemy import false
from models.pg_models import Lab, School, Subject, Batch, Student, Report


def _scope(user: dict):
    return (user.get("org_id") or None, user.get("lab_id") or None)


def unrestricted(user: dict) -> bool:
    role = user.get("role")
    if role == "superadmin":
        return True
    if role == "admin":
        return not any(_scope(user))
    return False


def forbid(detail: str = "You do not have access to this resource"):
    raise HTTPException(status_code=403, detail=detail)


# --- Predicates -------------------------------------------------------------

def lab_ok(db, user: dict, lab_id: str) -> bool:
    if unrestricted(user):
        return True
    org, lab = _scope(user)
    if not org and not lab:
        return False
    row = db.query(Lab).filter_by(lab_id=lab_id).first()
    if not row:
        return False
    if org and row.org_id != org:
        return False
    if lab and row.lab_id != lab:
        return False
    return True


def org_ok(db, user: dict, org_id: str) -> bool:
    """May the user see this organization (and, at most, the part of it they are assigned to)?"""
    if unrestricted(user):
        return True
    org, lab = _scope(user)
    if org:
        return org_id == org
    if lab:
        row = db.query(Lab).filter_by(lab_id=lab).first()
        return bool(row and row.org_id == org_id)
    return False


def org_manage_ok(user: dict, org_id: str) -> bool:
    """May the user rename/delete an organization or add labs to it? Needs org-wide scope."""
    if unrestricted(user):
        return True
    org, lab = _scope(user)
    return user.get("role") == "admin" and bool(org) and not lab and org_id == org


def school_ok(db, user: dict, school_id: str) -> bool:
    if unrestricted(user):
        return True
    row = db.query(School).filter_by(school_id=school_id).first()
    return bool(row) and lab_ok(db, user, row.lab_id)


def subject_ok(db, user: dict, subject_id: str) -> bool:
    if unrestricted(user):
        return True
    row = db.query(Subject).filter_by(subject_id=subject_id).first()
    return bool(row) and school_ok(db, user, row.school_id)


def batch_ok(db, user: dict, batch_id: str) -> bool:
    if unrestricted(user):
        return True
    row = db.query(Batch).filter_by(batch_id=batch_id).first()
    return bool(row) and school_ok(db, user, row.school_id)


def student_ok(db, user: dict, student_id: str) -> bool:
    if unrestricted(user):
        return True
    row = db.query(Student).filter_by(student_id=student_id).first()
    return bool(row) and school_ok(db, user, row.school_id)


def report_ok(user: dict, report: Report) -> bool:
    if unrestricted(user):
        return True
    org, lab = _scope(user)
    if not org and not lab:
        return False
    if org and report.org_id != org:
        return False
    if lab and report.lab_id != lab:
        return False
    return True


# --- Raising variants -------------------------------------------------------

def require_lab(db, user, lab_id):
    if not lab_ok(db, user, lab_id):
        forbid()


def require_org(db, user, org_id):
    if not org_ok(db, user, org_id):
        forbid()


def require_org_manage(user, org_id):
    if not org_manage_ok(user, org_id):
        forbid("Only an organization-level admin can do this")


def require_school(db, user, school_id):
    if not school_ok(db, user, school_id):
        forbid()


def require_subject(db, user, subject_id):
    if not subject_ok(db, user, subject_id):
        forbid()


def require_batch(db, user, batch_id):
    if not batch_ok(db, user, batch_id):
        forbid()


def require_student(db, user, student_id):
    if not student_ok(db, user, student_id):
        forbid()


def require_report(user, report):
    if not report_ok(user, report):
        forbid()


def require_unrestricted(user, detail="Only an unrestricted admin can do this"):
    if not unrestricted(user):
        forbid(detail)


# --- Query helpers ----------------------------------------------------------

def scope_reports(query, user: dict):
    """Restrict a Report query to what the user may see."""
    if unrestricted(user):
        return query
    org, lab = _scope(user)
    if not org and not lab:
        return query.filter(false())
    if org:
        query = query.filter(Report.org_id == org)
    if lab:
        query = query.filter(Report.lab_id == lab)
    return query


def allowed_lab_ids(db, user: dict):
    """None = unrestricted, otherwise the list of lab_ids the user may touch."""
    if unrestricted(user):
        return None
    return [l.lab_id for l in db.query(Lab).all() if lab_ok(db, user, l.lab_id)]


def allowed_school_ids(db, user: dict):
    """None = unrestricted, otherwise the list of school_ids the user may touch."""
    labs = allowed_lab_ids(db, user)
    if labs is None:
        return None
    if not labs:
        return []
    return [s.school_id for s in db.query(School).filter(School.lab_id.in_(labs)).all()]


def check_report_target(db, user: dict, data):
    """Validate the org/lab/school/batch a report is being written for.

    The client supplies these ids, so they are checked against the database instead of trusted.
    """
    school = db.query(School).filter_by(school_id=data.school_id).first()
    if not school:
        raise HTTPException(status_code=400, detail=f"School '{data.school_id}' does not exist")
    lab = db.query(Lab).filter_by(lab_id=school.lab_id).first()
    if school.lab_id != data.lab_id or (data.org_id and lab and lab.org_id != data.org_id):
        raise HTTPException(status_code=400, detail="org/lab/school do not match")
    if not lab_ok(db, user, school.lab_id):
        forbid()
    data.org_id = lab.org_id if lab else data.org_id  # always store the real org
    student = db.query(Student).filter_by(student_id=data.student_id).first()
    if not student or student.school_id != data.school_id:
        raise HTTPException(status_code=400, detail="Student does not belong to this school")
    if not db.query(Subject).filter_by(subject_id=data.subject_id, school_id=data.school_id).first():
        raise HTTPException(status_code=400, detail="Subject does not belong to this school")
    if data.batch_id:
        batch = db.query(Batch).filter_by(batch_id=data.batch_id).first()
        if not batch or batch.school_id != data.school_id:
            raise HTTPException(status_code=400, detail="Batch does not belong to this school")
