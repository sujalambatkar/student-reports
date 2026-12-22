"""add foreign keys and indexes

The business tables (organizations -> labs -> schools -> subjects/batches -> students -> reports)
were linked only by plain string ids, so the database could not stop orphan rows. This adds real
foreign keys (to the existing UNIQUE string id columns) plus an index on every referencing column.

ON DELETE:
  * CASCADE  - matches what the admin delete endpoints already document ("... and all related data
               deleted"), and also covers reports whose batch_id is NULL, which the hand-written
               delete chain misses.
  * RESTRICT - for users.assigned_org_id / assigned_lab_id. An admin with no org/lab is
               *unrestricted*, so deleting an org must never silently null the assignment out.

The upgrade refuses to run (and changes nothing) if orphan rows exist; it never deletes data.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (child table, child column, parent table, parent column, ondelete)
FOREIGN_KEYS = [
    ("labs", "org_id", "organizations", "org_id", "CASCADE"),
    ("schools", "lab_id", "labs", "lab_id", "CASCADE"),
    ("subjects", "school_id", "schools", "school_id", "CASCADE"),
    ("batches", "school_id", "schools", "school_id", "CASCADE"),
    ("batches", "subject_id", "subjects", "subject_id", "CASCADE"),
    ("students", "school_id", "schools", "school_id", "CASCADE"),
    ("students", "subject_id", "subjects", "subject_id", "CASCADE"),
    ("students", "batch_id", "batches", "batch_id", "CASCADE"),
    ("reports", "org_id", "organizations", "org_id", "CASCADE"),
    ("reports", "lab_id", "labs", "lab_id", "CASCADE"),
    ("reports", "school_id", "schools", "school_id", "CASCADE"),
    ("reports", "subject_id", "subjects", "subject_id", "CASCADE"),
    ("reports", "batch_id", "batches", "batch_id", "CASCADE"),
    ("reports", "student_id", "students", "student_id", "CASCADE"),
    ("users", "assigned_org_id", "organizations", "org_id", "RESTRICT"),
    ("users", "assigned_lab_id", "labs", "lab_id", "RESTRICT"),
]


def _fk_name(table, col):
    return f"fk_{table}_{col}"


def _ix_name(table, col):
    return f"ix_{table}_{col}"


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Pre-flight: refuse to continue if any row points at a parent that does not exist.
    problems = []
    for child, col, parent, pcol, _ in FOREIGN_KEYS:
        n = bind.exec_driver_sql(
            f"SELECT count(*) FROM {child} c WHERE c.{col} IS NOT NULL "
            f"AND NOT EXISTS (SELECT 1 FROM {parent} p WHERE p.{pcol} = c.{col})"
        ).scalar()
        if n:
            sample = bind.exec_driver_sql(
                f"SELECT DISTINCT c.{col} FROM {child} c WHERE c.{col} IS NOT NULL "
                f"AND NOT EXISTS (SELECT 1 FROM {parent} p WHERE p.{pcol} = c.{col}) LIMIT 5"
            ).scalars().all()
            problems.append(f"  {child}.{col} -> {parent}.{pcol}: {n} orphan row(s), e.g. {sample}")
    if problems:
        raise RuntimeError(
            "Cannot add foreign keys: some rows reference ids that do not exist.\n"
            + "\n".join(problems)
            + "\nFix or delete those rows, then re-run `alembic upgrade head`. Nothing was changed."
        )

    # 2. Indexes on the referencing columns (also makes ON DELETE CASCADE cheap).
    for child, col, *_ in FOREIGN_KEYS:
        op.create_index(_ix_name(child, col), child, [col])

    # 3. The foreign keys themselves.
    for child, col, parent, pcol, ondelete in FOREIGN_KEYS:
        op.create_foreign_key(_fk_name(child, col), child, parent, [col], [pcol], ondelete=ondelete)


def downgrade() -> None:
    for child, col, *_ in reversed(FOREIGN_KEYS):
        op.drop_constraint(_fk_name(child, col), child, type_="foreignkey")
    for child, col, *_ in reversed(FOREIGN_KEYS):
        op.drop_index(_ix_name(child, col), table_name=child)
