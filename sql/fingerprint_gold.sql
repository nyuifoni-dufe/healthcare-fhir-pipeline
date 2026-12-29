-- ============================================================
-- Gold Layer Repeat-Run Content Verification
-- ============================================================

\set ON_ERROR_STOP on

WITH gold_records AS (

    SELECT
        'dim_patient' AS table_name,
        TO_JSONB(t) AS record_data
    FROM fhir_gold.dim_patient t

    UNION ALL

    SELECT 'dim_date', TO_JSONB(t)
    FROM fhir_gold.dim_date t

    UNION ALL

    SELECT 'dim_encounter_type', TO_JSONB(t)
    FROM fhir_gold.dim_encounter_type t

    UNION ALL

    SELECT 'dim_clinical_code', TO_JSONB(t)
    FROM fhir_gold.dim_clinical_code t

    UNION ALL

    SELECT 'dim_claim_type', TO_JSONB(t)
    FROM fhir_gold.dim_claim_type t

    UNION ALL

    SELECT 'fact_encounters', TO_JSONB(t)
    FROM fhir_gold.fact_encounters t

    UNION ALL

    SELECT 'fact_observations', TO_JSONB(t)
    FROM fhir_gold.fact_observations t

    UNION ALL

    SELECT 'fact_observation_components', TO_JSONB(t)
    FROM fhir_gold.fact_observation_components t

    UNION ALL

    SELECT 'fact_conditions', TO_JSONB(t)
    FROM fhir_gold.fact_conditions t

    UNION ALL

    SELECT 'fact_procedures', TO_JSONB(t)
    FROM fhir_gold.fact_procedures t

    UNION ALL

    SELECT 'fact_claims', TO_JSONB(t)
    FROM fhir_gold.fact_claims t

    UNION ALL

    SELECT 'fact_eob', TO_JSONB(t)
    FROM fhir_gold.fact_eob t

),

record_fingerprints AS (

    SELECT
        table_name,

        ENCODE(
            SHA256(
                CONVERT_TO(record_data::TEXT, 'UTF8')
            ),
            'hex'
        ) AS record_hash

    FROM gold_records

)

SELECT

    table_name,

    COUNT(*) AS record_count,

    ENCODE(
        SHA256(
            CONVERT_TO(
                STRING_AGG(
                    record_hash,
                    '' ORDER BY record_hash
                ),
                'UTF8'
            )
        ),
        'hex'
    ) AS content_fingerprint

FROM record_fingerprints

GROUP BY table_name

ORDER BY table_name;