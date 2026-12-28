-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 22: Gold Layer Schema Initialization
-- ============================================================

BEGIN;

-- Create a dedicated schema for analytical tables.
CREATE SCHEMA fhir_gold
    AUTHORIZATION fhir_pipeline_user;

-- Remove default access from public users.
REVOKE ALL ON SCHEMA fhir_gold FROM PUBLIC;

-- Explicitly grant schema access to the pipeline user.
GRANT USAGE, CREATE ON SCHEMA fhir_gold
    TO fhir_pipeline_user;

COMMIT;