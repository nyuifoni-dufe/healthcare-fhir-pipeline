/*
Script: create_tables.sql

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Create the finalized PostgreSQL relational schema
    for validated Silver healthcare data.

Responsibilities:
    1. Create eight relational tables.
    2. Define PostgreSQL data types and nullability.
    3. Enforce primary and foreign keys.
    4. Enforce composite patient relationships.
    5. Implement data quality check constraints.
    6. Create supporting database indexes.
*/


-- =========================================================
-- 1. BEGIN DATABASE TRANSACTION
-- =========================================================

-- All schema changes must succeed together.
-- A failed operation prevents a partial schema deployment.

BEGIN;


-- =========================================================
-- 2. CREATE PATIENTS TABLE
-- =========================================================

CREATE TABLE fhir.patients (

    patient_id UUID NOT NULL,

    given_name VARCHAR,
    family_name VARCHAR,
    gender VARCHAR NOT NULL,

    birth_date DATE NOT NULL,
    deceased_datetime TIMESTAMPTZ,

    city VARCHAR,
    state VARCHAR,
    country VARCHAR,

    multiple_birth_boolean BOOLEAN,
    multiple_birth_integer INTEGER,

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    -- Primary key
    CONSTRAINT pk_patients
        PRIMARY KEY (patient_id),

    -- Supported administrative gender values
    CONSTRAINT ck_patients_gender
        CHECK (
            gender IN (
                'male',
                'female',
                'other',
                'unknown'
            )
        ),

    -- Only one multiple-birth representation is permitted.
    CONSTRAINT ck_patients_multiple_birth
        CHECK (
            multiple_birth_boolean IS NULL
            OR multiple_birth_integer IS NULL
        ),

    -- Source lineage validation
    CONSTRAINT ck_patients_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_patients_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 3. CREATE ENCOUNTERS TABLE
-- =========================================================

CREATE TABLE fhir.encounters (

    encounter_id UUID NOT NULL,
    patient_id UUID NOT NULL,

    status VARCHAR NOT NULL,
    class_code VARCHAR NOT NULL,
    class_system VARCHAR,

    start_datetime TIMESTAMPTZ NOT NULL,
    end_datetime TIMESTAMPTZ,

    encounter_type JSONB,
    reason_code JSONB,

    provider_reference TEXT,
    discharge_disposition TEXT,

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_encounters
        PRIMARY KEY (encounter_id),

    -- Supports composite foreign keys from clinical tables.
    CONSTRAINT uq_encounters_patient
        UNIQUE (encounter_id, patient_id),

    CONSTRAINT fk_encounters_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    CONSTRAINT ck_encounters_status
        CHECK (
            status IN (
                'planned',
                'arrived',
                'triaged',
                'in-progress',
                'onleave',
                'finished',
                'cancelled',
                'unknown'
            )
        ),

    -- End timestamp may be missing.
    CONSTRAINT ck_encounters_period
        CHECK (end_datetime >= start_datetime),

    -- Validate nested JSON array structures.
    CONSTRAINT ck_encounters_type_json
        CHECK (JSONB_TYPEOF(encounter_type) = 'array'),

    CONSTRAINT ck_encounters_reason_json
        CHECK (JSONB_TYPEOF(reason_code) = 'array'),

    CONSTRAINT ck_encounters_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_encounters_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 4. CREATE OBSERVATIONS TABLE
-- =========================================================

CREATE TABLE fhir.observations (

    observation_id UUID NOT NULL,
    patient_id UUID NOT NULL,
    encounter_id UUID NOT NULL,

    status VARCHAR NOT NULL,

    category JSONB,
    code_coding JSONB NOT NULL,
    code_text TEXT,

    effective_datetime TIMESTAMPTZ NOT NULL,
    issued_datetime TIMESTAMPTZ,

    numeric_value NUMERIC,
    numeric_unit VARCHAR,
    numeric_code VARCHAR,
    numeric_system TEXT,

    coded_value JSONB,
    coded_value_text TEXT,
    string_value TEXT,

    components JSONB,

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_observations
        PRIMARY KEY (observation_id),

    CONSTRAINT fk_observations_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    -- Verify that the Encounter belongs to the Patient.
    CONSTRAINT fk_observations_encounter_patient
        FOREIGN KEY (encounter_id, patient_id)
        REFERENCES fhir.encounters(encounter_id, patient_id),

    CONSTRAINT ck_observations_status
        CHECK (
            status IN (
                'registered',
                'preliminary',
                'final',
                'amended',
                'corrected',
                'cancelled',
                'unknown'
            )
        ),

    -- A parent Observation may have zero or one
    -- supported top-level result representation.
    CONSTRAINT ck_observations_result_type
        CHECK (
            (numeric_value IS NOT NULL)::INTEGER
            + (
                coded_value IS NOT NULL
                OR coded_value_text IS NOT NULL
            )::INTEGER
            + (string_value IS NOT NULL)::INTEGER
            <= 1
        ),

    -- Reject special non-finite numeric values.
    CONSTRAINT ck_observations_finite_numeric
        CHECK (
            numeric_value NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        ),

    CONSTRAINT ck_observations_category_json
        CHECK (JSONB_TYPEOF(category) = 'array'),

    CONSTRAINT ck_observations_coding_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(code_coding) = 'array'
                THEN JSONB_ARRAY_LENGTH(code_coding) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_observations_coded_value_json
        CHECK (JSONB_TYPEOF(coded_value) = 'array'),

    CONSTRAINT ck_observations_components_json
        CHECK (JSONB_TYPEOF(components) = 'array'),

    CONSTRAINT ck_observations_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_observations_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 5. CREATE OBSERVATION COMPONENTS TABLE
-- =========================================================

CREATE TABLE fhir.observation_components (

    observation_id UUID NOT NULL,
    component_index INTEGER NOT NULL,

    code_coding JSONB NOT NULL,
    code_text TEXT,

    numeric_value NUMERIC,
    numeric_unit VARCHAR,
    numeric_code VARCHAR,
    numeric_system TEXT,

    coded_value JSONB,
    coded_value_text TEXT,
    string_value TEXT,

    -- Composite primary key uniquely identifies
    -- a component within its parent Observation.
    CONSTRAINT pk_observation_components
        PRIMARY KEY (observation_id, component_index),

    CONSTRAINT fk_components_observation
        FOREIGN KEY (observation_id)
        REFERENCES fhir.observations(observation_id),

    CONSTRAINT ck_components_index
        CHECK (component_index >= 0),

    -- Each component requires exactly one supported result.
    CONSTRAINT ck_components_result_type
        CHECK (
            (numeric_value IS NOT NULL)::INTEGER
            + (
                coded_value IS NOT NULL
                OR coded_value_text IS NOT NULL
            )::INTEGER
            + (string_value IS NOT NULL)::INTEGER
            = 1
        ),

    CONSTRAINT ck_components_finite_numeric
        CHECK (
            numeric_value NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        ),

    CONSTRAINT ck_components_coding_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(code_coding) = 'array'
                THEN JSONB_ARRAY_LENGTH(code_coding) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_components_coded_value_json
        CHECK (JSONB_TYPEOF(coded_value) = 'array')
);


-- =========================================================
-- 6. CREATE CONDITIONS TABLE
-- =========================================================

CREATE TABLE fhir.conditions (

    condition_id UUID NOT NULL,
    patient_id UUID NOT NULL,
    encounter_id UUID NOT NULL,

    category JSONB,
    clinical_status JSONB,
    verification_status JSONB,

    code_coding JSONB NOT NULL,
    code_text TEXT,

    onset_datetime TIMESTAMPTZ,
    abatement_datetime TIMESTAMPTZ,
    recorded_datetime TIMESTAMPTZ,

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_conditions
        PRIMARY KEY (condition_id),

    CONSTRAINT fk_conditions_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    CONSTRAINT fk_conditions_encounter_patient
        FOREIGN KEY (encounter_id, patient_id)
        REFERENCES fhir.encounters(encounter_id, patient_id),

    CONSTRAINT ck_conditions_period
        CHECK (abatement_datetime >= onset_datetime),

    CONSTRAINT ck_conditions_category_json
        CHECK (JSONB_TYPEOF(category) = 'array'),

    CONSTRAINT ck_conditions_clinical_status_json
        CHECK (JSONB_TYPEOF(clinical_status) = 'array'),

    CONSTRAINT ck_conditions_verification_status_json
        CHECK (JSONB_TYPEOF(verification_status) = 'array'),

    CONSTRAINT ck_conditions_coding_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(code_coding) = 'array'
                THEN JSONB_ARRAY_LENGTH(code_coding) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_conditions_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_conditions_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 7. CREATE PROCEDURES TABLE
-- =========================================================

CREATE TABLE fhir.procedures (

    procedure_id UUID NOT NULL,
    patient_id UUID NOT NULL,
    encounter_id UUID NOT NULL,

    status VARCHAR NOT NULL,

    code_coding JSONB NOT NULL,
    code_text TEXT,

    start_datetime TIMESTAMPTZ NOT NULL,
    end_datetime TIMESTAMPTZ,

    location_reference TEXT,
    location_name TEXT,

    reason_code JSONB,
    reason_reference JSONB,

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_procedures
        PRIMARY KEY (procedure_id),

    CONSTRAINT fk_procedures_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    CONSTRAINT fk_procedures_encounter_patient
        FOREIGN KEY (encounter_id, patient_id)
        REFERENCES fhir.encounters(encounter_id, patient_id),

    CONSTRAINT ck_procedures_status
        CHECK (
            status IN (
                'preparation',
                'in-progress',
                'not-done',
                'on-hold',
                'stopped',
                'completed',
                'unknown'
            )
        ),

    CONSTRAINT ck_procedures_period
        CHECK (end_datetime >= start_datetime),

    CONSTRAINT ck_procedures_coding_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(code_coding) = 'array'
                THEN JSONB_ARRAY_LENGTH(code_coding) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_procedures_reason_code_json
        CHECK (JSONB_TYPEOF(reason_code) = 'array'),

    CONSTRAINT ck_procedures_reason_reference_json
        CHECK (JSONB_TYPEOF(reason_reference) = 'array'),

    CONSTRAINT ck_procedures_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_procedures_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 8. CREATE CLAIMS TABLE
-- =========================================================

CREATE TABLE fhir.claims (

    claim_id UUID NOT NULL,
    patient_id UUID NOT NULL,

    status VARCHAR NOT NULL,
    claim_type JSONB NOT NULL,
    claim_use VARCHAR NOT NULL,

    created_datetime TIMESTAMPTZ NOT NULL,
    billing_start TIMESTAMPTZ,
    billing_end TIMESTAMPTZ,

    provider_reference TEXT,
    facility_reference TEXT,
    prescription_reference TEXT,

    priority JSONB,
    insurance JSONB,
    diagnoses JSONB,
    procedures JSONB,
    claim_items JSONB,
    supporting_info JSONB,

    -- Unconstrained NUMERIC preserves source precision.
    total_amount NUMERIC,
    currency VARCHAR(3),

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_claims
        PRIMARY KEY (claim_id),

    CONSTRAINT uq_claims_patient
        UNIQUE (claim_id, patient_id),

    CONSTRAINT fk_claims_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    CONSTRAINT ck_claims_status
        CHECK (
            status IN (
                'active',
                'cancelled',
                'draft'
            )
        ),

    CONSTRAINT ck_claims_use
        CHECK (
            claim_use IN (
                'claim',
                'preauthorization',
                'predetermination'
            )
        ),

    CONSTRAINT ck_claims_billing_period
        CHECK (billing_end >= billing_start),

    -- Both monetary fields must be present together.
    CONSTRAINT ck_claims_money_pair
        CHECK (
            (total_amount IS NULL) = (currency IS NULL)
        ),

    CONSTRAINT ck_claims_currency
        CHECK (currency IN ('USD')),

    CONSTRAINT ck_claims_finite_amount
        CHECK (
            total_amount NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        ),

    CONSTRAINT ck_claims_type_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(claim_type) = 'array'
                THEN JSONB_ARRAY_LENGTH(claim_type) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_claims_priority_json
        CHECK (JSONB_TYPEOF(priority) = 'array'),

    CONSTRAINT ck_claims_insurance_json
        CHECK (JSONB_TYPEOF(insurance) = 'array'),

    CONSTRAINT ck_claims_diagnoses_json
        CHECK (JSONB_TYPEOF(diagnoses) = 'array'),

    CONSTRAINT ck_claims_procedures_json
        CHECK (JSONB_TYPEOF(procedures) = 'array'),

    CONSTRAINT ck_claims_items_json
        CHECK (JSONB_TYPEOF(claim_items) = 'array'),

    CONSTRAINT ck_claims_supporting_info_json
        CHECK (JSONB_TYPEOF(supporting_info) = 'array'),

    CONSTRAINT ck_claims_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_claims_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 9. CREATE EXPLANATION OF BENEFITS TABLE
-- =========================================================

CREATE TABLE fhir.explanation_of_benefits (

    eob_id UUID NOT NULL,
    patient_id UUID NOT NULL,
    claim_id UUID NOT NULL,

    status VARCHAR NOT NULL,
    claim_type JSONB NOT NULL,
    claim_use VARCHAR NOT NULL,
    outcome VARCHAR NOT NULL,

    created_datetime TIMESTAMPTZ NOT NULL,
    billing_start TIMESTAMPTZ,
    billing_end TIMESTAMPTZ,

    provider_reference TEXT,
    facility_reference TEXT,
    insurer_name TEXT,

    insurance JSONB,
    diagnoses JSONB,
    care_team JSONB,
    claim_items JSONB,
    contained_resources JSONB,
    benefit_totals JSONB,

    payment_amount NUMERIC,
    payment_currency VARCHAR(3),

    source_file TEXT NOT NULL,
    source_entry_index INTEGER NOT NULL,
    source_full_url TEXT NOT NULL,

    CONSTRAINT pk_explanation_of_benefits
        PRIMARY KEY (eob_id),

    CONSTRAINT fk_eobs_patient
        FOREIGN KEY (patient_id)
        REFERENCES fhir.patients(patient_id),

    -- Verify Claim existence and Patient ownership.
    CONSTRAINT fk_eobs_claim_patient
        FOREIGN KEY (claim_id, patient_id)
        REFERENCES fhir.claims(claim_id, patient_id),

    CONSTRAINT ck_eobs_status
        CHECK (
            status IN (
                'active',
                'cancelled',
                'draft'
            )
        ),

    CONSTRAINT ck_eobs_use
        CHECK (
            claim_use IN (
                'claim',
                'preauthorization',
                'predetermination'
            )
        ),

    CONSTRAINT ck_eobs_outcome
        CHECK (
            outcome IN (
                'queued',
                'complete',
                'error',
                'partial'
            )
        ),

    CONSTRAINT ck_eobs_billing_period
        CHECK (billing_end >= billing_start),

    CONSTRAINT ck_eobs_money_pair
        CHECK (
            (payment_amount IS NULL)
            = (payment_currency IS NULL)
        ),

    CONSTRAINT ck_eobs_currency
        CHECK (payment_currency IN ('USD')),

    -- Zero payments are permitted.
    CONSTRAINT ck_eobs_finite_amount
        CHECK (
            payment_amount NOT IN (
                'NaN'::NUMERIC,
                'Infinity'::NUMERIC,
                '-Infinity'::NUMERIC
            )
        ),

    CONSTRAINT ck_eobs_type_json
        CHECK (
            CASE
                WHEN JSONB_TYPEOF(claim_type) = 'array'
                THEN JSONB_ARRAY_LENGTH(claim_type) > 0
                ELSE FALSE
            END
        ),

    CONSTRAINT ck_eobs_insurance_json
        CHECK (JSONB_TYPEOF(insurance) = 'array'),

    CONSTRAINT ck_eobs_diagnoses_json
        CHECK (JSONB_TYPEOF(diagnoses) = 'array'),

    CONSTRAINT ck_eobs_care_team_json
        CHECK (JSONB_TYPEOF(care_team) = 'array'),

    CONSTRAINT ck_eobs_items_json
        CHECK (JSONB_TYPEOF(claim_items) = 'array'),

    CONSTRAINT ck_eobs_contained_json
        CHECK (JSONB_TYPEOF(contained_resources) = 'array'),

    CONSTRAINT ck_eobs_totals_json
        CHECK (JSONB_TYPEOF(benefit_totals) = 'array'),

    CONSTRAINT ck_eobs_entry_index
        CHECK (source_entry_index >= 0),

    CONSTRAINT ck_eobs_source_lineage
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(source_full_url) <> ''
        )
);


-- =========================================================
-- 10. CREATE SUPPORTING DATABASE INDEXES
-- =========================================================

-- Patient encounter history
CREATE INDEX ix_encounters_patient_start
    ON fhir.encounters(patient_id, start_datetime);


-- Patient clinical observation history
CREATE INDEX ix_observations_patient_effective
    ON fhir.observations(patient_id, effective_datetime);


-- Observation composite foreign key
CREATE INDEX ix_observations_encounter_patient
    ON fhir.observations(encounter_id, patient_id);


-- Patient condition history
CREATE INDEX ix_conditions_patient_onset
    ON fhir.conditions(patient_id, onset_datetime);


-- Condition composite foreign key
CREATE INDEX ix_conditions_encounter_patient
    ON fhir.conditions(encounter_id, patient_id);


-- Patient procedure history
CREATE INDEX ix_procedures_patient_start
    ON fhir.procedures(patient_id, start_datetime);


-- Procedure composite foreign key
CREATE INDEX ix_procedures_encounter_patient
    ON fhir.procedures(encounter_id, patient_id);


-- Patient financial claims history
CREATE INDEX ix_claims_patient_created
    ON fhir.claims(patient_id, created_datetime);


-- Patient benefit history
CREATE INDEX ix_eobs_patient_created
    ON fhir.explanation_of_benefits(patient_id, created_datetime);


-- Benefit composite foreign key
CREATE INDEX ix_eobs_claim_patient
    ON fhir.explanation_of_benefits(claim_id, patient_id);


-- =========================================================
-- 11. COMMIT DATABASE TRANSACTION
-- =========================================================

COMMIT;