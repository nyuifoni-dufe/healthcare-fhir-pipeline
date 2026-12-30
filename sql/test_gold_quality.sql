-- ==========================================================
-- Healthcare FHIR Data Engineering Pipeline
-- Day 25: Automated Gold Data Quality Testing
-- ==========================================================

\set ON_ERROR_STOP on

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;

DO $$
DECLARE

    table_mapping RECORD;
    silver_count BIGINT;
    gold_count BIGINT;
    invalid_count BIGINT;
    passed_checks INTEGER := 0;

BEGIN

    -- ======================================================
    -- 1. TABLE COMPLETENESS AND RECORD COUNT VALIDATION
    -- ======================================================

    FOR table_mapping IN

        SELECT *
        FROM (
            VALUES
                ('patients', 'dim_patient'),
                ('encounters', 'fact_encounters'),
                ('observations', 'fact_observations'),
                ('observation_components',
                 'fact_observation_components'),
                ('conditions', 'fact_conditions'),
                ('procedures', 'fact_procedures'),
                ('claims', 'fact_claims'),
                ('explanation_of_benefits', 'fact_eob')
        ) AS mapping(silver_table, gold_table)

    LOOP

        -- Count records in the Silver source table.

        EXECUTE FORMAT(
            'SELECT COUNT(*) FROM fhir.%I',
            table_mapping.silver_table
        )
        INTO silver_count;

        -- Count records in the corresponding Gold table.

        EXECUTE FORMAT(
            'SELECT COUNT(*) FROM fhir_gold.%I',
            table_mapping.gold_table
        )
        INTO gold_count;

        -- All eight source tables are expected to contain
        -- records in the current project dataset.

        IF silver_count = 0 OR gold_count = 0 THEN

            RAISE EXCEPTION
                'Completeness check failed: %',
                table_mapping.gold_table;

        END IF;

        -- Ensure Silver and Gold record counts match.

        IF silver_count <> gold_count THEN

            RAISE EXCEPTION
                'Record count mismatch: %, Silver=%, Gold=%',
                table_mapping.gold_table,
                silver_count,
                gold_count;

        END IF;

        passed_checks := passed_checks + 1;

        RAISE NOTICE
            '%: PASSED (Silver=%, Gold=%)',
            table_mapping.gold_table,
            silver_count,
            gold_count;

    END LOOP;


    -- ======================================================
    -- 2. CLINICAL CODE DISPLAY NAME VALIDATION
    -- ======================================================

    -- Collect clinical codings from all four Silver
    -- clinical resource tables.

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
            COALESCE(TRIM(coding->0->>'system'), '')
                AS coding_system,

            NULLIF(TRIM(coding->0->>'code'), '')
                AS clinical_code,

            NULLIF(TRIM(coding->0->>'display'), '')
                AS display_name

        FROM clinical_codings

    ),

    expected_codes AS (

        -- Reconstruct the expected display label using
        -- the documented Gold transformation rule.

        SELECT
            coding_system,
            clinical_code,
            MIN(display_name) AS display_name

        FROM extracted_codes

        WHERE clinical_code IS NOT NULL

        GROUP BY coding_system, clinical_code

    )

    SELECT COUNT(*)
    INTO invalid_count

    FROM expected_codes e

    LEFT JOIN fhir_gold.dim_clinical_code g
        ON e.coding_system = g.coding_system
        AND e.clinical_code = g.clinical_code

    WHERE g.clinical_code_key IS NULL
        OR e.display_name IS DISTINCT FROM g.display_name;

    IF invalid_count > 0 THEN

        RAISE EXCEPTION
            'Clinical dimension validation failed: % invalid codes',
            invalid_count;

    END IF;

    passed_checks := passed_checks + 1;

    RAISE NOTICE
        'Clinical code display names: PASSED';


    -- ======================================================
    -- 3. CLAIM TYPE DISPLAY NAME VALIDATION
    -- ======================================================

    WITH claim_codings AS (

        SELECT claim_type AS coding
        FROM fhir.claims

        UNION ALL

        SELECT claim_type
        FROM fhir.explanation_of_benefits

    ),

    extracted_codes AS (

        SELECT
            COALESCE(TRIM(coding->0->>'system'), '')
                AS coding_system,

            NULLIF(TRIM(coding->0->>'code'), '')
                AS claim_type_code,

            NULLIF(TRIM(coding->0->>'display'), '')
                AS display_name

        FROM claim_codings

    ),

    expected_codes AS (

        SELECT
            coding_system,
            claim_type_code,
            MIN(display_name) AS display_name

        FROM extracted_codes

        WHERE claim_type_code IS NOT NULL

        GROUP BY coding_system, claim_type_code

    )

    SELECT COUNT(*)
    INTO invalid_count

    FROM expected_codes e

    LEFT JOIN fhir_gold.dim_claim_type g
        ON e.coding_system = g.coding_system
        AND e.claim_type_code = g.claim_type_code

    WHERE g.claim_type_key IS NULL
        OR e.display_name IS DISTINCT FROM g.display_name;

    IF invalid_count > 0 THEN

        RAISE EXCEPTION
            'Claim type validation failed: % invalid codes',
            invalid_count;

    END IF;

    passed_checks := passed_checks + 1;

    RAISE NOTICE
        'Claim type display names: PASSED';


    -- ======================================================
    -- 4. FINAL QUALITY SUMMARY
    -- ======================================================

    RAISE NOTICE '----------------------------------------';
    RAISE NOTICE 'Total quality checks passed: %', passed_checks;
    RAISE NOTICE 'Gold data quality testing: PASSED';
    RAISE NOTICE '----------------------------------------';

END;
$$;

COMMIT;