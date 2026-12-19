"""Call recordings: stereo audio (client left, AI right) for each phone call

Revision ID: 0005_call_audio
Revises: 0004_call_notes
Create Date: 2026-12-17
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_call_audio"
down_revision = "0004_call_notes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("call_notes", sa.Column("audio_path", sa.String(500), nullable=True))
    op.add_column("call_notes", sa.Column("audio_bytes", sa.BigInteger(), nullable=True))


def downgrade():
    op.drop_column("call_notes", "audio_bytes")
    op.drop_column("call_notes", "audio_path")
