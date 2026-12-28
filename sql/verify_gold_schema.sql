-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 22: Independent Gold Schema Verification
-- ============================================================

\set ON_ERROR_STOP on

BEGIN TRANSACTION READ ONLY;

DO $$
DECLARE
    schema_differences INTEGER;
    constraint_count INTEGER;
    invalid_constraints INTEGER;
    invalid_indexes INTEGER;
    index_count INTEGER;
    constraint_spec RECORD;

BEGIN

    -- Verify that the Gold schema exists.
    IF NOT EXISTS (
        SELECT 1
        FROM pg_namespace
        WHERE nspname = 'fhir_gold'
    ) THEN
        RAISE EXCEPTION 'Gold schema does not exist';
    END IF;

    RAISE NOTICE 'Gold schema existence: PASSED';


    -- Verify schema ownership.
    IF NOT EXISTS (
        SELECT 1
        FROM pg_namespace
        WHERE nspname = 'fhir_gold'
          AND pg_get_userbyid(nspowner) = 'fhir_pipeline_user'
    ) THEN
        RAISE EXCEPTION 'Unexpected Gold schema owner';
    END IF;

    RAISE NOTICE 'Gold schema ownership: PASSED';


    -- Verify expected tables and column counts.
    WITH expected(table_name, column_count) AS (
        VALUES
            ('dim_patient', 6),
            ('dim_date', 10),
            ('dim_encounter_type', 3),
            ('dim_clinical_code', 4),
            ('dim_claim_type', 4),
            ('fact_encounters', 8),
            ('fact_observations', 12),
            ('fact_observation_components', 11),
            ('fact_conditions', 9),
            ('fact_procedures', 8),
            ('fact_claims', 10),
            ('fact_eob', 12)
    ),

    actual AS (
        SELECT
            table_name,
            COUNT(*) AS column_count
        FROM information_schema.columns
        WHERE table_schema = 'fhir_gold'
        GROUP BY table_name
    )

    SELECT COUNT(*)
    INTO schema_differences
    FROM expected e
    FULL JOIN actual a
        ON e.table_name = a.table_name
    WHERE e.table_name IS NULL
       OR a.table_name IS NULL
       OR e.column_count <> a.column_count;

    IF schema_differences <> 0 THEN
        RAISE EXCEPTION
            'Gold table inventory mismatch: % differences',
            schema_differences;
    END IF;

    RAISE NOTICE 'Gold table and column inventory: PASSED';


    -- Verify the expected quantity of each constraint type.
    FOR constraint_spec IN
        SELECT *
        FROM (
            VALUES
                ('p', 'Primary keys', 12),
                ('f', 'Foreign keys', 35),
                ('u', 'Unique constraints', 7),
                ('c', 'Check constraints', 31)
        ) AS expected(
            constraint_type,
            constraint_name,
            expected_count
        )

    LOOP

        SELECT COUNT(*)
        INTO constraint_count
        FROM pg_constraint
        WHERE connamespace = 'fhir_gold'::regnamespace
          AND contype::TEXT = constraint_spec.constraint_type;

        IF constraint_count <> constraint_spec.expected_count THEN

            RAISE EXCEPTION
                '% mismatch: expected %, found %',
                constraint_spec.constraint_name,
                constraint_spec.expected_count,
                constraint_count;

        END IF;

        RAISE NOTICE
            '%: PASSED (%)',
            constraint_spec.constraint_name,
            constraint_count;

    END LOOP;


    -- Verify that all foreign keys reference Gold tables.
    IF EXISTS (
        SELECT 1
        FROM pg_constraint c
        JOIN pg_class t
            ON t.oid = c.confrelid
        JOIN pg_namespace n
            ON n.oid = t.relnamespace
        WHERE c.connamespace = 'fhir_gold'::regnamespace
          AND c.contype = 'f'
          AND n.nspname <> 'fhir_gold'
    ) THEN
        RAISE EXCEPTION
            'Unexpected external foreign key reference';
    END IF;

    RAISE NOTICE 'Gold foreign key targets: PASSED';


    -- Verify constraint validation status.
    SELECT COUNT(*)
    INTO invalid_constraints
    FROM pg_constraint
    WHERE connamespace = 'fhir_gold'::regnamespace
      AND NOT convalidated;

    IF invalid_constraints <> 0 THEN
        RAISE EXCEPTION 'Unvalidated Gold constraints detected';
    END IF;

    RAISE NOTICE 'Constraint validation status: PASSED';


    -- Verify index inventory and validity.
    SELECT COUNT(*)
    INTO index_count
    FROM pg_indexes
    WHERE schemaname = 'fhir_gold';

    IF index_count <> 45 THEN
        RAISE EXCEPTION
            'Expected 45 indexes, found %',
            index_count;
    END IF;

    SELECT COUNT(*)
    INTO invalid_indexes
    FROM pg_index i
    JOIN pg_class t
        ON t.oid = i.indrelid
    JOIN pg_namespace n
        ON n.oid = t.relnamespace
    WHERE n.nspname = 'fhir_gold'
      AND (NOT i.indisvalid OR NOT i.indisready);

    IF invalid_indexes <> 0 THEN
        RAISE EXCEPTION 'Invalid Gold indexes detected';
    END IF;

    RAISE NOTICE 'Index inventory and validity: PASSED';
    RAISE NOTICE 'Overall Gold schema verification: PASSED';

END;
$$;

COMMIT;