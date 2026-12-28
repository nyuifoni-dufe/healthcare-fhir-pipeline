-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 22: Gold Fact Tables
-- ============================================================

BEGIN;


-- ============================================================
-- 1. ENCOUNTER FACT
-- Grain: One row per encounter.
-- ============================================================

CREATE TABLE fhir_gold.fact_encounters (

    encounter_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    encounter_type_key BIGINT NOT NULL
        REFERENCES fhir_gold.dim_encounter_type(encounter_type_key),

    start_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    end_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    encounter_status VARCHAR NOT NULL,

    duration_seconds NUMERIC,

    age_at_encounter SMALLINT,

    CONSTRAINT uq_fact_encounter_patient
        UNIQUE (encounter_id, patient_key),

    CONSTRAINT ck_fact_encounter_dates
        CHECK (end_date_key >= start_date_key),

    CONSTRAINT ck_fact_encounter_duration
        CHECK (duration_seconds >= 0),

    CONSTRAINT ck_fact_encounter_age
        CHECK (age_at_encounter >= 0),

    CONSTRAINT ck_fact_encounter_duration_pair
        CHECK (
            (end_date_key IS NULL) =
            (duration_seconds IS NULL)
        )

);


-- ============================================================
-- 2. OBSERVATION FACT
-- Grain: One row per observation.
-- ============================================================

CREATE TABLE fhir_gold.fact_observations (

    observation_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    encounter_id UUID NOT NULL,

    clinical_code_key BIGINT
        REFERENCES fhir_gold.dim_clinical_code(clinical_code_key),

    effective_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    issued_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    observation_status VARCHAR NOT NULL,

    result_type VARCHAR NOT NULL,

    numeric_value NUMERIC,

    numeric_unit VARCHAR,

    numeric_code VARCHAR,

    numeric_system TEXT,

    CONSTRAINT fk_fact_observation_encounter
        FOREIGN KEY (encounter_id, patient_key)
        REFERENCES fhir_gold.fact_encounters(
            encounter_id, patient_key
        ),

    CONSTRAINT uq_fact_observation_context
        UNIQUE (observation_id, patient_key, encounter_id),

    CONSTRAINT ck_fact_observation_result_type
        CHECK (
            result_type IN ('numeric', 'coded', 'string', 'none')
        ),

    CONSTRAINT ck_fact_observation_numeric_result
        CHECK (
            (result_type = 'numeric') =
            (numeric_value IS NOT NULL)
        )

);


-- ============================================================
-- 3. OBSERVATION COMPONENT FACT
-- Grain: One row per observation and component index.
-- ============================================================

CREATE TABLE fhir_gold.fact_observation_components (

    observation_id UUID NOT NULL,

    component_index INTEGER NOT NULL,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    encounter_id UUID NOT NULL,

    clinical_code_key BIGINT
        REFERENCES fhir_gold.dim_clinical_code(clinical_code_key),

    effective_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    result_type VARCHAR NOT NULL,

    numeric_value NUMERIC,

    numeric_unit VARCHAR,

    numeric_code VARCHAR,

    numeric_system TEXT,

    CONSTRAINT pk_fact_observation_components
        PRIMARY KEY (observation_id, component_index),

    CONSTRAINT fk_fact_component_observation
        FOREIGN KEY (observation_id, patient_key, encounter_id)
        REFERENCES fhir_gold.fact_observations(
            observation_id, patient_key, encounter_id
        ),

    CONSTRAINT ck_fact_component_index
        CHECK (component_index >= 0),

    CONSTRAINT ck_fact_component_result_type
        CHECK (
            result_type IN ('numeric', 'coded', 'string', 'none')
        ),

    CONSTRAINT ck_fact_component_numeric_result
        CHECK (
            (result_type = 'numeric') =
            (numeric_value IS NOT NULL)
        )

);


-- ============================================================
-- 4. CONDITION FACT
-- Grain: One row per diagnosed or recorded condition.
-- ============================================================

CREATE TABLE fhir_gold.fact_conditions (

    condition_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    encounter_id UUID NOT NULL,

    clinical_code_key BIGINT
        REFERENCES fhir_gold.dim_clinical_code(clinical_code_key),

    onset_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    abatement_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    recorded_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    clinical_status_code VARCHAR,

    verification_status_code VARCHAR,

    CONSTRAINT fk_fact_condition_encounter
        FOREIGN KEY (encounter_id, patient_key)
        REFERENCES fhir_gold.fact_encounters(
            encounter_id, patient_key
        ),

    CONSTRAINT ck_fact_condition_dates
        CHECK (abatement_date_key >= onset_date_key)

);


-- ============================================================
-- 5. PROCEDURE FACT
-- Grain: One row per procedure.
-- ============================================================

CREATE TABLE fhir_gold.fact_procedures (

    procedure_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    encounter_id UUID NOT NULL,

    clinical_code_key BIGINT
        REFERENCES fhir_gold.dim_clinical_code(clinical_code_key),

    start_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    end_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    procedure_status VARCHAR NOT NULL,

    duration_seconds NUMERIC,

    CONSTRAINT fk_fact_procedure_encounter
        FOREIGN KEY (encounter_id, patient_key)
        REFERENCES fhir_gold.fact_encounters(
            encounter_id, patient_key
        ),

    CONSTRAINT ck_fact_procedure_dates
        CHECK (end_date_key >= start_date_key),

    CONSTRAINT ck_fact_procedure_duration
        CHECK (duration_seconds >= 0),

    CONSTRAINT ck_fact_procedure_duration_pair
        CHECK (
            (end_date_key IS NULL) =
            (duration_seconds IS NULL)
        )

);


-- ============================================================
-- 6. CLAIM FACT
-- Grain: One row per healthcare claim.
-- ============================================================

CREATE TABLE fhir_gold.fact_claims (

    claim_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    claim_type_key BIGINT
        REFERENCES fhir_gold.dim_claim_type(claim_type_key),

    created_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    billing_start_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    billing_end_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    claim_status VARCHAR NOT NULL,

    claim_use VARCHAR NOT NULL,

    total_amount NUMERIC,

    currency VARCHAR(3),

    CONSTRAINT uq_fact_claim_patient
        UNIQUE (claim_id, patient_key),

    CONSTRAINT ck_fact_claim_dates
        CHECK (billing_end_date_key >= billing_start_date_key),

    CONSTRAINT ck_fact_claim_money_pair
        CHECK (
            (total_amount IS NULL) = (currency IS NULL)
        ),

    CONSTRAINT ck_fact_claim_currency
        CHECK (currency = 'USD'),

    CONSTRAINT ck_fact_claim_finite_amount
        CHECK (
            total_amount NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        )

);


-- ============================================================
-- 7. EXPLANATION OF BENEFITS FACT
-- Grain: One row per explanation of benefits.
-- ============================================================

CREATE TABLE fhir_gold.fact_eob (

    eob_id UUID PRIMARY KEY,

    patient_key UUID NOT NULL
        REFERENCES fhir_gold.dim_patient(patient_key),

    claim_id UUID NOT NULL,

    claim_type_key BIGINT
        REFERENCES fhir_gold.dim_claim_type(claim_type_key),

    created_date_key INTEGER NOT NULL
        REFERENCES fhir_gold.dim_date(date_key),

    billing_start_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    billing_end_date_key INTEGER
        REFERENCES fhir_gold.dim_date(date_key),

    eob_status VARCHAR NOT NULL,

    claim_use VARCHAR NOT NULL,

    outcome VARCHAR NOT NULL,

    payment_amount NUMERIC,

    payment_currency VARCHAR(3),

    CONSTRAINT fk_fact_eob_claim
        FOREIGN KEY (claim_id, patient_key)
        REFERENCES fhir_gold.fact_claims(
            claim_id, patient_key
        ),

    CONSTRAINT ck_fact_eob_dates
        CHECK (billing_end_date_key >= billing_start_date_key),

    CONSTRAINT ck_fact_eob_money_pair
        CHECK (
            (payment_amount IS NULL) =
            (payment_currency IS NULL)
        ),

    CONSTRAINT ck_fact_eob_currency
        CHECK (payment_currency = 'USD'),

    CONSTRAINT ck_fact_eob_finite_amount
        CHECK (
            payment_amount NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        )

);

COMMIT;