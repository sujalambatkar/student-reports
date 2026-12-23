"""batch names are unique per school (case-insensitive), not globally

Until now a batch's id was derived from its name alone, so two schools could not both have a batch called
"Robotics_2025_G7B_B1". The id column stays as it is (existing ids are untouched; students, reports and PDFs point at
them). New batches get an id that includes the school, and this index makes "one name per school" a database rule.

No data is changed. The upgrade first checks that the existing data already obeys the rule and stops with the list of
offenders if it does not, rather than deleting or renaming anything.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    dupes = op.get_bind().execute(sa.text(
        "SELECT school_id, lower(batch_name) AS name, count(*) AS n, string_agg(batch_id, ', ' ORDER BY batch_id) AS ids "
        "FROM batches GROUP BY school_id, lower(batch_name) HAVING count(*) > 1")).all()
    if dupes:
        lines = "\n".join(f"  school {d.school_id!r}, name {d.name!r}: {d.n} batches ({d.ids})" for d in dupes)
        raise RuntimeError("Cannot make batch names unique per school: these schools already have duplicate names. "
                           "Rename or delete the extras, then run the upgrade again.\n" + lines)
    op.create_index("uq_batches_school_name", "batches", ["school_id", sa.text("lower(batch_name)")], unique=True)


def downgrade() -> None:
    op.drop_index("uq_batches_school_name", table_name="batches")
