-- ============================================================
-- Healthcare FHIR Pipeline
-- Day 22: Gold Layer Analytical Indexes
-- ============================================================

BEGIN;

-- Encounter indexes
CREATE INDEX ix_fact_encounters_patient
    ON fhir_gold.fact_encounters(patient_key);

CREATE INDEX ix_fact_encounters_type
    ON fhir_gold.fact_encounters(encounter_type_key);

CREATE INDEX ix_fact_encounters_start_date
    ON fhir_gold.fact_encounters(start_date_key);


-- Observation indexes
CREATE INDEX ix_fact_observations_patient
    ON fhir_gold.fact_observations(patient_key);

CREATE INDEX ix_fact_observations_clinical_code
    ON fhir_gold.fact_observations(clinical_code_key);

CREATE INDEX ix_fact_observations_effective_date
    ON fhir_gold.fact_observations(effective_date_key);

CREATE INDEX ix_fact_observations_encounter
    ON fhir_gold.fact_observations(encounter_id, patient_key);


-- Observation component indexes
CREATE INDEX ix_fact_components_patient
    ON fhir_gold.fact_observation_components(patient_key);

CREATE INDEX ix_fact_components_clinical_code
    ON fhir_gold.fact_observation_components(clinical_code_key);

CREATE INDEX ix_fact_components_effective_date
    ON fhir_gold.fact_observation_components(effective_date_key);


-- Condition indexes
CREATE INDEX ix_fact_conditions_patient
    ON fhir_gold.fact_conditions(patient_key);

CREATE INDEX ix_fact_conditions_clinical_code
    ON fhir_gold.fact_conditions(clinical_code_key);

CREATE INDEX ix_fact_conditions_onset_date
    ON fhir_gold.fact_conditions(onset_date_key);

CREATE INDEX ix_fact_conditions_recorded_date
    ON fhir_gold.fact_conditions(recorded_date_key);

CREATE INDEX ix_fact_conditions_encounter
    ON fhir_gold.fact_conditions(encounter_id, patient_key);


-- Procedure indexes
CREATE INDEX ix_fact_procedures_patient
    ON fhir_gold.fact_procedures(patient_key);

CREATE INDEX ix_fact_procedures_clinical_code
    ON fhir_gold.fact_procedures(clinical_code_key);

CREATE INDEX ix_fact_procedures_start_date
    ON fhir_gold.fact_procedures(start_date_key);

CREATE INDEX ix_fact_procedures_encounter
    ON fhir_gold.fact_procedures(encounter_id, patient_key);


-- Claim indexes
CREATE INDEX ix_fact_claims_patient
    ON fhir_gold.fact_claims(patient_key);

CREATE INDEX ix_fact_claims_type
    ON fhir_gold.fact_claims(claim_type_key);

CREATE INDEX ix_fact_claims_created_date
    ON fhir_gold.fact_claims(created_date_key);


-- Explanation of benefits indexes
CREATE INDEX ix_fact_eob_patient
    ON fhir_gold.fact_eob(patient_key);

CREATE INDEX ix_fact_eob_claim_type
    ON fhir_gold.fact_eob(claim_type_key);

CREATE INDEX ix_fact_eob_created_date
    ON fhir_gold.fact_eob(created_date_key);

CREATE INDEX ix_fact_eob_claim
    ON fhir_gold.fact_eob(claim_id, patient_key);

COMMIT;