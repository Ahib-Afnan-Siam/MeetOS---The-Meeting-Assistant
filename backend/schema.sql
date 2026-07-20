-- Oracle 26ai Database Schema for Meeting AI
-- JSON-first, vector-ready schema designed for meeting processing
-- Workaround for SYSTEM tablespace: uses CLOB CHECK (IS JSON) instead of native JSON type
-- Temporarily stores embeddings as CLOB (JSON arrays) for later migration to VECTOR

-- ===========================================
-- 1. app_users - Application user accounts
-- ===========================================
CREATE TABLE app_users (
    user_id NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR2(200) NOT NULL,
    employee_id VARCHAR2(50) UNIQUE NOT NULL,
    email VARCHAR2(200) UNIQUE NOT NULL,
    department VARCHAR2(100),
    designation VARCHAR2(100),
    created_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

-- ===========================================
-- 2. meetings - Source of truth for every meeting
-- ===========================================
CREATE TABLE meetings (
    session_id           VARCHAR2(64) PRIMARY KEY,
    title                VARCHAR2(500) NOT NULL,
    meet_url             VARCHAR2(1000),
    status               VARCHAR2(30) NOT NULL,
    scheduled_at         TIMESTAMP,
    started_at           TIMESTAMP,
    ended_at             TIMESTAMP,
    duration_minutes     NUMBER,
    language_requested   VARCHAR2(20),
    language_detected    VARCHAR2(20),
    participant_count    NUMBER DEFAULT 0,
    created_at           TIMESTAMP DEFAULT SYSTIMESTAMP,
    updated_at           TIMESTAMP DEFAULT SYSTIMESTAMP,
    deleted_at           TIMESTAMP,
    metadata             CLOB
        CHECK (metadata IS JSON),
    created_by_user_id   NUMBER,
    CONSTRAINT chk_meeting_status
        CHECK (status IN (
            'PENDING',
            'JOINING',
            'ACTIVE',
            'LEAVING',
            'RECORDING_DONE',
            'TRANSCRIBING',
            'SUMMARIZING',
            'COMPLETED',
            'FAILED',
            'CANCELLED'
        )),
    CONSTRAINT fk_meetings_user
        FOREIGN KEY (created_by_user_id)
        REFERENCES app_users(user_id)
);

-- ===========================================
-- 3. session_events - Complete meeting lifecycle history
-- ===========================================
CREATE TABLE session_events (
    event_id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id        VARCHAR2(64) NOT NULL,
    event_time        TIMESTAMP DEFAULT SYSTIMESTAMP,
    event_type        VARCHAR2(50) NOT NULL,
    details           CLOB
        CHECK (details IS JSON),
    CONSTRAINT fk_session_events
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 4. participants - Final participant roster
-- ===========================================
CREATE TABLE participants (
    participant_id      NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          VARCHAR2(64) NOT NULL,
    participant_name    VARCHAR2(500) NOT NULL,
    first_seen          TIMESTAMP,
    last_seen           TIMESTAMP,
    source              VARCHAR2(50),
    CONSTRAINT fk_participants
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 5. participant_timeline - Join/leave history
-- ===========================================
CREATE TABLE participant_timeline (
    timeline_id         NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          VARCHAR2(64) NOT NULL,
    participant_name    VARCHAR2(500) NOT NULL,
    event_type          VARCHAR2(20) NOT NULL,
    event_time          TIMESTAMP NOT NULL,
    CONSTRAINT fk_participant_timeline
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 6. captions - Raw caption stream
-- ===========================================
CREATE TABLE captions (
    caption_id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          VARCHAR2(64) NOT NULL,
    timestamp_sec       NUMBER,
    speaker             VARCHAR2(500),
    text                CLOB,
    CONSTRAINT fk_captions
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 7. transcripts - One transcript per meeting
-- ===========================================
CREATE TABLE transcripts (
    session_id          VARCHAR2(64) PRIMARY KEY,
    transcript_text     CLOB,
    transcript_json     CLOB
        CHECK (transcript_json IS JSON),
    word_count          NUMBER,
    generated_at        TIMESTAMP,
    CONSTRAINT fk_transcripts
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 8. ai_artifacts - Versioned AI outputs
-- ===========================================
CREATE TABLE ai_artifacts (
    artifact_id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id           VARCHAR2(64) NOT NULL,
    artifact_type        VARCHAR2(50) NOT NULL,
    status               VARCHAR2(20) DEFAULT 'COMPLETED',
    provider             VARCHAR2(50),
    model_name           VARCHAR2(100),
    prompt_version       VARCHAR2(30),
    version              NUMBER DEFAULT 1,
    created_at           TIMESTAMP DEFAULT SYSTIMESTAMP,
    payload              CLOB
        CHECK (payload IS JSON),
    CONSTRAINT fk_ai_artifacts
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE,
    CONSTRAINT uq_artifact_version
        UNIQUE(session_id, artifact_type, version),
    CONSTRAINT chk_ai_artifact_status
        CHECK (status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'FAILED'))
);

-- ===========================================
-- 9. meeting_files - File metadata
-- ===========================================
CREATE TABLE meeting_files (
    file_id             NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          VARCHAR2(64) NOT NULL,
    file_type           VARCHAR2(50),
    file_name           VARCHAR2(500),
    storage_path        VARCHAR2(2000), -- For backward compatibility
    object_key          VARCHAR2(2000), -- Key in object storage
    storage_provider    VARCHAR2(50), -- e.g., "digitalocean_spaces"
    file_size_bytes     NUMBER,
    created_at          TIMESTAMP DEFAULT SYSTIMESTAMP,
    CONSTRAINT fk_meeting_files
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE
);

-- ===========================================
-- 10. meeting_embeddings - Chunk-level semantic search (VECTOR column temporarily CLOB)
-- ===========================================
CREATE TABLE meeting_embeddings (
    embedding_id        NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          VARCHAR2(64) NOT NULL,
    chunk_index         NUMBER NOT NULL,
    start_sec           NUMBER,
    end_sec             NUMBER,
    token_count         NUMBER,
    content_type        VARCHAR2(50),
    content_text        CLOB,
    model_provider      VARCHAR2(50),
    model_name          VARCHAR2(100),
    embedding_dimension NUMBER,
    embedding           CLOB, -- Temporarily stores embedding as JSON array, migrate to VECTOR later
    created_at          TIMESTAMP DEFAULT SYSTIMESTAMP,
    CONSTRAINT fk_meeting_embeddings
        FOREIGN KEY (session_id)
        REFERENCES meetings(session_id)
        ON DELETE CASCADE,
    CONSTRAINT uq_embedding_chunk
        UNIQUE(session_id, chunk_index, model_name)
);

-- ===========================================
-- 11. login_logs - Login attempt history
-- ===========================================
CREATE TABLE login_logs (
    id NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id VARCHAR2(50),
    status VARCHAR2(20),
    login_time TIMESTAMP DEFAULT SYSTIMESTAMP,
    ip_address VARCHAR2(100)
);

-- ===========================================
-- Recommended Indexes
-- ===========================================
CREATE INDEX idx_meetings_status ON meetings(status);
CREATE INDEX idx_meetings_started_at ON meetings(started_at);
CREATE INDEX idx_meetings_deleted ON meetings(deleted_at);
CREATE INDEX idx_session_events_session ON session_events(session_id);
CREATE INDEX idx_participants_session ON participants(session_id);
CREATE INDEX idx_participant_timeline_session ON participant_timeline(session_id);
CREATE INDEX idx_captions_session ON captions(session_id);
CREATE INDEX idx_embeddings_session ON meeting_embeddings(session_id);
CREATE INDEX idx_embeddings_content_type ON meeting_embeddings(content_type);
CREATE INDEX idx_login_logs_employee_id ON login_logs(employee_id);
CREATE INDEX idx_login_logs_login_time ON login_logs(login_time);
