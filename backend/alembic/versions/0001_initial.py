"""initial schema (APP_SPEC section 8)

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-12
"""
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

TBL = "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"


def upgrade():
    op.execute(f"""
    CREATE TABLE recordings (
      id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      public_id          CHAR(36)      NOT NULL UNIQUE,
      title              VARCHAR(255)  NOT NULL,
      source             ENUM('upload','recording') NOT NULL,
      original_filename  VARCHAR(255)  NULL,
      storage_path       VARCHAR(500)  NOT NULL,
      mime_type          VARCHAR(100)  NOT NULL,
      file_size_bytes    BIGINT UNSIGNED NOT NULL,
      sha256             CHAR(64)      NOT NULL,
      duration_ms        INT UNSIGNED  NULL,
      status             ENUM('uploaded','transcribing','ready','failed') NOT NULL DEFAULT 'uploaded',
      error_message      TEXT          NULL,
      active_transcript_id BIGINT UNSIGNED NULL,
      created_at         DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      updated_at         DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      deleted_at         DATETIME(3)   NULL,
      INDEX idx_recordings_created (created_at),
      INDEX idx_recordings_status (status),
      INDEX idx_recordings_sha (sha256)
    ) {TBL}""")
    op.execute(f"""
    CREATE TABLE transcripts (
      id                   BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      recording_id         BIGINT UNSIGNED NOT NULL,
      version              INT UNSIGNED NOT NULL DEFAULT 1,
      provider             VARCHAR(50)  NOT NULL DEFAULT 'elevenlabs',
      model_id             VARCHAR(50)  NOT NULL,
      language_code        VARCHAR(10)  NOT NULL DEFAULT 'ka',
      language_probability DECIMAL(5,4) NULL,
      provider_request_id  VARCHAR(100) NULL,
      full_text            MEDIUMTEXT   NOT NULL,
      edited_text          MEDIUMTEXT   NULL,
      raw_response         JSON         NULL,
      word_count           INT UNSIGNED NOT NULL DEFAULT 0,
      audio_duration_ms    INT UNSIGNED NULL,
      cost_usd_estimate    DECIMAL(10,4) NULL,
      created_at           DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      updated_at           DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      UNIQUE KEY uq_transcript_version (recording_id, version),
      CONSTRAINT fk_transcripts_recording FOREIGN KEY (recording_id) REFERENCES recordings(id) ON DELETE CASCADE
    ) {TBL}""")
    op.execute("""
    ALTER TABLE recordings ADD CONSTRAINT fk_recordings_active_transcript
      FOREIGN KEY (active_transcript_id) REFERENCES transcripts(id) ON DELETE SET NULL""")
    op.execute(f"""
    CREATE TABLE speakers (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      provider_label VARCHAR(50)  NOT NULL,
      display_name   VARCHAR(100) NOT NULL,
      color          CHAR(7)      NULL,
      UNIQUE KEY uq_speaker (transcript_id, provider_label),
      CONSTRAINT fk_speakers_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE
    ) {TBL}""")
    op.execute(f"""
    CREATE TABLE words (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      position       INT UNSIGNED  NOT NULL,
      type           ENUM('word','spacing','audio_event') NOT NULL DEFAULT 'word',
      text           VARCHAR(255)  NOT NULL,
      original_text  VARCHAR(255)  NULL,
      start_ms       INT UNSIGNED  NULL,
      end_ms         INT UNSIGNED  NULL,
      speaker_id     BIGINT UNSIGNED NULL,
      logprob        FLOAT         NULL,
      is_edited      TINYINT(1)    NOT NULL DEFAULT 0,
      is_inserted    TINYINT(1)    NOT NULL DEFAULT 0,
      is_deleted     TINYINT(1)    NOT NULL DEFAULT 0,
      updated_at     DATETIME(3)   NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
      UNIQUE KEY uq_word_position (transcript_id, position),
      INDEX idx_words_time (transcript_id, start_ms),
      CONSTRAINT fk_words_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE,
      CONSTRAINT fk_words_speaker FOREIGN KEY (speaker_id) REFERENCES speakers(id) ON DELETE SET NULL
    ) {TBL}""")
    op.execute(f"""
    CREATE TABLE word_edits (
      id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
      transcript_id  BIGINT UNSIGNED NOT NULL,
      word_id        BIGINT UNSIGNED NULL,
      operation      ENUM('replace','split','merge','insert','delete','restore','retime') NOT NULL,
      old_value      JSON NULL,
      new_value      JSON NULL,
      created_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
      INDEX idx_edits_transcript (transcript_id, created_at),
      CONSTRAINT fk_edits_transcript FOREIGN KEY (transcript_id) REFERENCES transcripts(id) ON DELETE CASCADE
    ) {TBL}""")
    op.execute(f"""
    CREATE TABLE app_settings (
      setting_key    VARCHAR(100) PRIMARY KEY,
      setting_value  JSON NOT NULL,
      updated_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)
    ) {TBL}""")
    op.execute("ALTER TABLE transcripts ADD FULLTEXT INDEX ft_transcripts_text (full_text) WITH PARSER ngram")
    op.execute("ALTER TABLE transcripts ADD FULLTEXT INDEX ft_transcripts_edited (edited_text) WITH PARSER ngram")


def downgrade():
    op.execute("ALTER TABLE recordings DROP FOREIGN KEY fk_recordings_active_transcript")
    for t in ("app_settings", "word_edits", "words", "speakers", "transcripts", "recordings"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
