-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 24: Power BI Reporting Account
-- ============================================================

\set ON_ERROR_STOP on

BEGIN;

-- Create an account without administrative privileges.

CREATE ROLE fhir_reporting_user
    NOLOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;

-- Configure password authentication.

SET LOCAL password_encryption = 'scram-sha-256';

\password fhir_reporting_user

-- Enable login.

ALTER ROLE fhir_reporting_user LOGIN;

-- Grant database connectivity.

GRANT CONNECT ON DATABASE healthcare_fhir_db
TO fhir_reporting_user;

-- Grant access to the Gold schema.

GRANT USAGE ON SCHEMA fhir_gold
TO fhir_reporting_user;

-- Grant read-only access to existing Gold tables.

GRANT SELECT ON ALL TABLES IN SCHEMA fhir_gold
TO fhir_reporting_user;

-- Set read-only transactions as the default.

ALTER ROLE fhir_reporting_user
IN DATABASE healthcare_fhir_db
SET default_transaction_read_only = on;

COMMIT;