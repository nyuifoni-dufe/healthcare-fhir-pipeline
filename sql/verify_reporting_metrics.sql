\set ON_ERROR_STOP on

BEGIN TRANSACTION READ ONLY;

SELECT 'Total Patients' AS metric,
       COUNT(*) AS value
FROM fhir_gold.dim_patient

UNION ALL
SELECT 'Total Encounters', COUNT(*)
FROM fhir_gold.fact_encounters

UNION ALL
SELECT 'Patients with Encounters', COUNT(DISTINCT patient_key)
FROM fhir_gold.fact_encounters

UNION ALL
SELECT 'Average Encounter Duration (Minutes)',
       ROUND(AVG(duration_seconds) / 60, 2)
FROM fhir_gold.fact_encounters

UNION ALL
SELECT 'Total Observations', COUNT(*)
FROM fhir_gold.fact_observations

UNION ALL
SELECT 'Total Observation Components', COUNT(*)
FROM fhir_gold.fact_observation_components

UNION ALL
SELECT 'Total Conditions', COUNT(*)
FROM fhir_gold.fact_conditions

UNION ALL
SELECT 'Total Procedures', COUNT(*)
FROM fhir_gold.fact_procedures

UNION ALL
SELECT 'Total Claims', COUNT(*)
FROM fhir_gold.fact_claims

UNION ALL
SELECT 'Total Claim Amount', ROUND(SUM(total_amount), 2)
FROM fhir_gold.fact_claims

UNION ALL
SELECT 'Total EOB Records', COUNT(*)
FROM fhir_gold.fact_eob

UNION ALL
SELECT 'Total EOB Payments', ROUND(SUM(payment_amount), 2)
FROM fhir_gold.fact_eob;


-- Validate patient demographics.

SELECT gender, COUNT(*) AS patients
FROM fhir_gold.dim_patient
GROUP BY gender
ORDER BY gender;


-- Validate payment distribution.

SELECT
    COUNT(*) FILTER (
        WHERE payment_amount > 0
    ) AS positive_payments,

    COUNT(*) FILTER (
        WHERE payment_amount = 0
    ) AS zero_payments,

    COUNT(*) FILTER (
        WHERE payment_amount IS NULL
    ) AS missing_payments,

    COUNT(*) FILTER (
        WHERE payment_amount < 0
    ) AS negative_payments

FROM fhir_gold.fact_eob;

COMMIT;