-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 23: Independent Gold Data Reconciliation
-- ============================================================

\set ON_ERROR_STOP on

SET LOCAL TIME ZONE 'UTC';

DO $$
DECLARE
    r RECORD;

    total_source BIGINT := 0;
    total_gold BIGINT := 0;

    silver_claim_total NUMERIC;
    gold_claim_total NUMERIC;

    silver_eob_total NUMERIC;
    gold_eob_total NUMERIC;

BEGIN

    -- ========================================================
    -- 1. RECORD AND ATTRIBUTE RECONCILIATION
    -- Decode Gold dimension keys into descriptive values.
    -- Compare against the original Silver attributes.
    -- ========================================================

    FOR r IN

        WITH source_rows(resource, record_key, attributes) AS (

            -- Patients
            SELECT
                'patients',
                patient_id::TEXT,
                JSONB_BUILD_ARRAY(
                    gender,
                    EXTRACT(YEAR FROM birth_date),
                    state,
                    country,
                    deceased_datetime IS NOT NULL
                )
            FROM fhir.patients

            UNION ALL

            -- Encounters
            SELECT
                'encounters',
                e.encounter_id::TEXT,
                JSONB_BUILD_ARRAY(
                    e.patient_id,
                    COALESCE(TRIM(e.class_system), ''),
                    TRIM(e.class_code),
                    e.start_datetime::DATE,
                    e.end_datetime::DATE,
                    e.status,
                    EXTRACT(EPOCH FROM (
                        e.end_datetime - e.start_datetime
                    )),
                    CASE
                        WHEN p.birth_date <= e.start_datetime::DATE
                        THEN EXTRACT(YEAR FROM AGE(
                            e.start_datetime::DATE,
                            p.birth_date
                        ))
                    END
                )
            FROM fhir.encounters e
            JOIN fhir.patients p
                ON p.patient_id = e.patient_id

            UNION ALL

            -- Observations
            SELECT
                'observations',
                observation_id::TEXT,
                JSONB_BUILD_ARRAY(
                    patient_id,
                    encounter_id,
                    COALESCE(TRIM(code_coding->0->>'system'), ''),
                    TRIM(code_coding->0->>'code'),
                    effective_datetime::DATE,
                    issued_datetime::DATE,
                    status,
                    CASE
                        WHEN numeric_value IS NOT NULL THEN 'numeric'
                        WHEN coded_value IS NOT NULL THEN 'coded'
                        WHEN string_value IS NOT NULL THEN 'string'
                        ELSE 'none'
                    END,
                    numeric_value,
                    numeric_unit,
                    numeric_code,
                    numeric_system
                )
            FROM fhir.observations

            UNION ALL

            -- Observation components
            SELECT
                'observation_components',
                c.observation_id::TEXT || ':' || c.component_index,
                JSONB_BUILD_ARRAY(
                    o.patient_id,
                    o.encounter_id,
                    COALESCE(TRIM(c.code_coding->0->>'system'), ''),
                    TRIM(c.code_coding->0->>'code'),
                    o.effective_datetime::DATE,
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
                )
            FROM fhir.observation_components c
            JOIN fhir.observations o
                ON o.observation_id = c.observation_id

            UNION ALL

            -- Conditions
            SELECT
                'conditions',
                condition_id::TEXT,
                JSONB_BUILD_ARRAY(
                    patient_id,
                    encounter_id,
                    COALESCE(TRIM(code_coding->0->>'system'), ''),
                    TRIM(code_coding->0->>'code'),
                    onset_datetime::DATE,
                    abatement_datetime::DATE,
                    recorded_datetime::DATE,
                    clinical_status->0->>'code',
                    verification_status->0->>'code'
                )
            FROM fhir.conditions

            UNION ALL

            -- Procedures
            SELECT
                'procedures',
                procedure_id::TEXT,
                JSONB_BUILD_ARRAY(
                    patient_id,
                    encounter_id,
                    COALESCE(TRIM(code_coding->0->>'system'), ''),
                    TRIM(code_coding->0->>'code'),
                    start_datetime::DATE,
                    end_datetime::DATE,
                    status,
                    EXTRACT(EPOCH FROM (
                        end_datetime - start_datetime
                    ))
                )
            FROM fhir.procedures

            UNION ALL

            -- Claims
            SELECT
                'claims',
                claim_id::TEXT,
                JSONB_BUILD_ARRAY(
                    patient_id,
                    COALESCE(TRIM(claim_type->0->>'system'), ''),
                    TRIM(claim_type->0->>'code'),
                    created_datetime::DATE,
                    billing_start::DATE,
                    billing_end::DATE,
                    status,
                    claim_use,
                    total_amount,
                    currency
                )
            FROM fhir.claims

            UNION ALL

            -- Explanation of benefits
            SELECT
                'explanation_of_benefits',
                eob_id::TEXT,
                JSONB_BUILD_ARRAY(
                    patient_id,
                    claim_id,
                    COALESCE(TRIM(claim_type->0->>'system'), ''),
                    TRIM(claim_type->0->>'code'),
                    created_datetime::DATE,
                    billing_start::DATE,
                    billing_end::DATE,
                    status,
                    claim_use,
                    outcome,
                    payment_amount,
                    payment_currency
                )
            FROM fhir.explanation_of_benefits

        ),

        gold_rows(resource, record_key, attributes) AS (

            -- Patients
            SELECT
                'patients',
                patient_key::TEXT,
                JSONB_BUILD_ARRAY(
                    gender,
                    birth_year,
                    state,
                    country,
                    is_deceased
                )
            FROM fhir_gold.dim_patient

            UNION ALL

            -- Encounters
            SELECT
                'encounters',
                f.encounter_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    d.class_system,
                    d.class_code,
                    TO_DATE(f.start_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.end_date_key::TEXT, 'YYYYMMDD'),
                    f.encounter_status,
                    f.duration_seconds,
                    f.age_at_encounter
                )
            FROM fhir_gold.fact_encounters f
            LEFT JOIN fhir_gold.dim_encounter_type d
                ON f.encounter_type_key = d.encounter_type_key

            UNION ALL

            -- Observations
            SELECT
                'observations',
                f.observation_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    f.encounter_id,
                    d.coding_system,
                    d.clinical_code,
                    TO_DATE(f.effective_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.issued_date_key::TEXT, 'YYYYMMDD'),
                    f.observation_status,
                    f.result_type,
                    f.numeric_value,
                    f.numeric_unit,
                    f.numeric_code,
                    f.numeric_system
                )
            FROM fhir_gold.fact_observations f
            LEFT JOIN fhir_gold.dim_clinical_code d
                ON f.clinical_code_key = d.clinical_code_key

            UNION ALL

            -- Observation components
            SELECT
                'observation_components',
                f.observation_id::TEXT || ':' || f.component_index,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    f.encounter_id,
                    d.coding_system,
                    d.clinical_code,
                    TO_DATE(f.effective_date_key::TEXT, 'YYYYMMDD'),
                    f.result_type,
                    f.numeric_value,
                    f.numeric_unit,
                    f.numeric_code,
                    f.numeric_system
                )
            FROM fhir_gold.fact_observation_components f
            LEFT JOIN fhir_gold.dim_clinical_code d
                ON f.clinical_code_key = d.clinical_code_key

            UNION ALL

            -- Conditions
            SELECT
                'conditions',
                f.condition_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    f.encounter_id,
                    d.coding_system,
                    d.clinical_code,
                    TO_DATE(f.onset_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.abatement_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.recorded_date_key::TEXT, 'YYYYMMDD'),
                    f.clinical_status_code,
                    f.verification_status_code
                )
            FROM fhir_gold.fact_conditions f
            LEFT JOIN fhir_gold.dim_clinical_code d
                ON f.clinical_code_key = d.clinical_code_key

            UNION ALL

            -- Procedures
            SELECT
                'procedures',
                f.procedure_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    f.encounter_id,
                    d.coding_system,
                    d.clinical_code,
                    TO_DATE(f.start_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.end_date_key::TEXT, 'YYYYMMDD'),
                    f.procedure_status,
                    f.duration_seconds
                )
            FROM fhir_gold.fact_procedures f
            LEFT JOIN fhir_gold.dim_clinical_code d
                ON f.clinical_code_key = d.clinical_code_key

            UNION ALL

            -- Claims
            SELECT
                'claims',
                f.claim_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    d.coding_system,
                    d.claim_type_code,
                    TO_DATE(f.created_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.billing_start_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.billing_end_date_key::TEXT, 'YYYYMMDD'),
                    f.claim_status,
                    f.claim_use,
                    f.total_amount,
                    f.currency
                )
            FROM fhir_gold.fact_claims f
            LEFT JOIN fhir_gold.dim_claim_type d
                ON f.claim_type_key = d.claim_type_key

            UNION ALL

            -- Explanation of benefits
            SELECT
                'explanation_of_benefits',
                f.eob_id::TEXT,
                JSONB_BUILD_ARRAY(
                    f.patient_key,
                    f.claim_id,
                    d.coding_system,
                    d.claim_type_code,
                    TO_DATE(f.created_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.billing_start_date_key::TEXT, 'YYYYMMDD'),
                    TO_DATE(f.billing_end_date_key::TEXT, 'YYYYMMDD'),
                    f.eob_status,
                    f.claim_use,
                    f.outcome,
                    f.payment_amount,
                    f.payment_currency
                )
            FROM fhir_gold.fact_eob f
            LEFT JOIN fhir_gold.dim_claim_type d
                ON f.claim_type_key = d.claim_type_key

        )

        SELECT

            COALESCE(s.resource, g.resource) AS resource,

            COUNT(s.record_key) AS source_count,

            COUNT(g.record_key) AS gold_count,

            COUNT(*) FILTER (
                WHERE g.record_key IS NULL
            ) AS missing_records,

            COUNT(*) FILTER (
                WHERE s.record_key IS NULL
            ) AS unexpected_records,

            COUNT(*) FILTER (
                WHERE s.record_key IS NOT NULL
                  AND g.record_key IS NOT NULL
                  AND s.attributes IS DISTINCT FROM g.attributes
            ) AS mismatched_records

        FROM source_rows s

        FULL JOIN gold_rows g
            ON s.resource = g.resource
            AND s.record_key = g.record_key

        GROUP BY COALESCE(s.resource, g.resource)

        ORDER BY resource

    LOOP

        RAISE NOTICE
            '%: Silver=%, Gold=%, Missing=%, Unexpected=%, Mismatched=%',
            r.resource,
            r.source_count,
            r.gold_count,
            r.missing_records,
            r.unexpected_records,
            r.mismatched_records;

        IF r.missing_records <> 0
            OR r.unexpected_records <> 0
            OR r.mismatched_records <> 0
        THEN
            RAISE EXCEPTION
                'Reconciliation failed for %',
                r.resource;
        END IF;

        total_source := total_source + r.source_count;
        total_gold := total_gold + r.gold_count;

    END LOOP;

    IF total_source = 0 OR total_source <> total_gold THEN
        RAISE EXCEPTION 'Overall record reconciliation failed';
    END IF;

    RAISE NOTICE 'Total Silver records: %', total_source;
    RAISE NOTICE 'Total reconciled Gold records: %', total_gold;

    RAISE NOTICE 'Record and attribute reconciliation: PASSED';


    -- ========================================================
    -- 2. DATE DIMENSION VALIDATION
    -- ========================================================

    IF NOT EXISTS (
        SELECT 1 FROM fhir_gold.dim_date
    ) THEN
        RAISE EXCEPTION 'Date dimension is empty';
    END IF;

    IF EXISTS (

        SELECT 1
        FROM fhir_gold.dim_date

        WHERE full_date <> TO_DATE(date_key::TEXT, 'YYYYMMDD')

           OR calendar_year <> EXTRACT(YEAR FROM full_date)

           OR calendar_quarter <> EXTRACT(QUARTER FROM full_date)

           OR month_number <> EXTRACT(MONTH FROM full_date)

           OR month_name <> TO_CHAR(full_date, 'FMMonth')

           OR day_of_month <> EXTRACT(DAY FROM full_date)

           OR day_of_week <> EXTRACT(ISODOW FROM full_date)

           OR day_name <> TO_CHAR(full_date, 'FMDay')

           OR is_weekend <> (
               EXTRACT(ISODOW FROM full_date) IN (6, 7)
           )

    ) THEN
        RAISE EXCEPTION 'Invalid calendar attributes';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM fhir_gold.dim_date
        HAVING COUNT(*) <> MAX(full_date) - MIN(full_date) + 1
    ) THEN
        RAISE EXCEPTION 'Date dimension contains gaps';
    END IF;

    RAISE NOTICE 'Date dimension validation: PASSED';


    -- ========================================================
    -- 3. FINANCIAL RECONCILIATION
    -- ========================================================

    SELECT SUM(total_amount)
    INTO silver_claim_total
    FROM fhir.claims;

    SELECT SUM(total_amount)
    INTO gold_claim_total
    FROM fhir_gold.fact_claims;

    IF silver_claim_total IS DISTINCT FROM gold_claim_total THEN
        RAISE EXCEPTION 'Claim amount reconciliation failed';
    END IF;

    RAISE NOTICE 'Silver claim total: %', silver_claim_total;
    RAISE NOTICE 'Gold claim total: %', gold_claim_total;
    RAISE NOTICE 'Claim financial reconciliation: PASSED';


    SELECT SUM(payment_amount)
    INTO silver_eob_total
    FROM fhir.explanation_of_benefits;

    SELECT SUM(payment_amount)
    INTO gold_eob_total
    FROM fhir_gold.fact_eob;

    IF silver_eob_total IS DISTINCT FROM gold_eob_total THEN
        RAISE EXCEPTION 'EOB payment reconciliation failed';
    END IF;

    RAISE NOTICE 'Silver EOB payment total: %', silver_eob_total;
    RAISE NOTICE 'Gold EOB payment total: %', gold_eob_total;
    RAISE NOTICE 'EOB financial reconciliation: PASSED';

    RAISE NOTICE 'Overall Gold data reconciliation: PASSED';

END;
$$;