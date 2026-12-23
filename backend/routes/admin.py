from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Query, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from models.pg_database import get_db
from models.pg_models import (
    Organization, Lab, School, Subject, Batch, Student, Report,
    RubricSubject, RubricPhase, RubricQuestion, RubricResponse, User
)
from routes.auth import require_admin_or_above, get_current_user
from routes.batch_ids import find_batch, new_batch_id
from routes.access import (
    unrestricted, require_unrestricted, org_ok, lab_ok, school_ok, forbid,
    require_lab, require_school, require_subject, require_batch, require_student,
    require_org_manage, allowed_lab_ids, allowed_school_ids,
)
from routes.pagination import LIMIT, OFFSET, PAGE_SIZE_MAX, capped, capped_list, pages_for
from pydantic import BaseModel
from typing import Optional
from io import BytesIO
import pandas as pd
import re

router = APIRouter(dependencies=[Depends(require_admin_or_above)])


def slugify(name: str) -> str:
    return re.sub(r'\s+', '_', name.strip().lower())


def generate_student_id(school_name: str, batch_name: str, db: Session) -> str:
    """Auto-generate student ID in format: SS-{SCHOOL_ABBR}-{BATCH_SHORT}-{NNNN}"""
    # Create school abbreviation from first letters of each word (max 4 chars)
    words = re.sub(r'[^a-zA-Z\s]', '', school_name).strip().split()
    if len(words) >= 2:
        abbr = ''.join(w[0] for w in words[:4]).upper()
    else:
        abbr = school_name[:4].upper().replace(" ", "")

    # Extract short batch identifier (e.g., "G7B" from "Robotics_2025_G7B_B1")
    batch_parts = batch_name.replace("-", "_").split("_")
    grade_part = ""
    for part in batch_parts:
        if re.match(r'^G\d', part, re.IGNORECASE):
            grade_part = part.upper()
            break
    if not grade_part:
        grade_part = batch_parts[-1].upper() if batch_parts else "00"

    # Find next sequence number for this school+batch combo prefix
    prefix = f"SS-{abbr}-{grade_part}-"
    existing = db.query(Student).filter(Student.student_id.like(f"{prefix}%")).count()
    seq = existing + 1

    # Ensure uniqueness
    while True:
        student_id = f"{prefix}{seq:04d}"
        if not db.query(Student).filter_by(student_id=student_id).first():
            return student_id
        seq += 1


class OrgSchema(BaseModel):
    org_id: Optional[str] = None
    org_name: str

class LabSchema(BaseModel):
    lab_id: Optional[str] = None
    lab_name: str
    org_id: str

class SchoolSchema(BaseModel):
    school_id: Optional[str] = None
    school_name: str
    lab_id: str
    medium: str

class SubjectSchema(BaseModel):
    subject_id: Optional[str] = None
    subject_name: str
    school_id: str
    academic_year: str

class StudentSchema(BaseModel):
    student_id: Optional[str] = None
    student_name: str
    school_id: str
    academic_year: str
    subject_id: str
    batch_id: str

class BatchSchema(BaseModel):
    batch_id: Optional[str] = None
    batch_name: str
    school_id: str
    subject_id: str
    academic_year: str


def _ensure_no_assigned_users(db, org_id: str = "", lab_id: str = ""):
    """Users are tied to an org/lab by a RESTRICT foreign key. An admin with no assignment is
    unrestricted, so we never null the assignment out - the users must be reassigned or deleted first."""
    q = db.query(User.email)
    if lab_id:
        q = q.filter(User.assigned_lab_id == lab_id)
    else:
        lab_ids = [l.lab_id for l in db.query(Lab).filter_by(org_id=org_id).all()]
        q = q.filter((User.assigned_org_id == org_id) | (User.assigned_lab_id.in_(lab_ids) if lab_ids else False))
    emails = [e for (e,) in q.limit(5).all()]
    if emails:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete: users are still assigned to it ({', '.join(emails)}). Delete or reassign them first.",
        )


# --- Org Routes ---
@router.get("/organizations")
def get_orgs(response: Response, limit: int = LIMIT, offset: int = OFFSET, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    query = db.query(Organization).order_by(Organization.id)
    if unrestricted(user):
        return [o.to_dict() for o in capped(query, response, limit, offset)]
    return [o.to_dict() for o in capped_list([o for o in query.all() if org_ok(db, user, o.org_id)], response, limit, offset)]

@router.post("/organizations")
def add_org(org: OrgSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_unrestricted(user, "Only an unrestricted admin can create organizations")
    org_id = org.org_id or slugify(org.org_name)
    if db.query(Organization).filter_by(org_id=org_id).first():
        raise HTTPException(status_code=400, detail=f"Organization '{org_id}' already exists")
    db.add(Organization(org_id=org_id, org_name=org.org_name))
    db.commit()
    return {"message": "Organization added successfully"}

@router.put("/organizations/{org_id}")
def update_org(org_id: str, org: OrgSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_org_manage(user, org_id)
    existing = db.query(Organization).filter_by(org_id=org_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Organization not found")
    if org.org_name and org.org_name.strip():
        existing.org_name = org.org_name.strip()
    db.commit()
    return {"message": "Organization updated successfully"}

@router.delete("/organizations/{org_id}")
def delete_org(org_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_org_manage(user, org_id)
    _ensure_no_assigned_users(db, org_id=org_id)
    # Cascade: org → labs → schools → subjects/batches/students/reports
    lab_ids = [l.lab_id for l in db.query(Lab).filter_by(org_id=org_id).all()]
    if lab_ids:
        school_ids = [s.school_id for s in db.query(School).filter(School.lab_id.in_(lab_ids)).all()]
        if school_ids:
            subject_ids = [s.subject_id for s in db.query(Subject).filter(Subject.school_id.in_(school_ids)).all()]
            batch_ids = [b.batch_id for b in db.query(Batch).filter(Batch.school_id.in_(school_ids)).all()]
            if batch_ids:
                db.query(Report).filter(Report.batch_id.in_(batch_ids)).delete(synchronize_session=False)
                db.query(Student).filter(Student.batch_id.in_(batch_ids)).delete(synchronize_session=False)
            if subject_ids:
                db.query(Batch).filter(Batch.subject_id.in_(subject_ids)).delete(synchronize_session=False)
                db.query(Subject).filter(Subject.school_id.in_(school_ids)).delete(synchronize_session=False)
            db.query(School).filter(School.lab_id.in_(lab_ids)).delete(synchronize_session=False)
        db.query(Lab).filter_by(org_id=org_id).delete(synchronize_session=False)
    db.query(Organization).filter_by(org_id=org_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Organization and all related data deleted"}


# --- Lab Routes ---
@router.get("/labs")
def get_labs(response: Response, limit: int = LIMIT, offset: int = OFFSET, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    query = db.query(Lab).order_by(Lab.id)
    ids = allowed_lab_ids(db, user)
    if ids is not None:
        query = query.filter(Lab.lab_id.in_(ids))
    return [l.to_dict() for l in capped(query, response, limit, offset)]

@router.post("/labs")
def add_lab(lab: LabSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_org_manage(user, lab.org_id)
    lab_id = lab.lab_id or slugify(lab.lab_name) + "_lab"
    if db.query(Lab).filter_by(lab_id=lab_id).first():
        raise HTTPException(status_code=400, detail=f"Lab '{lab_id}' already exists")
    if not db.query(Organization).filter_by(org_id=lab.org_id).first():
        raise HTTPException(status_code=400, detail=f"Organization '{lab.org_id}' does not exist")
    db.add(Lab(lab_id=lab_id, lab_name=lab.lab_name, org_id=lab.org_id))
    db.commit()
    return {"message": "Lab added successfully"}

@router.put("/labs/{lab_id}")
def update_lab(lab_id: str, lab: LabSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    existing = db.query(Lab).filter_by(lab_id=lab_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Lab not found")
    require_lab(db, user, lab_id)
    if lab.org_id and lab.org_id != existing.org_id:
        require_org_manage(user, lab.org_id)  # moving a lab into another org
    if lab.lab_name and lab.lab_name.strip():
        existing.lab_name = lab.lab_name.strip()
    if lab.org_id:
        existing.org_id = lab.org_id
    db.commit()
    return {"message": "Lab updated successfully"}

@router.delete("/labs/{lab_id}")
def delete_lab(lab_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_lab(db, user, lab_id)
    _ensure_no_assigned_users(db, lab_id=lab_id)
    # Cascade: lab → schools → subjects/batches/students/reports
    school_ids = [s.school_id for s in db.query(School).filter_by(lab_id=lab_id).all()]
    if school_ids:
        subject_ids = [s.subject_id for s in db.query(Subject).filter(Subject.school_id.in_(school_ids)).all()]
        batch_ids = [b.batch_id for b in db.query(Batch).filter(Batch.school_id.in_(school_ids)).all()]
        if batch_ids:
            db.query(Report).filter(Report.batch_id.in_(batch_ids)).delete(synchronize_session=False)
            db.query(Student).filter(Student.batch_id.in_(batch_ids)).delete(synchronize_session=False)
        if subject_ids:
            db.query(Batch).filter(Batch.subject_id.in_(subject_ids)).delete(synchronize_session=False)
            db.query(Subject).filter(Subject.school_id.in_(school_ids)).delete(synchronize_session=False)
        db.query(School).filter_by(lab_id=lab_id).delete(synchronize_session=False)
    db.query(Lab).filter_by(lab_id=lab_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Lab and all related data deleted"}


# --- School Routes ---
@router.get("/schools")
def get_schools(response: Response, limit: int = LIMIT, offset: int = OFFSET, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    query = db.query(School).order_by(School.id)
    ids = allowed_school_ids(db, user)
    if ids is not None:
        query = query.filter(School.school_id.in_(ids))
    return [s.to_dict() for s in capped(query, response, limit, offset)]

@router.post("/schools")
def add_school(school: SchoolSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_lab(db, user, school.lab_id)
    school_id = school.school_id or slugify(school.school_name)
    if db.query(School).filter_by(school_id=school_id).first():
        raise HTTPException(status_code=400, detail=f"School '{school_id}' already exists")
    if not db.query(Lab).filter_by(lab_id=school.lab_id).first():
        raise HTTPException(status_code=400, detail=f"Lab '{school.lab_id}' does not exist")
    db.add(School(school_id=school_id, school_name=school.school_name, lab_id=school.lab_id, medium=school.medium))
    db.commit()
    return {"message": "School added successfully"}

@router.put("/schools/{school_id}")
def update_school(school_id: str, school: SchoolSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    existing = db.query(School).filter_by(school_id=school_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="School not found")
    require_lab(db, user, existing.lab_id)
    if school.lab_id and school.lab_id != existing.lab_id:
        require_lab(db, user, school.lab_id)  # moving a school into another lab
    if school.school_name and school.school_name.strip():
        existing.school_name = school.school_name.strip()
    if school.lab_id:
        existing.lab_id = school.lab_id
    if school.medium:
        existing.medium = school.medium
    db.commit()
    return {"message": "School updated successfully"}

@router.delete("/schools/{school_id}")
def delete_school(school_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_school(db, user, school_id)
    # Cascade: school → subjects/batches/students/reports
    batch_ids = [b.batch_id for b in db.query(Batch).filter_by(school_id=school_id).all()]
    if batch_ids:
        db.query(Report).filter(Report.batch_id.in_(batch_ids)).delete(synchronize_session=False)
        db.query(Student).filter(Student.batch_id.in_(batch_ids)).delete(synchronize_session=False)
    db.query(Batch).filter_by(school_id=school_id).delete(synchronize_session=False)
    db.query(Subject).filter_by(school_id=school_id).delete(synchronize_session=False)
    db.query(School).filter_by(school_id=school_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "School and all related data deleted"}


# --- Subject Routes ---
@router.get("/subjects")
def get_subjects(response: Response, limit: int = LIMIT, offset: int = OFFSET, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    ids = allowed_school_ids(db, user)
    query = db.query(Subject).order_by(Subject.id)
    if ids is not None:
        query = query.filter(Subject.school_id.in_(ids))
    return [s.to_dict() for s in capped(query, response, limit, offset)]

@router.post("/subjects")
def add_subject(subject: SubjectSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_school(db, user, subject.school_id)
    name = subject.subject_name.strip().lower()
    school_id = subject.school_id
    year = subject.academic_year
    subject_id = subject.subject_id or f"{slugify(name)}_{school_id}_{year.replace('-', '')}"
    if db.query(Subject).filter_by(subject_id=subject_id).first():
        raise HTTPException(status_code=400, detail=f"Subject '{subject_id}' already exists")
    if not db.query(School).filter_by(school_id=school_id).first():
        raise HTTPException(status_code=400, detail=f"School '{school_id}' does not exist")
    db.add(Subject(subject_id=subject_id, subject_name=name, school_id=school_id, academic_year=year))
    db.commit()
    return {"message": "Subject added successfully"}

@router.put("/subjects/{subject_id}")
def update_subject(subject_id: str, subject: SubjectSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_subject(db, user, subject_id)
    existing = db.query(Subject).filter_by(subject_id=subject_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Subject not found")
    if subject.subject_name and subject.subject_name.strip():
        existing.subject_name = subject.subject_name.strip().lower()
    db.commit()
    return {"message": "Subject updated successfully"}

@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_subject(db, user, subject_id)
    # Cascade: subject → batches → students/reports
    batch_ids = [b.batch_id for b in db.query(Batch).filter_by(subject_id=subject_id).all()]
    if batch_ids:
        db.query(Report).filter(Report.batch_id.in_(batch_ids)).delete(synchronize_session=False)
        db.query(Student).filter(Student.batch_id.in_(batch_ids)).delete(synchronize_session=False)
        db.query(Batch).filter_by(subject_id=subject_id).delete(synchronize_session=False)
    db.query(Subject).filter_by(subject_id=subject_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Subject and all related data deleted"}


# --- Batch Routes ---
@router.get("/batches")
def get_batches(response: Response, school_id: str = "", subject_id: str = "", academic_year: str = "", limit: int = LIMIT, offset: int = OFFSET, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    query = db.query(Batch).order_by(Batch.id)
    ids = allowed_school_ids(db, user)
    if ids is not None:
        query = query.filter(Batch.school_id.in_(ids))
    if school_id:
        query = query.filter_by(school_id=school_id)
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    if academic_year:
        query = query.filter_by(academic_year=academic_year)
    return [b.to_dict() for b in capped(query, response, limit, offset)]

@router.post("/batches")
def add_batch(batch: BatchSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_school(db, user, batch.school_id)
    require_subject(db, user, batch.subject_id)
    if not batch.batch_name.strip():
        raise HTTPException(status_code=400, detail="Batch name is required")
    if find_batch(db, batch.school_id, batch.batch_name):
        raise HTTPException(status_code=400, detail=f"This school already has a batch named '{batch.batch_name.strip()}'")
    batch_id = batch.batch_id or new_batch_id(batch.school_id, batch.batch_name)
    if db.query(Batch).filter_by(batch_id=batch_id).first():
        raise HTTPException(status_code=400, detail=f"Batch '{batch_id}' already exists")
    if not db.query(Subject).filter_by(subject_id=batch.subject_id).first():
        raise HTTPException(status_code=400, detail=f"Subject '{batch.subject_id}' does not exist")
    db.add(Batch(batch_id=batch_id, batch_name=batch.batch_name, school_id=batch.school_id, subject_id=batch.subject_id, academic_year=batch.academic_year))
    db.commit()
    return {"message": "Batch added successfully"}

@router.put("/batches/{batch_id}")
def update_batch(batch_id: str, batch: BatchSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_batch(db, user, batch_id)
    existing = db.query(Batch).filter_by(batch_id=batch_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Batch not found")
    if batch.batch_name and batch.batch_name.strip():
        clash = find_batch(db, existing.school_id, batch.batch_name)
        if clash and clash.batch_id != existing.batch_id:
            raise HTTPException(status_code=400, detail=f"This school already has a batch named '{batch.batch_name.strip()}'")
        existing.batch_name = batch.batch_name.strip()
    db.commit()
    return {"message": "Batch updated successfully"}

@router.delete("/batches/{batch_id}")
def delete_batch(batch_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_batch(db, user, batch_id)
    # Cascade: batch → students/reports
    db.query(Report).filter_by(batch_id=batch_id).delete(synchronize_session=False)
    db.query(Student).filter_by(batch_id=batch_id).delete(synchronize_session=False)
    db.query(Batch).filter_by(batch_id=batch_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Batch and all related data deleted"}


# --- Student Routes ---
@router.get("/students")
def get_students(
    org_id: str = "", lab_id: str = "", school_id: str = "", academic_year: str = "", subject_id: str = "",
    batch_id: str = "", search: str = "",
    page: int = Query(1, ge=1), limit: int = Query(50, ge=1, le=PAGE_SIZE_MAX),
    db: Session = Depends(get_db), user: dict = Depends(get_current_user),
):
    """Paged: returns {students, total, page, pages}."""
    query = db.query(Student)
    ids = allowed_school_ids(db, user)
    if ids is not None:
        query = query.filter(Student.school_id.in_(ids))
    if lab_id:
        query = query.filter(Student.school_id.in_(db.query(School.school_id).filter(School.lab_id == lab_id)))
    elif org_id:
        lab_ids = db.query(Lab.lab_id).filter(Lab.org_id == org_id)
        query = query.filter(Student.school_id.in_(db.query(School.school_id).filter(School.lab_id.in_(lab_ids))))
    if school_id:
        query = query.filter_by(school_id=school_id)
    if academic_year:
        query = query.filter_by(academic_year=academic_year)
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    if batch_id:
        query = query.filter_by(batch_id=batch_id)
    if search:
        query = query.filter(Student.student_name.ilike(f"%{search}%"))
    total = query.count()
    rows = query.order_by(Student.batch_id, Student.student_name, Student.id).offset((page - 1) * limit).limit(limit).all()
    return {"students": [s.to_dict() for s in rows], "total": total, "page": page, "pages": pages_for(total, limit)}

@router.post("/students")
def add_student(student: StudentSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_school(db, user, student.school_id)
    require_batch(db, user, student.batch_id)
    require_subject(db, user, student.subject_id)
    batch = db.query(Batch).filter_by(batch_id=student.batch_id).first()
    if not batch:
        raise HTTPException(status_code=400, detail=f"Batch '{student.batch_id}' does not exist")

    # Auto-generate student_id if not provided
    if student.student_id and student.student_id.strip():
        student_id = student.student_id.strip()
        if db.query(Student).filter_by(student_id=student_id).first():
            raise HTTPException(status_code=400, detail=f"Student '{student_id}' already exists")
    else:
        school = db.query(School).filter_by(school_id=student.school_id).first()
        school_name = school.school_name if school else student.school_id
        student_id = generate_student_id(school_name, batch.batch_name, db)

    db.add(Student(
        student_id=student_id,
        student_name=student.student_name,
        school_id=student.school_id,
        academic_year=student.academic_year,
        subject_id=student.subject_id,
        batch_id=student.batch_id,
    ))
    db.commit()
    return {"message": f"Student added successfully (ID: {student_id})", "student_id": student_id}

@router.put("/students/{student_id}")
def update_student(student_id: str, student: StudentSchema, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    existing = db.query(Student).filter_by(student_id=student_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Student not found")
    require_student(db, user, student_id)
    if student.school_id and student.school_id != existing.school_id:
        require_school(db, user, student.school_id)
    if student.batch_id and student.batch_id != existing.batch_id:
        require_batch(db, user, student.batch_id)
    if student.subject_id and student.subject_id != existing.subject_id:
        require_subject(db, user, student.subject_id)
    if student.student_name and student.student_name.strip():
        existing.student_name = student.student_name.strip()
    if student.batch_id:
        if not db.query(Batch).filter_by(batch_id=student.batch_id).first():
            raise HTTPException(status_code=400, detail=f"Batch '{student.batch_id}' does not exist")
        existing.batch_id = student.batch_id
    if student.school_id:
        existing.school_id = student.school_id
    if student.academic_year:
        existing.academic_year = student.academic_year
    if student.subject_id:
        existing.subject_id = student.subject_id
    db.commit()
    return {"message": "Student updated successfully"}

@router.delete("/students/{student_id}")
def delete_student(student_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_student(db, user, student_id)
    db.query(Report).filter_by(student_id=student_id).delete(synchronize_session=False)
    db.query(Student).filter_by(student_id=student_id).delete(synchronize_session=False)
    db.commit()
    return {"message": "Student and related reports deleted"}

# --- Academic Years for Admin ---
@router.get("/academic-years/{school_id}")
def get_admin_academic_years(school_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_school(db, user, school_id)
    rows = db.query(Subject.academic_year).filter_by(school_id=school_id).distinct().all()
    return [r[0] for r in rows]


# --- Stats ---
@router.get("/stats")
def get_stats(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    if not unrestricted(user):
        labs = allowed_lab_ids(db, user)
        schools = allowed_school_ids(db, user)
        return {
            "organizations": len([o for o in db.query(Organization).all() if org_ok(db, user, o.org_id)]),
            "labs": len(labs),
            "schools": len(schools),
            "subjects": db.query(Subject).filter(Subject.school_id.in_(schools)).count() if schools else 0,
            "batches": db.query(Batch).filter(Batch.school_id.in_(schools)).count() if schools else 0,
            "students": db.query(Student).filter(Student.school_id.in_(schools)).count() if schools else 0,
        }
    return {
        "organizations": db.query(Organization).count(),
        "labs": db.query(Lab).count(),
        "schools": db.query(School).count(),
        "subjects": db.query(Subject).count(),
        "batches": db.query(Batch).count(),
        "students": db.query(Student).count(),
    }


# --- Bulk Import ---
@router.post("/bulk-import")
async def bulk_import(
    file: UploadFile = File(...),
    skip_errors: bool = Query(False, description="Import the good rows even if some rows have errors. Default: all-or-nothing."),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """All-or-nothing by default: if any row has an error, nothing is written and every problem is reported,
    so the file can be fixed and re-uploaded. With skip_errors=true the valid rows are imported and the bad ones
    are reported (each row is still atomic: a failing row leaves no half-created org/lab/school/batch behind)."""
    contents = await file.read()
    if len(contents) > 10 * 1024 * 1024:  # 10MB limit
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB.")

    try:
        # Read everything as text and keep empty cells as "" (pandas would otherwise turn them, and
        # values like "NA" or "null", into NaN, which str() renders as the text "nan")
        if (file.filename or "").lower().endswith(".csv"):
            df = pd.read_csv(BytesIO(contents), dtype=str, keep_default_na=False)
        else:
            df = pd.read_excel(BytesIO(contents), dtype=str, keep_default_na=False)
    except Exception as e:
        return {"error": f"Could not read file: {str(e)}"}

    required_columns = ["Organisation", "Student_Name", "School", "Academic_Year", "Batch_Name", "Lab_Location"]
    missing_columns = [col for col in required_columns if col not in df.columns]
    if missing_columns:
        return {"error": f"Missing columns: {', '.join(missing_columns)}. Required: {', '.join(required_columns)}"}

    results = {"organizations": 0, "labs": 0, "schools": 0, "subjects": 0, "batches": 0, "students": 0}
    skipped = []
    errors = []
    generated_ids = []

    # Map of batch name prefixes to full subject names
    subject_map = {
        "robotics": "robotics foundation",
        "iot": "iot",
        "3d": "3d printing",
        "aiot": "aiot",
        "advance": "robotics advance",
    }

    def infer_subject(batch_name: str) -> str:
        """Infer subject from batch name prefix, e.g. Robotics_2025_G7B_B1 → robotics foundation"""
        first_part = batch_name.split("_")[0].lower()
        return subject_map.get(first_part, first_part)

    # One import at a time: student IDs are numbered from a count, so concurrent imports would collide
    db.execute(text("SELECT pg_advisory_xact_lock(7305001)"))

    for index, row in df.iterrows():
        before = dict(results)
        try:
            org_name = str(row.get("Organisation", "")).strip()
            student_name = str(row.get("Student_Name", "")).strip()
            school_name = str(row.get("School", "")).strip()
            academic_year = str(row.get("Academic_Year", "")).strip()
            batch_name = str(row.get("Batch_Name", "")).strip()
            lab_name = str(row.get("Lab_Location", "")).strip()
            # Subject is optional — use column if present, otherwise infer from batch name
            subject_name = str(row.get("Subject", "")).strip() if "Subject" in df.columns else ""
            if not subject_name:
                subject_name = infer_subject(batch_name)

            if not student_name:
                errors.append(f"Row {index + 2}: Missing Student Name")
                continue

            if not org_name or not school_name or not academic_year or not batch_name or not lab_name:
                errors.append(f"Row {index + 2} ({student_name}): Missing required fields")
                continue

            # Normalize academic year format (2025-2026 → 2025-26)
            if len(academic_year) == 9 and "-" in academic_year:
                parts = academic_year.split("-")
                if len(parts[1]) == 4:
                    academic_year = f"{parts[0]}-{parts[1][2:]}"

            # Create org (get or create)
            org_id = org_name.lower().replace(" ", "_")
            lab_id = lab_name.lower().replace(" ", "_").replace(",", "")
            school_id = school_name.lower().replace(" ", "_").replace(",", "")
            if not unrestricted(user):
                # Scoped admins may only import into their own org/lab, and may not
                # attach rows to a school that already belongs to someone else.
                from routes.access import _scope
                scope_org, scope_lab = _scope(user)
                existing_school = db.query(School).filter_by(school_id=school_id).first()
                existing_lab = db.query(Lab).filter_by(lab_id=lab_id).first()
                if (scope_org and org_id != scope_org) or (scope_lab and lab_id != scope_lab) \
                        or (existing_lab and existing_lab.org_id != org_id) \
                        or (existing_school and existing_school.lab_id != lab_id):
                    errors.append(f"Row {index + 2} ({student_name}): outside your assigned org/lab")
                    continue
            with db.begin_nested():  # savepoint: a failing row is undone completely, others are unaffected
                if not db.query(Organization).filter_by(org_id=org_id).first():
                    db.add(Organization(org_id=org_id, org_name=org_name))
                    db.flush()
                    results["organizations"] += 1

                # Create lab
                lab_id = lab_name.lower().replace(" ", "_").replace(",", "")
                lab = db.query(Lab).filter_by(lab_id=lab_id).first()
                if lab and lab.org_id != org_id:
                    raise ValueError(f"lab '{lab_name}' already belongs to a different organisation")
                if not lab:
                    db.add(Lab(lab_id=lab_id, lab_name=lab_name, org_id=org_id))
                    db.flush()
                    results["labs"] += 1

                # Create school
                medium = str(row.get("Medium", "")).strip().lower() if "Medium" in df.columns else "english"
                if not medium:
                    medium = "english"
                school_id = school_name.lower().replace(" ", "_").replace(",", "")
                school = db.query(School).filter_by(school_id=school_id).first()
                if school and school.lab_id != lab_id:
                    raise ValueError(f"school '{school_name}' already belongs to a different lab")
                if not school:
                    db.add(School(school_id=school_id, school_name=school_name, lab_id=lab_id, medium=medium))
                    db.flush()
                    results["schools"] += 1

                # Create subject
                subject_id = subject_name.lower().replace(" ", "_") + "_" + school_id + "_" + academic_year.replace("-", "")
                if not db.query(Subject).filter_by(subject_id=subject_id).first():
                    db.add(Subject(subject_id=subject_id, subject_name=subject_name.lower(), school_id=school_id, academic_year=academic_year))
                    db.flush()
                    results["subjects"] += 1

                # Create batch
                # Batch names are unique per school, so look the batch up by (school, name); another school may use the same name
                batch = find_batch(db, school_id, batch_name)
                if batch and batch.subject_id != subject_id:
                    raise ValueError(f"batch '{batch_name}' already exists in this school for a different subject")
                batch_id = batch.batch_id if batch else new_batch_id(school_id, batch_name)
                if not batch:
                    if db.query(Batch).filter_by(batch_id=batch_id).first():
                        raise ValueError(f"batch id '{batch_id}' is already taken by another school's batch; rename the batch")
                    db.add(Batch(batch_id=batch_id, batch_name=batch_name, school_id=school_id, subject_id=subject_id, academic_year=academic_year))
                    db.flush()
                    results["batches"] += 1

                # Check duplicate by name + batch (same student in same batch)
                existing = db.query(Student).filter_by(student_name=student_name, batch_id=batch_id).first()
                if existing:
                    skipped.append(f"{student_name} ({existing.student_id}) — already exists in batch {batch_name}")
                    continue

                # Auto-generate student ID
                student_id = generate_student_id(school_name, batch_name, db)

                db.add(Student(
                    student_id=student_id,
                    student_name=student_name,
                    school_id=school_id,
                    academic_year=academic_year,
                    subject_id=subject_id,
                    batch_id=batch_id,
                ))
                db.flush()
                generated_ids.append(f"{student_name} → {student_id}")
                results["students"] += 1

        except Exception as e:
            results.update(before)  # this row's savepoint was rolled back, so don't count what it created
            errors.append(f"Row {index + 2}: Unexpected error — {str(e)}")

    if errors and not skip_errors:
        db.rollback()
        return {
            "error": f"Import cancelled: {len(errors)} row(s) have problems. Nothing was imported. "
                     "Fix them and upload again.",
            "errors": errors,
            "skipped": skipped,
            "rolled_back": True,
        }

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        return {
            "error": "Import failed and was rolled back; nothing was imported. "
                     f"The data conflicts with existing records ({str(getattr(e, 'orig', e)).splitlines()[0]}).",
            "rolled_back": True,
        }

    return {
        "message": "Import complete!",
        "imported": results,
        "skipped": skipped,
        "errors": errors,
        "generated_ids": generated_ids,
    }


# --- Rubric Upload (Additive) ---
@router.post("/upload-rubric")
async def upload_rubric(file: UploadFile = File(...), db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    require_unrestricted(user, "Rubrics are shared by every org; only an unrestricted admin can upload them")
    try:
        contents = await file.read()
        if len(contents) > 10 * 1024 * 1024:  # 10MB limit
            raise HTTPException(status_code=400, detail="File too large. Maximum size is 10MB.")
        df = pd.read_excel(BytesIO(contents))
        df.columns = [c.strip() for c in df.columns]

        required_columns = {"Subject", "Phase", "Question_Key", "Dimension", "Response", "Score"}
        if not required_columns.issubset(df.columns):
            raise HTTPException(status_code=400, detail=f"Invalid Excel format. Required columns: {required_columns}")

        added = {"subjects": 0, "phases": 0, "questions": 0, "responses": 0}

        for _, row in df.iterrows():
            subject_name = str(row["Subject"]).strip().lower()
            phase_name = str(row["Phase"]).strip()
            dimension = str(row["Dimension"]).strip()
            question_key = str(row["Question_Key"]).strip()
            response_text = str(row["Response"]).strip()

            if pd.isna(row["Score"]) or pd.isna(row["Subject"]):
                continue
            score = int(row["Score"])

            # Determine has_phases: from Excel column or default (only IoT has phases)
            if "Has_Phases" in df.columns and not pd.isna(row.get("Has_Phases")):
                has_phases = str(row["Has_Phases"]).strip().lower() in ("true", "yes", "1")
            else:
                has_phases = subject_name == "iot"

            # Get or create RubricSubject
            rubric_subject = db.query(RubricSubject).filter_by(subject_name=subject_name).first()
            if not rubric_subject:
                rubric_subject = RubricSubject(subject_name=subject_name, has_phases=has_phases)
                db.add(rubric_subject)
                db.flush()
                added["subjects"] += 1
            else:
                rubric_subject.has_phases = has_phases

            # Get or create RubricPhase
            rubric_phase = db.query(RubricPhase).filter_by(
                subject_id=rubric_subject.id, phase_name=phase_name
            ).first()
            if not rubric_phase:
                rubric_phase = RubricPhase(subject_id=rubric_subject.id, phase_name=phase_name)
                db.add(rubric_phase)
                db.flush()
                added["phases"] += 1

            # Get or create RubricQuestion
            rubric_question = db.query(RubricQuestion).filter_by(
                phase_id=rubric_phase.id, question_key=question_key
            ).first()
            if not rubric_question:
                rubric_question = RubricQuestion(
                    phase_id=rubric_phase.id, dimension=dimension, question_key=question_key
                )
                db.add(rubric_question)
                db.flush()
                added["questions"] += 1

            # Get or create RubricResponse (update score if exists)
            rubric_response = db.query(RubricResponse).filter_by(
                question_id=rubric_question.id, response=response_text
            ).first()
            if rubric_response:
                rubric_response.score = score
            else:
                db.add(RubricResponse(
                    question_id=rubric_question.id, response=response_text, score=score
                ))
                added["responses"] += 1

        db.commit()
        return {"message": "Rubric uploaded successfully (additive)", "added": added}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# --- Download Templates ---
@router.get("/bulk-template")
def download_template():
    from fastapi.responses import StreamingResponse
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Students"

    headers = ["Organisation", "Student_Name", "School", "Academic_Year", "Grade", "Division", "Batch_Name", "Lab_Location"]
    ws.append(headers)

    # Instructions sheet
    ws2 = wb.create_sheet("Instructions")
    ws2.append(["Column", "Required", "Description"])
    ws2.append(["Organisation", "Yes", "Organization name (e.g., Rotary, YUVA Unstopable, SchoolNet Labs)"])
    ws2.append(["Student_Name", "Yes", "Full name of the student"])
    ws2.append(["School", "Yes", "School name (e.g., BHAGINI SAMAJ SCHOOL, PALGHAR)"])
    ws2.append(["Academic_Year", "Yes", "e.g., 2025-2026 or 2025-26 (both accepted)"])
    ws2.append(["Grade", "Optional", "Grade/class number (e.g., 6, 7, 9)"])
    ws2.append(["Division", "Optional", "Section/division (e.g., A, B, X)"])
    ws2.append(["Batch_Name", "Yes", "e.g., Robotics_2025_G7B_B1 — subject is auto-detected from the first word"])
    ws2.append(["Lab_Location", "Yes", "e.g., Palghar Innovation Lab"])
    ws2.append(["Subject", "Optional", "If omitted, inferred from Batch_Name prefix (Robotics → Robotics Foundation, IoT → IoT, etc.)"])
    for cell in ws2[1]:
        cell.font = Font(bold=True)
    ws2.column_dimensions["A"].width = 20
    ws2.column_dimensions["B"].width = 12
    ws2.column_dimensions["C"].width = 70

    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", start_color="1d4ed8")
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[cell.column_letter].width = 28

    sample_rows = [
        ["Rotary", "Swayam Shailesh Gharat", "BHAGINI SAMAJ SCHOOL, PALGHAR", "2025-2026", 7, "B", "Robotics_2025_G7B_B1", "Palghar Innovation Lab"],
        ["Rotary", "Atharva Sharad Wagh", "BHAGINI SAMAJ SCHOOL, PALGHAR", "2025-2026", 7, "B", "Robotics_2025_G7B_B1", "Palghar Innovation Lab"],
        ["YUVA Unstopable", "RACHITI", "Mumbai Public school,Matunga", "2025-26", 6, "X", "Robotics_2025_G6X_B1", "Matunga Innovation lab"],
        ["SchoolNet Labs", "Pallavi", "ZPHS", "2025-26", 7, "B", "IoT_2025_G7B_B3", "Manthani Innovation Lab"],
    ]
    for row in sample_rows:
        ws.append(row)

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            cell.alignment = Alignment(horizontal="center")

    ws2 = wb.create_sheet("Format Guide")
    ws2.column_dimensions["A"].width = 28
    ws2.column_dimensions["B"].width = 50

    guide_header = ["Column", "Format & Example"]
    ws2.append(guide_header)
    for cell in ws2[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", start_color="1d4ed8")
        cell.alignment = Alignment(horizontal="center")

    guide_rows = [
        ["Student_System_ID", "SS-{SCHOOL_CODE}-{CLASS_CODE}-{NUMBER} → SS-GNR-267A-0001"],
        ["Student_Name", "Full name of student → Bala Subramani"],
        ["School", "Short school name → GNRMC or ZPHS"],
        ["Academic_Year", "Format: YYYY-YY → 2025-26"],
        ["Batch_Name", "{Subject}_{Year}_G{Grade}{Section}_B{Batch} → IoT_2025_G7A_B1"],
        ["Lab_Location", "Full lab name → SchoolNet Labs"],
        ["Subject", "Subject name → IoT or Robotics Foundation"],
    ]
    for row in guide_rows:
        ws2.append(row)
        ws2[ws2.max_row][0].font = Font(bold=True)

    for row in ws2.iter_rows(min_row=2, max_row=ws2.max_row):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws2.row_dimensions[1].height = 20
    for i in range(2, ws2.max_row + 1):
        ws2.row_dimensions[i].height = 30

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=student_import_template.xlsx"},
    )


@router.get("/rubric-template")
def download_rubric_template():
    from fastapi.responses import StreamingResponse
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rubric"

    headers = ["Subject", "Phase", "Question_Key", "Dimension", "Response", "Score"]
    ws.append(headers)

    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", start_color="1d4ed8")
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[cell.column_letter].width = 22

    sample_rows = [
        ["IoT", "Phase 1", "IoT_Explain", "D1", "Yes", 3],
        ["IoT", "Phase 1", "IoT_Explain", "D1", "Partially", 2],
        ["IoT", "Phase 1", "IoT_Explain", "D1", "Not Yet", 1],
        ["IoT", "Phase 1", "Sensor_Why", "D1", "Clearly understands", 3],
        ["IoT", "Phase 1", "Sensor_Why", "D1", "Partially understands", 2],
        ["IoT", "Phase 1", "Sensor_Why", "D1", "Does not understand Yet", 1],
        ["IoT", "Phase 2", "Sensor_Wiring", "D3", "Independently", 3],
        ["IoT", "Phase 2", "Sensor_Wiring", "D3", "With guidance", 2],
        ["IoT", "Phase 2", "Sensor_Wiring", "D3", "Not yet", 1],
        ["Robotics Foundation", "Full", "Mech_Function", "D1", "Yes", 3],
        ["Robotics Foundation", "Full", "Mech_Function", "D1", "Partially", 2],
        ["Robotics Foundation", "Full", "Mech_Function", "D1", "Not Yet", 1],
    ]
    for row in sample_rows:
        ws.append(row)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=rubric_template.xlsx"},
    )
