-- ==========================================================
-- Healthcare FHIR Data Engineering Pipeline
-- Day 25: Automated Reporting Account Security Testing
-- ==========================================================

\set ON_ERROR_STOP on

BEGIN TRANSACTION READ ONLY;

DO $$
DECLARE

    table_record RECORD;
    readable_tables INTEGER := 0;
    row_count BIGINT;

BEGIN

    -- ======================================================
    -- 1. VERIFY REPORTING ACCOUNT IDENTITY
    -- ======================================================

    IF CURRENT_USER <> 'fhir_reporting_user'
        OR SESSION_USER <> 'fhir_reporting_user'
    THEN

        RAISE EXCEPTION
            'Test must run as the reporting account';

    END IF;

    RAISE NOTICE 'Reporting account identity: PASSED';


    -- ======================================================
    -- 2. VERIFY RESTRICTED ROLE PRIVILEGES
    -- ======================================================

    IF EXISTS (

        SELECT 1
        FROM pg_roles

        WHERE rolname = CURRENT_USER
            AND (
                rolsuper
                OR rolcreatedb
                OR rolcreaterole
                OR rolreplication
                OR rolbypassrls
                OR NOT rolcanlogin
            )

    ) THEN

        RAISE EXCEPTION
            'Reporting account has invalid role privileges';

    END IF;

    -- Ensure the reporting role has no role memberships
    -- that could provide additional privileges.

    IF EXISTS (

        SELECT 1
        FROM pg_auth_members

        WHERE member = (
            SELECT oid
            FROM pg_roles
            WHERE rolname = CURRENT_USER
        )

    ) THEN

        RAISE EXCEPTION
            'Unexpected reporting role membership';

    END IF;

    RAISE NOTICE 'Restricted role privileges: PASSED';


    -- ======================================================
    -- 3. VERIFY DEFAULT READ-ONLY CONFIGURATION
    -- ======================================================

    IF CURRENT_SETTING('default_transaction_read_only')
        <> 'on'
    THEN

        RAISE EXCEPTION
            'Default read-only configuration is disabled';

    END IF;

    RAISE NOTICE 'Default read-only configuration: PASSED';


    -- ======================================================
    -- 4. VERIFY DATABASE AND SCHEMA PERMISSIONS
    -- ======================================================

    IF NOT HAS_DATABASE_PRIVILEGE(
        CURRENT_USER,
        CURRENT_DATABASE(),
        'CONNECT'
    ) OR HAS_DATABASE_PRIVILEGE(
        CURRENT_USER,
        CURRENT_DATABASE(),
        'CREATE'
    ) THEN

        RAISE EXCEPTION
            'Invalid database privileges';

    END IF;

    IF NOT HAS_SCHEMA_PRIVILEGE(
        CURRENT_USER,
        'fhir_gold',
        'USAGE'
    ) THEN

        RAISE EXCEPTION
            'Gold schema access is missing';

    END IF;

    IF HAS_SCHEMA_PRIVILEGE(
        CURRENT_USER,
        'fhir_gold',
        'CREATE'
    ) THEN

        RAISE EXCEPTION
            'Reporting account can create Gold objects';

    END IF;

    RAISE NOTICE 'Gold schema permissions: PASSED';


    -- Verify isolation from Silver and metadata schemas.

    IF HAS_SCHEMA_PRIVILEGE(
        CURRENT_USER,
        'fhir',
        'USAGE, CREATE'
    ) OR HAS_SCHEMA_PRIVILEGE(
        CURRENT_USER,
        'fhir_metadata',
        'USAGE, CREATE'
    ) THEN

        RAISE EXCEPTION
            'Unauthorized access to restricted schemas';

    END IF;

    RAISE NOTICE 'Silver and metadata isolation: PASSED';


    -- ======================================================
    -- 5. VERIFY GOLD TABLE PERMISSIONS
    -- ======================================================

    FOR table_record IN

        SELECT
            c.oid,
            c.relname AS table_name

        FROM pg_catalog.pg_class c

        JOIN pg_catalog.pg_namespace n
            ON c.relnamespace = n.oid

        WHERE n.nspname = 'fhir_gold'
            AND c.relkind IN ('r', 'p')

        ORDER BY c.relname

    LOOP

        -- Verify SELECT permission.

        IF NOT HAS_TABLE_PRIVILEGE(
            CURRENT_USER,
            table_record.oid,
            'SELECT'
        ) THEN

            RAISE EXCEPTION
                'Missing SELECT permission: %',
                table_record.table_name;

        END IF;

        -- Verify that modification privileges are absent.

        IF HAS_TABLE_PRIVILEGE(
            CURRENT_USER,
            table_record.oid,
            'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
        ) OR HAS_ANY_COLUMN_PRIVILEGE(
            CURRENT_USER,
            table_record.oid,
            'INSERT, UPDATE, REFERENCES'
        ) THEN

            RAISE EXCEPTION
                'Unauthorized write privileges: %',
                table_record.table_name;

        END IF;

        -- Execute an actual read operation.

        EXECUTE FORMAT(
            'SELECT COUNT(*) FROM %I.%I',
            'fhir_gold',
            table_record.table_name
        )
        INTO row_count;

        readable_tables := readable_tables + 1;

        RAISE NOTICE
            '%: Read access PASSED, Records=%',
            table_record.table_name,
            row_count;

    END LOOP;

    IF readable_tables <> 12 THEN

        RAISE EXCEPTION
            'Unexpected Gold table count: %',
            readable_tables;

    END IF;


    -- ======================================================
    -- 6. FINAL SECURITY SUMMARY
    -- ======================================================

    RAISE NOTICE '----------------------------------------';
    RAISE NOTICE 'Readable Gold tables: %', readable_tables;
    RAISE NOTICE 'Writable Gold tables: 0';
    RAISE NOTICE 'Reporting account security: PASSED';
    RAISE NOTICE '----------------------------------------';

END;
$$;

COMMIT;