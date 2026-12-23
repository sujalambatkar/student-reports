from fastapi import APIRouter, HTTPException, Depends, Query
from routes.pagination import OFFSET, capped, pages_for
from sqlalchemy.orm import Session, defer
from models.pg_database import get_db
from models.pg_models import Report, ReportJob, RubricSubject, RubricPhase, RubricQuestion, RubricResponse
from models.pg_database import SessionLocal
from concurrent.futures import ThreadPoolExecutor
import logging
from routes.auth import require_any_role, get_current_user
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.units import cm
import io
import base64
import os
from datetime import datetime, timedelta
from fastapi.responses import StreamingResponse, Response
import re
import zipfile
from schemas.report_schema import ReportData, PhaseResult
from routes.access import (
    check_report_target, require_report, require_batch, scope_reports, report_ok,
)

def make_pdf_filename(student_id: str, batch_id: str) -> str:
    """Display name for a report's PDF. The PDF itself lives only in reports.pdf_base64."""
    name = f"{student_id}_{batch_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
    return name.replace(" ", "_")


router = APIRouter(dependencies=[Depends(require_any_role)])


def get_rubric_data(subject_name: str, db: Session) -> dict:
    """Fetch rubric from PostgreSQL and return in nested dict format."""
    subject_key = subject_name.strip().lower()
    rubric_subject = db.query(RubricSubject).filter_by(subject_name=subject_key).first()

    if not rubric_subject:
        # Try fuzzy match
        all_subjects = db.query(RubricSubject).all()
        for s in all_subjects:
            if s.subject_name in subject_key or subject_key in s.subject_name:
                rubric_subject = s
                break

    if not rubric_subject:
        raise HTTPException(
            status_code=400,
            detail=f"No rubric found for subject '{subject_name}'. Please upload a rubric that includes this subject."
        )

    result = {}
    for phase in rubric_subject.phases:
        result[phase.phase_name] = {}
        for question in phase.questions:
            dim = question.dimension
            if dim not in result[phase.phase_name]:
                result[phase.phase_name][dim] = {}
            result[phase.phase_name][dim][question.question_key] = {
                "responses": [{"response": r.response, "score": r.score} for r in question.responses],
                "multi_select": question.multi_select,
            }
    return result


def format_question_key(key: str) -> str:
    return key.replace("_", " ")


def generate_radar_chart(dimension_scores: dict, student_name: str) -> io.BytesIO | None:
    """
    Draw a radar/spider chart using Pillow.
    dimension_scores: {dim_name: [total_score, max_possible, question_count]}
    Returns a PNG BytesIO or None if fewer than 3 scored dimensions.
    """
    try:
        from PIL import Image as PILImage, ImageDraw, ImageFont
    except ImportError:
        return None

    import math

    dims = [d for d, v in dimension_scores.items() if v[2] > 0]  # only dims with questions
    if len(dims) < 3:
        return None

    W, H = 520, 540
    cx, cy = W // 2, H // 2 + 10
    radius = 160
    max_val = 3.0  # questions are scored 0-3
    num_rings = 3

    img = PILImage.new("RGBA", (W, H), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)

    try:
        label_font = ImageFont.load_default(size=13)
        title_font = ImageFont.load_default(size=13)
        ring_font  = ImageFont.load_default(size=10)
    except TypeError:
        label_font = ImageFont.load_default()
        title_font = label_font
        ring_font  = label_font

    def angle_of(idx):
        return math.pi / 2 - 2 * math.pi * idx / len(dims)

    def polar(idx, frac):
        a = angle_of(idx)
        r = frac * radius
        return (cx + r * math.cos(a), cy - r * math.sin(a))

    def centered_text(draw_obj, pos, text, font, fill):
        bb = draw_obj.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        draw_obj.text((pos[0] - tw / 2, pos[1] - th / 2), text, fill=fill, font=font)

    ring_color  = (210, 210, 210, 255)
    axis_color  = (200, 200, 200, 255)
    fill_color  = (59, 130, 246, 55)
    line_color  = (29, 78, 216, 255)
    label_color = (70, 70, 70, 255)
    ring_lbl    = (160, 160, 160, 255)

    # Concentric polygon rings + ring labels on the first axis
    for ring in range(1, num_rings + 1):
        pts = [polar(i, ring / num_rings) for i in range(len(dims))]
        draw.polygon(pts, outline=ring_color)
        val = max_val * ring / num_rings
        lx, ly = polar(0, ring / num_rings)
        draw.text((lx + 4, ly - 7), f"{val:.0f}", fill=ring_lbl, font=ring_font)

    # Spokes
    for i in range(len(dims)):
        draw.line([(cx, cy), polar(i, 1.0)], fill=axis_color, width=1)

    # Score polygon — average score per question on 0-3 scale
    score_pts = []
    for i, dim in enumerate(dims):
        total, _max_s, count = dimension_scores[dim]
        avg   = total / count if count > 0 else 0
        frac  = min(avg / max_val, 1.0)
        score_pts.append(polar(i, frac))

    draw.polygon(score_pts, fill=fill_color)
    draw.polygon(score_pts, outline=line_color)

    # Dots at each vertex
    for pt in score_pts:
        r = 4
        draw.ellipse([(pt[0] - r, pt[1] - r), (pt[0] + r, pt[1] + r)], fill=line_color)

    # Dimension labels
    pad = 32
    for i, dim in enumerate(dims):
        a  = angle_of(i)
        lx = cx + (radius + pad) * math.cos(a)
        ly = cy - (radius + pad) * math.sin(a)
        centered_text(draw, (lx, ly), dim, label_font, label_color)

    # Chart title
    title = f"{student_name} \u2013 Competency Profile"
    centered_text(draw, (W // 2, 18), title, title_font, (90, 90, 90, 255))

    # Flatten RGBA → RGB
    bg = PILImage.new("RGB", img.size, (255, 255, 255))
    bg.paste(img, mask=img.split()[3])

    buf = io.BytesIO()
    bg.save(buf, format="PNG", dpi=(150, 150))
    buf.seek(0)
    return buf


@router.get("/rubric/{subject_name}")
def get_rubric_for_subject(subject_name: str, db: Session = Depends(get_db)):
    rubric = get_rubric_data(subject_name, db)
    phases = list(rubric.keys())
    # Get has_phases flag
    subject_key = subject_name.strip().lower()
    rubric_subject = db.query(RubricSubject).filter_by(subject_name=subject_key).first()
    has_phases = rubric_subject.has_phases if rubric_subject else False
    return {"phases": phases, "rubric": rubric, "has_phases": has_phases}


def generate_pdf(data: ReportData, db: Session) -> str:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=1.5*cm, leftMargin=1.5*cm,
                            topMargin=1.5*cm, bottomMargin=1.5*cm)

    styles = getSampleStyleSheet()
    story = []

    # Paragraph styles for table cells (these enable text wrapping)
    cell_style = ParagraphStyle('Cell', parent=styles['Normal'], fontSize=8, leading=10)
    cell_bold_style = ParagraphStyle('CellBold', parent=styles['Normal'], fontSize=8, leading=10, fontName='Helvetica-Bold')
    cell_header_style = ParagraphStyle('CellHeader', parent=styles['Normal'], fontSize=8, leading=10,
                                        fontName='Helvetica-Bold', textColor=colors.white)

    title_style = ParagraphStyle('Title', parent=styles['Heading1'],
                                  fontSize=18, textColor=colors.HexColor('#1d4ed8'),
                                  spaceAfter=4)
    subtitle_style = ParagraphStyle('Subtitle', parent=styles['Normal'],
                                     fontSize=9, textColor=colors.HexColor('#6b7280'),
                                     spaceAfter=4)
    section_style = ParagraphStyle('Section', parent=styles['Heading2'],
                                    fontSize=12, textColor=colors.HexColor('#1e40af'),
                                    spaceBefore=10, spaceAfter=4)

    # --- Logo ---
    logo_path = os.path.join(os.path.dirname(__file__), "..", "assets", "grok_logo.png")
    if os.path.exists(logo_path):
        logo = Image(logo_path, width=5*cm, height=1.5*cm)
        logo.hAlign = 'LEFT'
        story.append(logo)
        story.append(Spacer(1, 0.3*cm))

    story.append(Paragraph("Student Performance Report", title_style))
    story.append(Paragraph(f"Generated on {datetime.now().strftime('%d %B %Y')}", subtitle_style))
    story.append(Spacer(1, 0.3*cm))

    phases_display = ", ".join(data.selected_phases)
    info_data = [
        ["Student Name", data.student_name, "Student ID", data.student_id],
        ["School", data.school_id, "Academic Year", data.academic_year],
        ["Subject", data.subject_name, "Medium", data.medium.capitalize()],
        ["Lab", data.lab_id, "Phases", phases_display],
    ]
    info_table = Table(info_data, colWidths=[3.5*cm, 7.5*cm, 3.5*cm, 3.5*cm])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#eff6ff')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#eff6ff')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#111827')),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
        ('PADDING', (0, 0), (-1, -1), 6),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 0.4*cm))

    rubrics = get_rubric_data(data.subject_name, db)

    total_score = 0
    max_score = 0
    question_count = 0
    dimension_scores: dict = {}  # {dim_name: [total_score, max_possible, question_count]}

    for phase_name in data.selected_phases:
        phase_rubric = rubrics.get(phase_name)
        if not phase_rubric:
            raise HTTPException(
                status_code=400,
                detail=f"Phase '{phase_name}' not found in rubric for subject '{data.subject_name}'."
            )

        phase_result = data.phase_results.get(phase_name)
        if not phase_result:
            continue

        story.append(Paragraph(f"{phase_name}", section_style))

        for dimension, questions in phase_rubric.items():
            if dimension not in dimension_scores:
                dimension_scores[dimension] = [0, 0, 0]

            story.append(Paragraph(f"{dimension}", ParagraphStyle(
                'Dim', parent=styles['Normal'],
                fontSize=9, textColor=colors.HexColor('#374151'),
                fontName='Helvetica-Bold', spaceAfter=3, spaceBefore=5
            )))

            # Use Paragraph objects in cells so text wraps properly
            table_data = [[
                Paragraph("Question", cell_header_style),
                Paragraph("Response", cell_header_style),
                Paragraph("Score", cell_header_style),
            ]]
            for question_key, q_data in questions.items():
                # Support both old list format and new dict format
                if isinstance(q_data, dict):
                    responses = q_data.get("responses", [])
                    is_multi = q_data.get("multi_select", False)
                else:
                    responses = q_data
                    is_multi = False

                teacher_answer = phase_result.questions.get(question_key)
                if teacher_answer:
                    response_text = teacher_answer.response
                    score = teacher_answer.score
                else:
                    response_text = "Not answered"
                    score = 0

                if is_multi:
                    # Multi-select: no score contribution, just display
                    question_count += 1
                    score_display = "—"
                else:
                    q_max = max((r.get("score", 0) for r in responses), default=3)
                    total_score += score
                    max_score += q_max
                    question_count += 1
                    dimension_scores[dimension][0] += score
                    dimension_scores[dimension][1] += q_max
                    dimension_scores[dimension][2] += 1
                    score_display = str(score)

                display_name = format_question_key(question_key)
                table_data.append([
                    Paragraph(display_name, cell_style),
                    Paragraph(response_text, cell_style),
                    Paragraph(score_display, cell_bold_style),
                ])

            # Question col gets most space, response gets moderate, score is narrow
            q_table = Table(table_data, colWidths=[8*cm, 8*cm, 2*cm])
            q_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1d4ed8')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
                ('ROWBACKGROUNDS', (1, 0), (-1, -1), [colors.white, colors.HexColor('#eff6ff')]),
                ('PADDING', (0, 0), (-1, -1), 5),
                ('ALIGN', (2, 0), (2, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            story.append(q_table)
            story.append(Spacer(1, 0.2*cm))

    # --- Competency Profile radar chart ---
    radar_buf = generate_radar_chart(dimension_scores, data.student_name)
    if radar_buf:
        story.append(Spacer(1, 0.4*cm))
        story.append(Paragraph("Competency Profile", section_style))
        radar_img = Image(radar_buf, width=12*cm, height=12*cm)
        radar_img.hAlign = 'CENTER'
        story.append(radar_img)
        story.append(Spacer(1, 0.2*cm))

    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph("Overall Summary", section_style))

    percentage = round((total_score / max_score) * 100) if max_score > 0 else 0

    summary_data = [
        ["Phases Assessed", str(len(data.selected_phases))],
        ["Total Questions", str(question_count)],
        ["Total Score", f"{total_score} / {max_score}"],
        ["Percentage", f"{percentage}%"],
    ]

    summary_table = Table(summary_data, colWidths=[9*cm, 9*cm])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#eff6ff')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#111827')),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('PADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(summary_table)

    # --- Teacher's Remark ---
    remark = (data.teacher_remark or "").strip()
    if remark:
        story.append(Spacer(1, 0.4*cm))
        story.append(Paragraph("Teacher's Remark", section_style))
        remark_style = ParagraphStyle(
            'Remark', parent=styles['Normal'],
            fontSize=9, leading=14,
            textColor=colors.HexColor('#1f2937'),
        )
        remark_data = [[Paragraph(remark, remark_style)]]
        remark_table = Table(remark_data, colWidths=[18*cm])
        remark_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#fffbeb')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#fbbf24')),
            ('PADDING', (0, 0), (-1, -1), 10),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(remark_table)

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    return base64.b64encode(pdf_bytes).decode('utf-8')


@router.post("/generate")
def generate_report(data: ReportData, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    check_report_target(db, user, data)
    try:
        pdf_base64 = generate_pdf(data, db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")

    filename = make_pdf_filename(data.student_id, data.batch_id)

    try:
        report = Report(
            org_id=data.org_id,
            lab_id=data.lab_id,
            school_id=data.school_id,
            academic_year=data.academic_year,
            medium=data.medium,
            subject_id=data.subject_id,
            subject_name=data.subject_name,
            batch_id=data.batch_id,
            batch_name=data.batch_name,
            student_id=data.student_id,
            student_name=data.student_name,
            selected_phases=data.selected_phases,
            phase_results={k: v.dict() for k, v in data.phase_results.items()},
            teacher_remark=data.teacher_remark or None,
            pdf_base64=pdf_base64,
            pdf_path=None,
            pdf_filename=filename,
            status="generated",
            created_at=datetime.now().isoformat(),
        )
        db.add(report)
        db.commit()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save report to database: {str(e)}")

    return {"message": "Report generated and saved!", "pdf_base64": pdf_base64}


@router.post("/save-draft")
def save_draft(data: ReportData, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Save observation data as a draft without generating PDF."""
    check_report_target(db, user, data)
    try:
        report = Report(
            org_id=data.org_id,
            lab_id=data.lab_id,
            school_id=data.school_id,
            academic_year=data.academic_year,
            medium=data.medium,
            subject_id=data.subject_id,
            subject_name=data.subject_name,
            batch_id=data.batch_id,
            batch_name=data.batch_name,
            student_id=data.student_id,
            student_name=data.student_name,
            selected_phases=data.selected_phases,
            phase_results={k: v.dict() for k, v in data.phase_results.items()},
            teacher_remark=data.teacher_remark or None,
            pdf_base64=None,
            pdf_path=None,
            pdf_filename=None,
            status="draft",
            created_at=datetime.now().isoformat(),
        )
        db.add(report)
        db.commit()
        return {"message": "Draft saved successfully!", "id": report.id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save draft: {str(e)}")


def draft_to_report_data(draft: Report) -> ReportData:
    """Rebuild the generation input from a saved draft. Raises ValueError/TypeError/KeyError if the draft is corrupted."""
    phases = {}
    for phase_name, phase_val in (draft.phase_results or {}).items():
        if isinstance(phase_val, dict) and "questions" in phase_val:
            phases[phase_name] = PhaseResult(**phase_val)
        elif isinstance(phase_val, PhaseResult):
            phases[phase_name] = phase_val
        else:
            raise ValueError(f"Malformed phase data for phase '{phase_name}': missing 'questions' key")
    return ReportData(
        org_id=draft.org_id or "",
        lab_id=draft.lab_id,
        school_id=draft.school_id,
        academic_year=draft.academic_year,
        medium=draft.medium,
        subject_id=draft.subject_id,
        subject_name=draft.subject_name,
        batch_id=draft.batch_id or "",
        batch_name=draft.batch_name or "",
        student_id=draft.student_id,
        student_name=draft.student_name,
        selected_phases=draft.selected_phases,
        phase_results=phases,
        teacher_remark=draft.teacher_remark or "",
    )


@router.post("/generate-from-draft/{draft_id}")
def generate_from_draft(draft_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Generate PDF from a saved draft and update its status."""
    draft = db.query(Report).filter_by(id=draft_id, status="draft").first()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    require_report(user, draft)

    try:
        data = draft_to_report_data(draft)
    except (ValueError, TypeError, KeyError) as e:
        raise HTTPException(status_code=422, detail=f"Draft data is corrupted and cannot be used to generate a report: {str(e)}")

    try:
        pdf_base64 = generate_pdf(data, db)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")

    draft.pdf_base64 = pdf_base64
    draft.pdf_path = None
    draft.pdf_filename = make_pdf_filename(draft.student_id, draft.batch_id)
    draft.status = "generated"
    db.commit()

    return {"message": "Report generated from draft!", "pdf_base64": pdf_base64}


# --- Background batch generation -------------------------------------------------------------
# One PDF takes ~30 ms, so single-report endpoints stay synchronous (the UI needs the PDF back). Generating a
# whole batch is N of those in one request, so it runs as a job: the POST returns at once, a worker thread
# commits one draft at a time (progress is durable, a bad draft only fails itself) and clients poll the job.
_pdf_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pdf-job")
JOB_STALE_AFTER = timedelta(minutes=15)   # an active job with no progress for this long is considered dead
JOB_KEEP_FOR = timedelta(days=7)
MAX_JOB_ERRORS = 50
log = logging.getLogger("report_jobs")


def _job_is_stale(job: ReportJob) -> bool:
    return job.status in ("queued", "running") and datetime.utcnow() - job.updated_at > JOB_STALE_AFTER


def _run_generate_job(job_id: int, draft_ids: list[int]):
    db = SessionLocal()
    try:
        job = db.get(ReportJob, job_id)
        job.status = "running"
        job.updated_at = datetime.utcnow()
        db.commit()
        errors = []
        for draft_id in draft_ids:
            draft = db.get(Report, draft_id)
            try:
                if draft is None or draft.status != "draft":
                    pass  # deleted or already generated meanwhile: nothing to do
                else:
                    draft.pdf_base64 = generate_pdf(draft_to_report_data(draft), db)
                    draft.pdf_path = None
                    draft.pdf_filename = make_pdf_filename(draft.student_id, draft.batch_id)
                    draft.status = "generated"
                job.completed += 1
            except Exception as e:
                db.rollback()
                job = db.get(ReportJob, job_id)
                job.failed += 1
                if len(errors) < MAX_JOB_ERRORS:
                    errors.append(f"{draft.student_name if draft else draft_id}: {str(e)[:200]}")
                    job.errors = list(errors)
            job.updated_at = datetime.utcnow()
            db.commit()
            if draft is not None and draft in db:
                db.expunge(draft)  # don't keep every generated PDF in memory for a big batch
        job.status = "done"
        job.finished_at = job.updated_at = datetime.utcnow()
        db.commit()
    except Exception:
        log.exception("report job %s crashed", job_id)
        db.rollback()
        job = db.get(ReportJob, job_id)
        if job:
            job.status = "failed"
            job.errors = (job.errors or []) + ["The job stopped unexpectedly. Start it again to finish the remaining drafts."]
            job.finished_at = job.updated_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()


@router.post("/generate-all-drafts/{batch_id}", status_code=202)
def generate_all_drafts(batch_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Start generating the PDFs of every draft in a batch. Returns a job to poll at GET /report/jobs/{job_id}."""
    require_batch(db, user, batch_id)
    now = datetime.utcnow()
    db.query(ReportJob).filter(ReportJob.finished_at < now - JOB_KEEP_FOR).delete()

    # One active job per batch: a double click (or two admins) gets the job that is already running
    active = db.query(ReportJob).filter(ReportJob.batch_id == batch_id, ReportJob.status.in_(["queued", "running"])).all()
    for job in active:
        if _job_is_stale(job):
            job.status, job.finished_at = "failed", now
            job.errors = (job.errors or []) + ["Interrupted (no progress); start it again to finish the remaining drafts."]
        else:
            db.commit()
            return {**job.to_dict(), "already_running": True}

    draft_ids = [d.id for d in db.query(Report).filter_by(batch_id=batch_id, status="draft").order_by(Report.id).all() if report_ok(user, d)]
    if not draft_ids:
        db.commit()
        raise HTTPException(status_code=404, detail="No drafts found for this batch")

    job = ReportJob(batch_id=batch_id, requested_by=user["email"], status="queued", total=len(draft_ids),
                    created_at=now, updated_at=now)
    db.add(job)
    db.commit()
    _pdf_pool.submit(_run_generate_job, job.id, draft_ids)
    return {**job.to_dict(), "already_running": False}


@router.get("/jobs/{job_id}")
def get_generate_job(job_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    job = db.get(ReportJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    require_batch(db, user, job.batch_id)
    if _job_is_stale(job):
        job.status, job.finished_at = "failed", datetime.utcnow()
        job.errors = (job.errors or []) + ["Interrupted (no progress); start it again to finish the remaining drafts."]
        db.commit()
    return job.to_dict()


@router.get("/pending-students/{batch_id}")
def get_pending_students(batch_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Get students in a batch who don't have a generated report yet."""
    require_batch(db, user, batch_id)
    from models.pg_models import Student
    all_students = db.query(Student).filter_by(batch_id=batch_id).all()
    generated_student_ids = {r.student_id for r in db.query(Report.student_id).filter_by(batch_id=batch_id, status="generated").all()}

    # Get draft report IDs keyed by student_id (latest draft per student)
    draft_reports = db.query(Report).filter_by(batch_id=batch_id, status="draft").order_by(Report.id.desc()).all()
    draft_map: dict = {}
    for r in draft_reports:
        if r.student_id not in draft_map:
            draft_map[r.student_id] = r.id

    pending = []
    for s in all_students:
        if s.student_id not in generated_student_ids:
            pending.append({
                "student_id": s.student_id,
                "student_name": s.student_name,
                "has_draft": s.student_id in draft_map,
                "draft_id": draft_map.get(s.student_id),
            })
    return pending


@router.get("/all")
def get_all_reports(response: Response, search: str = "", limit: int = Query(500, ge=1, le=500), offset: int = OFFSET,
                    user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    query = scope_reports(db.query(Report).options(defer(Report.pdf_base64)), user)
    if search:
        query = query.filter(Report.student_name.ilike(f"%{search}%"))
    return [r.to_dict() for r in capped(query.order_by(Report.id.desc()), response, limit, offset)]


@router.get("/filter")
def get_filtered_reports(
    org_id: str = "", lab_id: str = "", school_id: str = "",
    academic_year: str = "", subject_id: str = "", batch_id: str = "",
    student_name: str = "", page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100),
    user: dict = Depends(get_current_user), db: Session = Depends(get_db)
):
    # Users only see reports from their assigned org/lab (unrestricted admins see all)
    query = scope_reports(db.query(Report).options(defer(Report.pdf_base64)), user)
    if org_id: query = query.filter_by(org_id=org_id)
    if lab_id: query = query.filter_by(lab_id=lab_id)
    if school_id: query = query.filter_by(school_id=school_id)
    if academic_year: query = query.filter_by(academic_year=academic_year)
    if subject_id: query = query.filter_by(subject_id=subject_id)
    if batch_id: query = query.filter_by(batch_id=batch_id)
    if student_name: query = query.filter(Report.student_name.ilike(f"%{student_name}%"))
    total = query.count()
    reports = [r.to_dict() for r in query.order_by(Report.id.desc()).offset((page - 1) * limit).limit(limit).all()]
    return {"reports": reports, "total": total, "page": page, "pages": pages_for(total, limit)}


@router.delete("/{report_id}")
def delete_report(report_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    report = db.query(Report).filter_by(id=report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    require_report(user, report)
    db.delete(report)
    db.commit()
    return {"message": "Report deleted"}


@router.get("/student/{student_id}")
def get_student_reports(student_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return [r.to_dict() for r in scope_reports(db.query(Report).options(defer(Report.pdf_base64)), user).filter_by(student_id=student_id).all()]


@router.get("/batch-download/{batch_id}")
def download_batch_reports(batch_id: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    reports = scope_reports(db.query(Report), user).filter_by(batch_id=batch_id).all()
    if not reports:
        return {"error": "No reports found for this batch"}

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for report in reports:
            if report.pdf_base64:
                pdf_bytes = base64.b64decode(report.pdf_base64)
                fname = f"{report.student_name}_{batch_id}_report.pdf".replace(" ", "_")
                zip_file.writestr(fname, pdf_bytes)

    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={batch_id}_reports.zip"}
    )


@router.get("/{report_id}/pdf")
def get_report_pdf(report_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    """Download one report's PDF (list endpoints no longer embed the PDF)."""
    report = db.query(Report).filter_by(id=report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    require_report(user, report)
    if not report.pdf_base64:
        raise HTTPException(status_code=404, detail="PDF has not been generated for this report yet")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", report.pdf_filename or f"report_{report.id}.pdf")
    return Response(
        content=base64.b64decode(report.pdf_base64),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
