"""Number moments: where in a call's recording the caller said a phone number, and its human check

Revision ID: 0006_call_numbers
Revises: 0005_call_audio
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_call_numbers"
down_revision = "0005_call_audio"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("call_notes", sa.Column("numbers", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("call_notes", "numbers")
