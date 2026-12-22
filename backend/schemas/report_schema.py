from pydantic import BaseModel
from typing import Optional, Dict, List

class QuestionResponse(BaseModel):
    response: str       # e.g., "Yes", "Partially", "Not Yet"
    score: int          # e.g., 3, 2, 1

class PhaseResult(BaseModel):
    questions: Dict[str, QuestionResponse]

class ReportData(BaseModel):
    org_id: Optional[str] = ""
    lab_id: str
    school_id: str
    academic_year: str
    medium: str
    subject_id: str
    subject_name: str
    batch_id: Optional[str] = ""
    batch_name: Optional[str] = ""
    student_id: str
    student_name: str
    selected_phases: List[str]
    phase_results: Dict[str, PhaseResult]  # keyed by phase name
    teacher_remark: Optional[str] = ""
