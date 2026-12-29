-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 23: Gold Coding Inventory
-- ============================================================

\set ON_ERROR_STOP on

BEGIN TRANSACTION READ ONLY;

WITH coding_inventory AS (

    SELECT
        'observations' AS resource,
        code_coding AS coding
    FROM fhir.observations

    UNION ALL

    SELECT 'observation_components', code_coding
    FROM fhir.observation_components

    UNION ALL

    SELECT 'conditions', code_coding
    FROM fhir.conditions

    UNION ALL

    SELECT 'procedures', code_coding
    FROM fhir.procedures

    UNION ALL

    SELECT 'claims', claim_type
    FROM fhir.claims

    UNION ALL

    SELECT 'explanation_of_benefits', claim_type
    FROM fhir.explanation_of_benefits

)

SELECT
    resource,

    COUNT(*) AS total_records,

    COUNT(*) FILTER (
        WHERE JSONB_ARRAY_LENGTH(coding) > 1
    ) AS multiple_codings,

    COUNT(*) FILTER (
        WHERE NULLIF(
            TRIM(coding->0->>'code'), ''
        ) IS NULL
    ) AS missing_first_code,

    COUNT(*) FILTER (
        WHERE NULLIF(
            TRIM(coding->0->>'system'), ''
        ) IS NULL
    ) AS missing_first_system

FROM coding_inventory

GROUP BY resource
ORDER BY resource;

COMMIT;