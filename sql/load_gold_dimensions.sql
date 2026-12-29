-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 23: Gold Dimension Population
--
-- Execute within a transaction.
-- Preserve existing dimension keys during repeat execution.
-- ============================================================

\set ON_ERROR_STOP on

SET LOCAL TIME ZONE 'UTC';


-- ============================================================
-- 1. PATIENT DIMENSION
-- ============================================================

INSERT INTO fhir_gold.dim_patient (
    patient_key,
    gender,
    birth_year,
    state,
    country,
    is_deceased
)

SELECT
    patient_id,
    gender,
    EXTRACT(YEAR FROM birth_date)::SMALLINT,
    state,
    country,
    deceased_datetime IS NOT NULL
FROM fhir.patients

ON CONFLICT (patient_key)

DO UPDATE SET
    gender = EXCLUDED.gender,
    birth_year = EXCLUDED.birth_year,
    state = EXCLUDED.state,
    country = EXCLUDED.country,
    is_deceased = EXCLUDED.is_deceased;


-- ============================================================
-- 2. DATE DIMENSION
-- Generate a continuous calendar covering all event dates.
-- ============================================================

WITH event_dates AS (

    SELECT start_datetime AS event_time
    FROM fhir.encounters

    UNION ALL

    SELECT end_datetime
    FROM fhir.encounters

    UNION ALL

    SELECT effective_datetime
    FROM fhir.observations

    UNION ALL

    SELECT issued_datetime
    FROM fhir.observations

    UNION ALL

    SELECT onset_datetime
    FROM fhir.conditions

    UNION ALL

    SELECT abatement_datetime
    FROM fhir.conditions

    UNION ALL

    SELECT recorded_datetime
    FROM fhir.conditions

    UNION ALL

    SELECT start_datetime
    FROM fhir.procedures

    UNION ALL

    SELECT end_datetime
    FROM fhir.procedures

    UNION ALL

    SELECT created_datetime
    FROM fhir.claims

    UNION ALL

    SELECT billing_start
    FROM fhir.claims

    UNION ALL

    SELECT billing_end
    FROM fhir.claims

    UNION ALL

    SELECT created_datetime
    FROM fhir.explanation_of_benefits

    UNION ALL

    SELECT billing_start
    FROM fhir.explanation_of_benefits

    UNION ALL

    SELECT billing_end
    FROM fhir.explanation_of_benefits

),

date_boundaries AS (

    SELECT
        MIN((event_time AT TIME ZONE 'UTC')::DATE)
            AS minimum_date,

        MAX((event_time AT TIME ZONE 'UTC')::DATE)
            AS maximum_date

    FROM event_dates
    WHERE event_time IS NOT NULL

),

calendar AS (

    SELECT
        GENERATE_SERIES(
            minimum_date::TIMESTAMP,
            maximum_date::TIMESTAMP,
            INTERVAL '1 day'
        )::DATE AS calendar_date

    FROM date_boundaries

)

INSERT INTO fhir_gold.dim_date (

    date_key,
    full_date,
    calendar_year,
    calendar_quarter,
    month_number,
    month_name,
    day_of_month,
    day_of_week,
    day_name,
    is_weekend

)

SELECT
    TO_CHAR(calendar_date, 'YYYYMMDD')::INTEGER,
    calendar_date,
    EXTRACT(YEAR FROM calendar_date)::SMALLINT,
    EXTRACT(QUARTER FROM calendar_date)::SMALLINT,
    EXTRACT(MONTH FROM calendar_date)::SMALLINT,
    TO_CHAR(calendar_date, 'FMMonth'),
    EXTRACT(DAY FROM calendar_date)::SMALLINT,
    EXTRACT(ISODOW FROM calendar_date)::SMALLINT,
    TO_CHAR(calendar_date, 'FMDay'),
    EXTRACT(ISODOW FROM calendar_date) IN (6, 7)

FROM calendar

ON CONFLICT (date_key) DO NOTHING;


-- ============================================================
-- 3. ENCOUNTER TYPE DIMENSION
-- ============================================================

INSERT INTO fhir_gold.dim_encounter_type (
    class_system,
    class_code
)

SELECT DISTINCT
    COALESCE(TRIM(class_system), ''),
    TRIM(class_code)

FROM fhir.encounters

ORDER BY 1, 2

ON CONFLICT (class_system, class_code)
DO NOTHING;


-- ============================================================
-- 4. CLINICAL CODE DIMENSION
-- Combine coding classifications from four clinical sources.
-- ============================================================

WITH clinical_codings AS (

    SELECT code_coding AS coding
    FROM fhir.observations

    UNION ALL

    SELECT code_coding
    FROM fhir.observation_components

    UNION ALL

    SELECT code_coding
    FROM fhir.conditions

    UNION ALL

    SELECT code_coding
    FROM fhir.procedures

),

extracted_codes AS (

    SELECT

        COALESCE(
            TRIM(coding->0->>'system'), ''
        ) AS coding_system,

        NULLIF(
            TRIM(coding->0->>'code'), ''
        ) AS clinical_code,

        NULLIF(
            TRIM(coding->0->>'display'), ''
        ) AS display_name

    FROM clinical_codings

)

INSERT INTO fhir_gold.dim_clinical_code (

    coding_system,
    clinical_code,
    display_name

)

SELECT
    coding_system,
    clinical_code,
    MIN(display_name)

FROM extracted_codes

WHERE clinical_code IS NOT NULL

GROUP BY
    coding_system,
    clinical_code

ORDER BY
    coding_system,
    clinical_code

ON CONFLICT (coding_system, clinical_code)

DO UPDATE SET
    display_name = EXCLUDED.display_name;


-- ============================================================
-- 5. CLAIM TYPE DIMENSION
-- Shared by claims and explanations of benefits.
-- ============================================================

WITH claim_codings AS (

    SELECT claim_type AS coding
    FROM fhir.claims

    UNION ALL

    SELECT claim_type
    FROM fhir.explanation_of_benefits

),

extracted_codes AS (

    SELECT

        COALESCE(
            TRIM(coding->0->>'system'), ''
        ) AS coding_system,

        NULLIF(
            TRIM(coding->0->>'code'), ''
        ) AS claim_type_code,

        NULLIF(
            TRIM(coding->0->>'display'), ''
        ) AS display_name

    FROM claim_codings

)

INSERT INTO fhir_gold.dim_claim_type (

    coding_system,
    claim_type_code,
    display_name

)

SELECT
    coding_system,
    claim_type_code,
    MIN(display_name)

FROM extracted_codes

WHERE claim_type_code IS NOT NULL

GROUP BY
    coding_system,
    claim_type_code

ORDER BY
    coding_system,
    claim_type_code

ON CONFLICT (coding_system, claim_type_code)

DO UPDATE SET
    display_name = EXCLUDED.display_name;