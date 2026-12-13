"""AI checker flags and translations

Revision ID: 0002_ai_checker
Revises: 0001_initial
Create Date: 2026-12-12
"""
from alembic import op

revision = "0002_ai_checker"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

TBL = "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"


def upgrade():
    op.execute(f"""
    CREATE TABLE word_flags (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      word_id        BIGINT UNSIGNED NOT NULL,
      level          ENUM('yellow','red') NOT NULL,
      reason         TEXT NULL,
      suggestion     VARCHAR(255) NULL,
      status         ENUM('open','correct','replaced','dismissed') NOT NULL DEFAULT 'open',
      model_id       VARCHAR(100) NOT NULL,
      created_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      resolved_at    DATETIME(3) NULL,
      INDEX idx_flags_transcript (transcript_id, status),
      CONSTRAINT fk_flags_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE,
      CONSTRAINT fk_flags_word FOREIGN KEY (word_id) REFERENCES words(id) ON DELETE CASCADE
    ) {TBL}""")
    op.execute(f"""
    CREATE TABLE translations (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      lang           VARCHAR(10) NOT NULL,
      model_id       VARCHAR(100) NOT NULL,
      content        JSON NULL,
      source_hash    CHAR(64) NOT NULL,
      created_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      updated_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      UNIQUE KEY uq_translation_lang (transcript_id, lang),
      CONSTRAINT fk_translations_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE
    ) {TBL}""")


def downgrade():
    op.execute("DROP TABLE IF EXISTS translations")
    op.execute("DROP TABLE IF EXISTS word_flags")
