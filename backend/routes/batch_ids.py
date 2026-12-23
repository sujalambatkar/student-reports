"""Batch identity: a batch name is unique per SCHOOL (not globally).

Old batches have an id derived from the name alone ("robotics_2025_g7b_b1"). Those ids are kept as they are (students,
reports and PDFs point at them). New batches get an id that includes the school, so two schools can use the same name.
Lookups therefore go by (school, name), never by the derived id alone."""
import re
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from models.pg_models import Batch


def name_slug(batch_name: str) -> str:
    return re.sub(r"\s+", "_", batch_name.strip().lower()).replace("/", "_")


def new_batch_id(school_id: str, batch_name: str) -> str:
    return f"{school_id}_{name_slug(batch_name)}"


def find_batch(db: Session, school_id: str, batch_name: str):
    """The batch of this school with this name (any case), whether its id is the old name-only form or the new one."""
    slug = name_slug(batch_name)
    return db.query(Batch).filter(
        Batch.school_id == school_id,
        or_(func.lower(Batch.batch_name) == batch_name.strip().lower(),
            Batch.batch_id.in_([slug, f"{school_id}_{slug}"])),
    ).first()
