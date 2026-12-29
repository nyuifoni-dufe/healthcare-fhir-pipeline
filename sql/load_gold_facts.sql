-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 23: Gold Fact Population
-- Execute within a transaction.
-- ============================================================

\set ON_ERROR_STOP on

SET LOCAL TIME ZONE 'UTC';


-- ============================================================
-- 1. CLEAR PREVIOUS GOLD FACT SNAPSHOT
-- Delete child records before parent records.
-- Silver records and dimension keys remain unchanged.
-- ============================================================

DELETE FROM fhir_gold.fact_observation_components;
DELETE FROM fhir_gold.fact_observations;
DELETE FROM fhir_gold.fact_conditions;
DELETE FROM fhir_gold.fact_procedures;
DELETE FROM fhir_gold.fact_eob;
DELETE FROM fhir_gold.fact_claims;
DELETE FROM fhir_gold.fact_encounters;


-- ============================================================
-- 2. ENCOUNTER FACT
-- ============================================================

INSERT INTO fhir_gold.fact_encounters (

    encounter_id,
    patient_key,
    encounter_type_key,
    start_date_key,
    end_date_key,
    encounter_status,
    duration_seconds,
    age_at_encounter

)

SELECT

    e.encounter_id,
    e.patient_id,
    t.encounter_type_key,

    TO_CHAR(e.start_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(e.end_datetime, 'YYYYMMDD')::INTEGER,

    e.status,

    EXTRACT(EPOCH FROM (
        e.end_datetime - e.start_datetime
    )),

    CASE
        WHEN p.birth_date <= e.start_datetime::DATE
        THEN EXTRACT(
            YEAR FROM AGE(
                e.start_datetime::DATE,
                p.birth_date
            )
        )::SMALLINT
    END

FROM fhir.encounters e

JOIN fhir.patients p
    ON e.patient_id = p.patient_id

JOIN fhir_gold.dim_encounter_type t
    ON t.class_system = COALESCE(TRIM(e.class_system), '')
    AND t.class_code = TRIM(e.class_code);


-- ============================================================
-- 3. OBSERVATION FACT
-- ============================================================

INSERT INTO fhir_gold.fact_observations (

    observation_id,
    patient_key,
    encounter_id,
    clinical_code_key,
    effective_date_key,
    issued_date_key,
    observation_status,
    result_type,
    numeric_value,
    numeric_unit,
    numeric_code,
    numeric_system

)

SELECT

    o.observation_id,
    o.patient_id,
    o.encounter_id,
    d.clinical_code_key,

    TO_CHAR(o.effective_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(o.issued_datetime, 'YYYYMMDD')::INTEGER,

    o.status,

    CASE
        WHEN o.numeric_value IS NOT NULL THEN 'numeric'
        WHEN o.coded_value IS NOT NULL THEN 'coded'
        WHEN o.string_value IS NOT NULL THEN 'string'
        ELSE 'none'
    END,

    o.numeric_value,
    o.numeric_unit,
    o.numeric_code,
    o.numeric_system

FROM fhir.observations o

LEFT JOIN fhir_gold.dim_clinical_code d

    ON d.coding_system = COALESCE(
        TRIM(o.code_coding->0->>'system'), ''
    )

    AND d.clinical_code = TRIM(
        o.code_coding->0->>'code'
    );


-- ============================================================
-- 4. OBSERVATION COMPONENT FACT
-- Inherit patient, encounter and date from parent observation.
-- ============================================================

INSERT INTO fhir_gold.fact_observation_components (

    observation_id,
    component_index,
    patient_key,
    encounter_id,
    clinical_code_key,
    effective_date_key,
    result_type,
    numeric_value,
    numeric_unit,
    numeric_code,
    numeric_system

)

SELECT

    c.observation_id,
    c.component_index,
    o.patient_key,
    o.encounter_id,
    d.clinical_code_key,
    o.effective_date_key,

    CASE
        WHEN c.numeric_value IS NOT NULL THEN 'numeric'
        WHEN c.coded_value IS NOT NULL THEN 'coded'
        WHEN c.string_value IS NOT NULL THEN 'string'
        ELSE 'none'
    END,

    c.numeric_value,
    c.numeric_unit,
    c.numeric_code,
    c.numeric_system

FROM fhir.observation_components c

JOIN fhir_gold.fact_observations o
    ON c.observation_id = o.observation_id

LEFT JOIN fhir_gold.dim_clinical_code d

    ON d.coding_system = COALESCE(
        TRIM(c.code_coding->0->>'system'), ''
    )

    AND d.clinical_code = TRIM(
        c.code_coding->0->>'code'
    );


-- ============================================================
-- 5. CONDITION FACT
-- ============================================================

INSERT INTO fhir_gold.fact_conditions (

    condition_id,
    patient_key,
    encounter_id,
    clinical_code_key,
    onset_date_key,
    abatement_date_key,
    recorded_date_key,
    clinical_status_code,
    verification_status_code

)

SELECT

    c.condition_id,
    c.patient_id,
    c.encounter_id,
    d.clinical_code_key,

    TO_CHAR(c.onset_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(c.abatement_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(c.recorded_datetime, 'YYYYMMDD')::INTEGER,

    c.clinical_status->0->>'code',

    c.verification_status->0->>'code'

FROM fhir.conditions c

LEFT JOIN fhir_gold.dim_clinical_code d

    ON d.coding_system = COALESCE(
        TRIM(c.code_coding->0->>'system'), ''
    )

    AND d.clinical_code = TRIM(
        c.code_coding->0->>'code'
    );


-- ============================================================
-- 6. PROCEDURE FACT
-- ============================================================

INSERT INTO fhir_gold.fact_procedures (

    procedure_id,
    patient_key,
    encounter_id,
    clinical_code_key,
    start_date_key,
    end_date_key,
    procedure_status,
    duration_seconds

)

SELECT

    p.procedure_id,
    p.patient_id,
    p.encounter_id,
    d.clinical_code_key,

    TO_CHAR(p.start_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(p.end_datetime, 'YYYYMMDD')::INTEGER,

    p.status,

    EXTRACT(EPOCH FROM (
        p.end_datetime - p.start_datetime
    ))

FROM fhir.procedures p

LEFT JOIN fhir_gold.dim_clinical_code d

    ON d.coding_system = COALESCE(
        TRIM(p.code_coding->0->>'system'), ''
    )

    AND d.clinical_code = TRIM(
        p.code_coding->0->>'code'
    );


-- ============================================================
-- 7. CLAIM FACT
-- Preserve original monetary precision.
-- ============================================================

INSERT INTO fhir_gold.fact_claims (

    claim_id,
    patient_key,
    claim_type_key,
    created_date_key,
    billing_start_date_key,
    billing_end_date_key,
    claim_status,
    claim_use,
    total_amount,
    currency

)

SELECT

    c.claim_id,
    c.patient_id,
    d.claim_type_key,

    TO_CHAR(c.created_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(c.billing_start, 'YYYYMMDD')::INTEGER,

    TO_CHAR(c.billing_end, 'YYYYMMDD')::INTEGER,

    c.status,
    c.claim_use,
    c.total_amount,
    c.currency

FROM fhir.claims c

LEFT JOIN fhir_gold.dim_claim_type d

    ON d.coding_system = COALESCE(
        TRIM(c.claim_type->0->>'system'), ''
    )

    AND d.claim_type_code = TRIM(
        c.claim_type->0->>'code'
    );


-- ============================================================
-- 8. EXPLANATION OF BENEFITS FACT
-- ============================================================

INSERT INTO fhir_gold.fact_eob (

    eob_id,
    patient_key,
    claim_id,
    claim_type_key,
    created_date_key,
    billing_start_date_key,
    billing_end_date_key,
    eob_status,
    claim_use,
    outcome,
    payment_amount,
    payment_currency

)

SELECT

    e.eob_id,
    e.patient_id,
    e.claim_id,
    d.claim_type_key,

    TO_CHAR(e.created_datetime, 'YYYYMMDD')::INTEGER,

    TO_CHAR(e.billing_start, 'YYYYMMDD')::INTEGER,

    TO_CHAR(e.billing_end, 'YYYYMMDD')::INTEGER,

    e.status,
    e.claim_use,
    e.outcome,
    e.payment_amount,
    e.payment_currency

FROM fhir.explanation_of_benefits e

LEFT JOIN fhir_gold.dim_claim_type d

    ON d.coding_system = COALESCE(
        TRIM(e.claim_type->0->>'system'), ''
    )

    AND d.claim_type_code = TRIM(
        e.claim_type->0->>'code'
    );