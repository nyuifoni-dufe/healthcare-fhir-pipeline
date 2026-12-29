-- ============================================================
-- Healthcare FHIR Pipeline
-- Transactional Gold Layer Refresh
-- ============================================================

\set ON_ERROR_STOP on

BEGIN ISOLATION LEVEL REPEATABLE READ;

LOCK TABLE fhir_gold.dim_patient
IN SHARE ROW EXCLUSIVE MODE;

\echo '--- Loading Gold Dimensions ---'

\ir load_gold_dimensions.sql

\echo '--- Loading Gold Facts ---'

\ir load_gold_facts.sql

\echo '--- Verifying Gold Data ---'

\ir verify_gold_data.sql

COMMIT;

\echo 'Gold refresh transaction: COMMITTED'