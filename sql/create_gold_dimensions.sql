-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 22: Gold Dimension Tables
-- ============================================================

BEGIN;


-- ============================================================
-- 1. PATIENT DIMENSION
-- Grain: One row per patient.
-- Type 1 dimension: Maintains current demographic attributes.
-- ============================================================

CREATE TABLE fhir_gold.dim_patient (

    patient_key UUID PRIMARY KEY,

    gender VARCHAR NOT NULL,

    birth_year SMALLINT NOT NULL,

    state VARCHAR,

    country VARCHAR,

    is_deceased BOOLEAN NOT NULL,

    CONSTRAINT ck_dim_patient_gender
        CHECK (
            gender IN ('male', 'female', 'other', 'unknown')
        ),

    CONSTRAINT ck_dim_patient_birth_year
        CHECK (birth_year BETWEEN 1 AND 9999)

);


-- ============================================================
-- 2. DATE DIMENSION
-- Grain: One row per calendar date.
-- Date key format: YYYYMMDD.
-- ============================================================

CREATE TABLE fhir_gold.dim_date (

    date_key INTEGER PRIMARY KEY,

    full_date DATE NOT NULL UNIQUE,

    calendar_year SMALLINT NOT NULL,

    calendar_quarter SMALLINT NOT NULL,

    month_number SMALLINT NOT NULL,

    month_name VARCHAR(9) NOT NULL,

    day_of_month SMALLINT NOT NULL,

    day_of_week SMALLINT NOT NULL,

    day_name VARCHAR(9) NOT NULL,

    is_weekend BOOLEAN NOT NULL,

    CONSTRAINT ck_dim_date_key
        CHECK (
            date_key =
                EXTRACT(YEAR FROM full_date)::INTEGER * 10000
                + EXTRACT(MONTH FROM full_date)::INTEGER * 100
                + EXTRACT(DAY FROM full_date)::INTEGER
        ),

    CONSTRAINT ck_dim_date_quarter
        CHECK (calendar_quarter BETWEEN 1 AND 4),

    CONSTRAINT ck_dim_date_month
        CHECK (month_number BETWEEN 1 AND 12),

    CONSTRAINT ck_dim_date_day
        CHECK (day_of_month BETWEEN 1 AND 31),

    CONSTRAINT ck_dim_date_weekday
        CHECK (day_of_week BETWEEN 1 AND 7)

);


-- ============================================================
-- 3. ENCOUNTER TYPE DIMENSION
-- Grain: One row per encounter classification system and code.
-- ============================================================

CREATE TABLE fhir_gold.dim_encounter_type (

    encounter_type_key BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    class_system TEXT NOT NULL DEFAULT '',

    class_code VARCHAR NOT NULL,

    CONSTRAINT uq_dim_encounter_type
        UNIQUE (class_system, class_code),

    CONSTRAINT ck_dim_encounter_type_code
        CHECK (LENGTH(TRIM(class_code)) > 0)

);


-- ============================================================
-- 4. CLINICAL CODE DIMENSION
-- Grain: One row per clinical coding system and code.
-- Shared by observations, conditions and procedures.
-- ============================================================

CREATE TABLE fhir_gold.dim_clinical_code (

    clinical_code_key BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    coding_system TEXT NOT NULL DEFAULT '',

    clinical_code TEXT NOT NULL,

    display_name TEXT,

    CONSTRAINT uq_dim_clinical_code
        UNIQUE (coding_system, clinical_code),

    CONSTRAINT ck_dim_clinical_code
        CHECK (LENGTH(TRIM(clinical_code)) > 0)

);


-- ============================================================
-- 5. CLAIM TYPE DIMENSION
-- Grain: One row per claim coding system and code.
-- Shared by claims and explanations of benefits.
-- ============================================================

CREATE TABLE fhir_gold.dim_claim_type (

    claim_type_key BIGINT
        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    coding_system TEXT NOT NULL DEFAULT '',

    claim_type_code TEXT NOT NULL,

    display_name TEXT,

    CONSTRAINT uq_dim_claim_type
        UNIQUE (coding_system, claim_type_code),

    CONSTRAINT ck_dim_claim_type_code
        CHECK (LENGTH(TRIM(claim_type_code)) > 0)

);

COMMIT;