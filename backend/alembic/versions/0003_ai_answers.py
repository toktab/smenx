"""AI answerer: cached AI replies per transcript

Revision ID: 0003_ai_answers
Revises: 0002_ai_checker
Create Date: 2026-12-13
"""
from alembic import op

revision = "0003_ai_answers"
down_revision = "0002_ai_checker"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE ai_answers (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      model_id       VARCHAR(100) NOT NULL,
      content        JSON NULL,
      source_hash    CHAR(64) NOT NULL,
      created_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      updated_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      UNIQUE KEY uq_ai_answers_transcript (transcript_id),
      CONSTRAINT fk_ai_answers_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""")


def downgrade():
    op.execute("DROP TABLE IF EXISTS ai_answers")
