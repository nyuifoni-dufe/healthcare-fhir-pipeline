-- ============================================================
-- Healthcare FHIR Data Engineering Pipeline
-- Day 19: Incremental Ingestion and Source File Tracking
-- ============================================================

BEGIN;

-- Create a separate schema for pipeline operational metadata.
CREATE SCHEMA fhir_metadata;

-- Prevent unrestricted public access to the metadata schema.
REVOKE ALL ON SCHEMA fhir_metadata FROM PUBLIC;


-- ============================================================
-- Source File Tracking Table
-- ============================================================

CREATE TABLE fhir_metadata.source_files (

    -- Relative source file path used as the file identifier.
    source_file TEXT NOT NULL,

    -- SHA-256 fingerprint from the latest processing attempt.
    file_hash VARCHAR(64) NOT NULL,

    -- Source file size in bytes.
    file_size BIGINT NOT NULL,

    -- Current processing status.
    processing_status VARCHAR(20) NOT NULL,

    -- Number of processing attempts.
    attempt_count INTEGER NOT NULL DEFAULT 1,

    -- Timestamp when the file was first registered.
    first_seen_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    -- Timestamp of the latest processing attempt.
    last_attempt_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    -- Fingerprint from the last successful processing attempt.
    last_successful_hash VARCHAR(64),

    -- Timestamp of the last successful processing attempt.
    last_successful_at TIMESTAMPTZ,

    -- Sanitized processing failure information.
    error_message TEXT,


    -- ========================================================
    -- Primary Key
    -- ========================================================

    CONSTRAINT pk_source_files
        PRIMARY KEY (source_file),


    -- ========================================================
    -- Data Quality Constraints
    -- ========================================================

    -- Source file paths cannot be empty.
    CONSTRAINT chk_source_file_not_empty
        CHECK (BTRIM(source_file) <> ''),

    -- SHA-256 fingerprints must contain 64 hexadecimal characters.
    CONSTRAINT chk_source_file_hash
        CHECK (file_hash ~ '^[0-9a-f]{64}$'),

    -- Successful fingerprints must also be valid SHA-256 values.
    CONSTRAINT chk_successful_file_hash
        CHECK (
            last_successful_hash IS NULL
            OR last_successful_hash ~ '^[0-9a-f]{64}$'
        ),

    -- File sizes cannot be negative.
    CONSTRAINT chk_source_file_size
        CHECK (file_size >= 0),

    -- Restrict processing statuses to supported values.
    CONSTRAINT chk_processing_status
        CHECK (
            processing_status IN (
                'PROCESSING',
                'SUCCESS',
                'FAILED'
            )
        ),

    -- Every registered file must have at least one attempt.
    CONSTRAINT chk_attempt_count
        CHECK (attempt_count >= 1),

    -- Preserve chronological consistency.
    CONSTRAINT chk_attempt_timestamp
        CHECK (last_attempt_at >= first_seen_at),

    -- Successful hashes and timestamps must exist together.
    CONSTRAINT chk_successful_checkpoint
        CHECK (
            (last_successful_hash IS NULL
                AND last_successful_at IS NULL)
            OR
            (last_successful_hash IS NOT NULL
                AND last_successful_at IS NOT NULL)
        ),

    -- Successful processing requires a matching checkpoint.
    CONSTRAINT chk_successful_processing
        CHECK (
            processing_status <> 'SUCCESS'
            OR (
                last_successful_hash IS NOT NULL
                AND last_successful_hash = file_hash
                AND last_successful_at IS NOT NULL
                AND last_successful_at >= last_attempt_at
            )
        ),

    -- Failed attempts must contain sanitized error information.
    -- Other processing statuses must not retain error messages.
    CONSTRAINT chk_processing_error
        CHECK (
            (
                processing_status = 'FAILED'
                AND error_message IS NOT NULL
                AND BTRIM(error_message) <> ''
                AND CHAR_LENGTH(error_message) <= 500
            )
            OR (
                processing_status IN ('PROCESSING', 'SUCCESS')
                AND error_message IS NULL
            )
        )
);


-- ============================================================
-- Supporting Index
-- ============================================================

-- Support queries for successful, failed, and interrupted files.
CREATE INDEX idx_source_files_processing_status
    ON fhir_metadata.source_files (processing_status);


-- ============================================================
-- Access Control
-- ============================================================

REVOKE ALL ON TABLE fhir_metadata.source_files FROM PUBLIC;

-- Allow the pipeline user to access the metadata schema.
GRANT USAGE ON SCHEMA fhir_metadata
    TO fhir_pipeline_user;

-- Grant only the permissions required for source tracking.
GRANT SELECT, INSERT, UPDATE
    ON TABLE fhir_metadata.source_files
    TO fhir_pipeline_user;


COMMIT;