from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from models.pg_database import get_db
from models.pg_models import Organization, Lab, School, Student, Subject, Batch
from routes.auth import get_current_user, require_any_role
from routes.access import org_ok, lab_ok, require_lab, require_school, allowed_school_ids

router = APIRouter(dependencies=[Depends(require_any_role)])

@router.get("/organizations")
def get_organizations(user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    return [o.to_dict() for o in db.query(Organization).all() if org_ok(db, user, o.org_id)]

@router.get("/labs/{org_id}")
def get_labs(org_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    return [l.to_dict() for l in db.query(Lab).filter_by(org_id=org_id).all() if lab_ok(db, user, l.lab_id)]

@router.get("/schools/{lab_id}")
def get_schools(lab_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    require_lab(db, user, lab_id)
    return [s.to_dict() for s in db.query(School).filter_by(lab_id=lab_id).all()]

@router.get("/medium/{school_id}")
def get_medium(school_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    school = db.query(School).filter_by(school_id=school_id).first()
    if school:
        require_school(db, user, school_id)
        return {"medium": school.medium}
    return {"medium": None}

@router.get("/academic-years/{school_id}")
def get_academic_years(school_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    require_school(db, user, school_id)
    rows = db.query(Student.academic_year).filter_by(school_id=school_id).distinct().all()
    return [r[0] for r in rows]

@router.get("/subjects/{school_id}/{academic_year}")
def get_subjects(school_id: str, academic_year: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    require_school(db, user, school_id)
    return [s.to_dict() for s in db.query(Subject).filter_by(school_id=school_id, academic_year=academic_year).all()]

@router.get("/batches/{school_id}/{academic_year}/{subject_id}")
def get_batches(school_id: str, academic_year: str, subject_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    require_school(db, user, school_id)
    return [b.to_dict() for b in db.query(Batch).filter_by(school_id=school_id, academic_year=academic_year, subject_id=subject_id).all()]

@router.get("/students/{school_id}/{academic_year}/{subject_id}/{batch_id}")
def get_students(school_id: str, academic_year: str, subject_id: str, batch_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    require_school(db, user, school_id)
    return [s.to_dict() for s in db.query(Student).filter_by(school_id=school_id, academic_year=academic_year, subject_id=subject_id, batch_id=batch_id).all()]

@router.get("/search-student")
def search_student(name: str = "", limit: int = Query(20, ge=1, le=50), user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    if not name:
        return []
    query = db.query(Student).filter(Student.student_name.ilike(f"%{name}%"))
    school_ids = allowed_school_ids(db, user)
    if school_ids is not None:
        if not school_ids:
            return []
        query = query.filter(Student.school_id.in_(school_ids))
    return [s.to_dict() for s in query.order_by(Student.student_name, Student.id).limit(limit).all()]
