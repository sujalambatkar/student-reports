"""add users.token_version for server-side session revocation

Every JWT carries the user's token_version when it is issued; bumping the column (logout, password reset) makes all
earlier tokens of that user invalid. Existing users start at 0, which matches tokens issued before this migration
(they carry no version and are read as 0), so nobody is logged out by the upgrade.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("users", "token_version")
