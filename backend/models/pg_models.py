from sqlalchemy import false, func, Index, Column, Integer, String, Text, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from models.pg_database import Base
from datetime import datetime


class Organization(Base):
    __tablename__ = "organizations"
    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(String, unique=True, nullable=False)
    org_name = Column(String, nullable=False)

    def to_dict(self):
        return {"org_id": self.org_id, "org_name": self.org_name}


class Lab(Base):
    __tablename__ = "labs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    lab_id = Column(String, unique=True, nullable=False)
    lab_name = Column(String, nullable=False)
    org_id = Column(String, ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=False, index=True)

    def to_dict(self):
        return {"lab_id": self.lab_id, "lab_name": self.lab_name, "org_id": self.org_id}


class School(Base):
    __tablename__ = "schools"
    id = Column(Integer, primary_key=True, autoincrement=True)
    school_id = Column(String, unique=True, nullable=False)
    school_name = Column(String, nullable=False)
    lab_id = Column(String, ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False, index=True)
    medium = Column(String, nullable=False, default="english")

    def to_dict(self):
        return {"school_id": self.school_id, "school_name": self.school_name, "lab_id": self.lab_id, "medium": self.medium}


class Subject(Base):
    __tablename__ = "subjects"
    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(String, unique=True, nullable=False)
    subject_name = Column(String, nullable=False)
    school_id = Column(String, ForeignKey("schools.school_id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year = Column(String, nullable=False)

    def to_dict(self):
        return {"subject_id": self.subject_id, "subject_name": self.subject_name, "school_id": self.school_id, "academic_year": self.academic_year}


class Batch(Base):
    __tablename__ = "batches"
    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(String, unique=True, nullable=False)
    batch_name = Column(String, nullable=False)
    school_id = Column(String, ForeignKey("schools.school_id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(String, ForeignKey("subjects.subject_id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year = Column(String, nullable=False)
    # One batch name per school, case-insensitive (batch_id itself stays globally unique)
    __table_args__ = (Index("uq_batches_school_name", "school_id", func.lower(batch_name), unique=True),)

    def to_dict(self):
        return {"batch_id": self.batch_id, "batch_name": self.batch_name, "school_id": self.school_id, "subject_id": self.subject_id, "academic_year": self.academic_year}


class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String, unique=True, nullable=False)
    student_name = Column(String, nullable=False)
    school_id = Column(String, ForeignKey("schools.school_id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year = Column(String, nullable=False)
    subject_id = Column(String, ForeignKey("subjects.subject_id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id = Column(String, ForeignKey("batches.batch_id", ondelete="CASCADE"), nullable=False, index=True)

    def to_dict(self):
        return {"student_id": self.student_id, "student_name": self.student_name, "school_id": self.school_id, "academic_year": self.academic_year, "subject_id": self.subject_id, "batch_id": self.batch_id}


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)
    created_by = Column(String, nullable=True)
    created_at = Column(String, nullable=True)
    # RESTRICT (not SET NULL): an admin with no org/lab is unrestricted, so a deleted org must never null this out
    assigned_org_id = Column(String, ForeignKey("organizations.org_id", ondelete="RESTRICT"), nullable=True, index=True)
    assigned_lab_id = Column(String, ForeignKey("labs.lab_id", ondelete="RESTRICT"), nullable=True, index=True)
    # Bumped to invalidate every token issued so far (logout, password reset); tokens carry the value they were issued at
    token_version = Column(Integer, nullable=False, default=0, server_default="0")

    def to_dict(self, include_password=False):
        d = {
            "email": self.email, "role": self.role,
            "created_by": self.created_by, "created_at": self.created_at,
            "assigned_org_id": self.assigned_org_id, "assigned_lab_id": self.assigned_lab_id,
        }
        if include_password:
            d["password"] = self.password
        return d


class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(String, ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=True, index=True)
    lab_id = Column(String, ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False, index=True)
    school_id = Column(String, ForeignKey("schools.school_id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year = Column(String, nullable=False)
    medium = Column(String, nullable=False)
    subject_id = Column(String, ForeignKey("subjects.subject_id", ondelete="CASCADE"), nullable=False, index=True)
    subject_name = Column(String, nullable=False)
    batch_id = Column(String, ForeignKey("batches.batch_id", ondelete="CASCADE"), nullable=True, index=True)
    batch_name = Column(String, nullable=True)
    student_id = Column(String, ForeignKey("students.student_id", ondelete="CASCADE"), nullable=False, index=True)
    student_name = Column(String, nullable=False)
    selected_phases = Column(JSONB, nullable=False)  # List of phase names
    phase_results = Column(JSONB, nullable=False)   # Dict keyed by phase name
    pdf_base64 = Column(Text, nullable=True)
    pdf_path = Column(String, nullable=True)  # legacy, no longer written (PDF lives in pdf_base64)
    pdf_filename = Column(String, nullable=True)
    status = Column(String, nullable=False, default="generated", server_default="generated")  # "draft" or "generated"
    teacher_remark = Column(Text, nullable=True)
    created_at = Column(String, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "org_id": self.org_id, "lab_id": self.lab_id, "school_id": self.school_id,
            "academic_year": self.academic_year, "medium": self.medium,
            "subject_id": self.subject_id, "subject_name": self.subject_name,
            "batch_id": self.batch_id, "batch_name": self.batch_name,
            "student_id": self.student_id, "student_name": self.student_name,
            "selected_phases": self.selected_phases, "phase_results": self.phase_results,
            # The PDF itself is fetched on demand from GET /report/{id}/pdf, never embedded here.
            "has_pdf": bool(self.pdf_filename), "pdf_filename": self.pdf_filename, "status": self.status,
            "teacher_remark": self.teacher_remark or "",
            "created_at": self.created_at,
        }


# --- Rubric Tables (normalized, additive) ---

class RubricSubject(Base):
    __tablename__ = "rubric_subjects"
    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_name = Column(String, unique=True, nullable=False)  # stored lowercase
    has_phases = Column(Boolean, default=False, server_default=false())  # True = phase picker (IoT), False = all questions shown

    phases = relationship("RubricPhase", back_populates="subject", cascade="all, delete-orphan")


class RubricPhase(Base):
    __tablename__ = "rubric_phases"
    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(Integer, ForeignKey("rubric_subjects.id"), nullable=False)
    phase_name = Column(String, nullable=False)

    __table_args__ = (UniqueConstraint("subject_id", "phase_name"),)

    subject = relationship("RubricSubject", back_populates="phases")
    questions = relationship("RubricQuestion", back_populates="phase", cascade="all, delete-orphan")


class RubricQuestion(Base):
    __tablename__ = "rubric_questions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    phase_id = Column(Integer, ForeignKey("rubric_phases.id"), nullable=False)
    dimension = Column(String, nullable=False)
    question_key = Column(String, nullable=False)
    multi_select = Column(Boolean, default=False, server_default=false(), nullable=False)

    __table_args__ = (UniqueConstraint("phase_id", "question_key"),)

    phase = relationship("RubricPhase", back_populates="questions")
    responses = relationship("RubricResponse", back_populates="question", cascade="all, delete-orphan")


class RubricResponse(Base):
    __tablename__ = "rubric_responses"
    id = Column(Integer, primary_key=True, autoincrement=True)
    question_id = Column(Integer, ForeignKey("rubric_questions.id"), nullable=False)
    response = Column(String, nullable=False)
    score = Column(Integer, nullable=False)

    __table_args__ = (UniqueConstraint("question_id", "response"),)

    question = relationship("RubricQuestion", back_populates="responses")


class LoginAttempt(Base):
    """One row per FAILED login, used to throttle brute-force attempts (see routes/auth.py)."""
    __tablename__ = "login_attempts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, nullable=False, index=True)  # lowercased
    ip = Column(String, nullable=False, index=True)
    attempted_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class ReportJob(Base):
    """Background 'generate all drafts of a batch' job. Progress lives in the DB so any worker can report it."""
    __tablename__ = "report_jobs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(String, ForeignKey("batches.batch_id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by = Column(String, nullable=False)
    status = Column(String, nullable=False)  # queued | running | done | failed
    total = Column(Integer, nullable=False, server_default="0")
    completed = Column(Integer, nullable=False, server_default="0")   # drafts turned into PDFs
    failed = Column(Integer, nullable=False, server_default="0")      # drafts that raised an error
    errors = Column(JSONB, nullable=False, server_default="[]")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime)

    def to_dict(self):
        return {
            "job_id": self.id, "batch_id": self.batch_id, "status": self.status,
            "total": self.total, "completed": self.completed, "failed": self.failed,
            "errors": self.errors or [],
        }
