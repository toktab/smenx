"""Phone calls answered by the AI, with AI-written call notes

Revision ID: 0004_call_notes
Revises: 0003_ai_answers
Create Date: 2026-12-16
"""
from alembic import op

revision = "0004_call_notes"
down_revision = "0003_ai_answers"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE call_notes (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      caller_number  VARCHAR(40) NULL,
      dialed_number  VARCHAR(40) NULL,
      started_at     DATETIME(3) NULL,
      ended_at       DATETIME(3) NULL,
      duration_s     INT NULL,
      transcript     JSON NULL,
      note           JSON NULL,
      note_model     VARCHAR(100) NULL,
      status         VARCHAR(20) NOT NULL DEFAULT 'pending',
      error_message  TEXT NULL,
      is_read        TINYINT(1) NOT NULL DEFAULT 0,
      created_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      updated_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      KEY ix_call_notes_created (created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""")


def downgrade():
    op.execute("DROP TABLE IF EXISTS call_notes")
