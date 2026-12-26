
# Healthcare FHIR Data Quality Rules

## Purpose

Define the validation requirements for transforming FHIR
staging records into reliable Silver-layer datasets.

## Scope

The validation framework covers seven core resources:

- Patient
- Encounter
- Observation
- Condition
- Procedure
- Claim
- ExplanationOfBenefit

## Severity Levels

| Severity | Action |
| --- | --- |
| ERROR | Reject record and send to Verify |
| WARNING | Retain record and log the issue |

## General Validation Rules

| Rule ID | Dimension | Validation rule | Severity |
| --- | --- | --- | --- |
| GEN-001 | Completeness | Required fields must be populated | ERROR |
| GEN-002 | Validity | Resource IDs must be valid UUIDs | ERROR |
| GEN-003 | Uniqueness | Resource IDs must be unique within their resource type | ERROR |
| GEN-004 | Validity | Populated values must satisfy target data types | ERROR |
| GEN-005 | Referential integrity | Required foreign keys must resolve to accepted parent records | ERROR |
| GEN-006 | Validity | Populated JSON fields must contain valid JSON of the expected structure | ERROR |
| GEN-007 | Traceability | Source filename must be populated | ERROR |
| GEN-008 | Traceability | Source entry index must be a non-negative integer | ERROR |
| GEN-009 | Consistency | Staging resource type must match the expected resource | ERROR |

## Validation Principles

- Preserve original Bronze records.
- Do not invent missing values.
- Preserve optional fields as null where appropriate.
- Record all applicable rejection reasons.
- Do not silently discard duplicate records.
- Maintain source lineage throughout processing.
- Reconcile accepted and rejected source records.

## Reconciliation

Source records = Accepted records + Rejected records

Child-table rows are reconciled separately from source
resource counts.

## Rule Scope

The UUID requirement and target required-field constraints
are project-specific analytical requirements and are not
universal FHIR requirements.


## Patient Validation Rules

**Source:** `Patient.csv`

**Target:** `fhir.patients`

| Rule ID | Field | Validation rule | Severity |
| --- | --- | --- | --- |
| PAT-001 | patient_id | Must be populated, valid and unique | ERROR |
| PAT-002 | birth_date | Must contain a complete valid date | ERROR |
| PAT-003 | birth_date | Must not exceed the configured assessment date | ERROR |
| PAT-004 | gender | Must contain an approved gender code when populated | ERROR |
| PAT-005 | deceased_datetime | Must not precede the date of birth | ERROR |
| PAT-006 | multiple_birth_boolean, multiple_birth_integer | Both fields must not be populated simultaneously | ERROR |
| PAT-007 | multiple_birth_integer | Must be a positive integer when populated | ERROR |
| PAT-008 | given_name, family_name | Official name selection is missing or ambiguous | WARNING |
| PAT-009 | address | Address selection is ambiguous | WARNING |

### Allowed Gender Values

- male
- female
- other
- unknown

### Conditional Rules

- Deceased datetime is optional.
- Missing deceased datetime does not establish whether the
  patient is alive or deceased.
- Missing optional fields must remain null.
- Multiple-birth Boolean and integer values must not coexist.
- Ambiguous names and addresses must not be selected arbitrarily.

### Project-Specific Requirements

- Patient IDs must be UUIDs.
- Birth dates must be complete dates.
- Birth dates are evaluated against a configured assessment date.


## Encounter Validation Rules

**Source:** `Encounter.csv`

**Target:** `fhir.encounters`

| Rule ID | Field | Validation rule | Severity |
| --- | --- | --- | --- |
| ENC-001 | encounter_id | Must be populated, valid and unique | ERROR |
| ENC-002 | patient_id | Must reference an accepted Patient record | ERROR |
| ENC-003 | status | Must contain an approved Encounter status | ERROR |
| ENC-004 | class_code | Must be populated | ERROR |
| ENC-005 | start_datetime | Must contain a valid timezone-aware timestamp | ERROR |
| ENC-006 | end_datetime | Must contain a valid timezone-aware timestamp when populated | ERROR |
| ENC-007 | start_datetime, end_datetime | End datetime must not precede start datetime | ERROR |
| ENC-008 | end_datetime | Finished encounters should contain an end datetime | WARNING |
| ENC-009 | class_code | Unrecognized project encounter class requires review | WARNING |
| ENC-010 | status | Records entered in error are excluded from analytical loading | ERROR |

### Allowed Encounter Status Values

- planned
- arrived
- triaged
- in-progress
- onleave
- finished
- cancelled
- entered-in-error
- unknown

### Observed Encounter Class Codes

- AMB
- EMER
- IMP
- HH
- VR

### Conditional Rules

- Patient reference is mandatory for this project.
- End datetime is optional.
- Finished encounters without an end datetime generate a warning.
- When both timestamps exist, end must be equal to or later
  than start.
- Records with status entered-in-error are rejected under
  the analytical project policy.
- Previously unseen class codes require review rather than
  automatic rejection.


## Observation Validation Rules

**Source:** `Observation.csv`

**Target:** `fhir.observations`

| Rule ID | Field | Validation rule | Severity |
| --- | --- | --- | --- |
| OBS-001 | observation_id | Must be populated, valid and unique | ERROR |
| OBS-002 | patient_id | Must reference an accepted Patient record | ERROR |
| OBS-003 | encounter_id | Must reference an accepted Encounter when populated | ERROR |
| OBS-004 | patient_id, encounter_id | Referenced Encounter must belong to the same patient | ERROR |
| OBS-005 | status | Must contain an approved Observation status | ERROR |
| OBS-006 | effective_datetime | Must contain a valid timezone-aware timestamp | ERROR |
| OBS-007 | issued_datetime | Must contain a valid timestamp when populated | ERROR |
| OBS-008 | numeric_value | Must contain a finite numeric value when populated | ERROR |
| OBS-009 | numeric_unit | Missing measurement unit requires review | WARNING |
| OBS-010 | coded_value | Must contain a valid JSON array when populated | ERROR |
| OBS-011 | components | Must contain a valid JSON array of objects | ERROR |
| OBS-012 | result fields | At most one top-level result representation is permitted | ERROR |
| OBS-013 | result fields | No supported result or component requires review | WARNING |
| OBS-014 | status | Records entered in error are excluded from analytical loading | ERROR |
| OBS-015 | components | Each component must contain a code | ERROR |
| OBS-016 | components | Each component must satisfy result choice constraints | ERROR |

### Allowed Observation Status Values

- registered
- preliminary
- final
- amended
- corrected
- cancelled
- entered-in-error
- unknown

### Conditional Rules

- Numeric, coded and textual top-level result representations
  must not coexist.
- Components are not counted as a top-level result representation.
- Components must be validated individually.
- Invalid components cause the parent record to be rejected.
- Missing numeric values must not be replaced with zero.
- Negative measurements are not automatically invalid.
- Measurement-specific range validation is deferred until
  clinical codes and units are understood.


## Condition Validation Rules

**Source:** `Condition.csv`

**Target:** `fhir.conditions`

| Rule ID | Field | Validation rule | Severity |
| --- | --- |---| --- |
| CON-001 | condition_id | Must be populated, valid and unique | ERROR |
| CON-002 | patient_id | Must reference an accepted Patient record | ERROR |
| CON-003 | encounter_id | Must reference an accepted Encounter | ERROR |
| CON-004 | patient_id, encounter_id | Encounter must belong to the same patient | ERROR |
| CON-005 | clinical_status | Must contain valid clinical status coding when populated | ERROR |
| CON-006 | verification_status | Must contain valid verification status coding when populated | ERROR |
| CON-007 | code_coding | Must contain a valid JSON array with atleast one populated clinical code | ERROR |
| CON-008 | onset_datetime | Must contain a valid timestamp when populated | ERROR |
| CON-009 | abatement_datetime | Must contain a valid timestamp when populated | ERROR |
| CON-010 | recorded_datetime | Must contain a valid timestamp when populated | ERROR |
| CON-011 | onset_datetime, abatement_datetime | Abatement must not precede onset | ERROR |
| CON-012 | verification_status | Records entered in error are excluded from analytical loading | ERROR |
| CON-013 | abatement_datetime, clinical_status | Abated conditions must have an appropriate clinical status | ERROR |

### Allowed Clinical Status Values

- active
- recurrence
- relapse
- inactive
- remission
- resolved

### Allowed Verification Status Values

- unconfirmed
- provisional
- differential
- confirmed
- refuted
- entered-in-error

### Conditional Rules

- Missing abatement timestamps remain null.
- Abatement requires inactive, remission or resolved clinical status.
- Unconfirmed and refuted conditions must not be treated as confirmed diagnoses.
- Validate status codes together with their coding systems.


## Procedure Validation Rules

**Source:** `Procedure.csv`

**Target:** `fhir.procedures`

| Rule ID | Field | Validation rule | Severity |
| --- | --- |---| --- |
| PRO-001 | procedure_id | Must be populated, valid and unique | ERROR |
| PRO-002 | patient_id | Must reference an accepted Patient record | ERROR |
| PRO-003 | encounter_id | Must reference an accepted Encounter | ERROR |
| PRO-004 | patient_id, encounter_id | Encounter must belong to the same patient | ERROR |
| PRO-005 | status | Must contain an approved Procedure status | ERROR |
| PRO-006 | code_coding | Must contain a valid JSON array with atleast one populated clinical code | ERROR |
| PRO-007 | start_datetime | Must contain a valid timezone-aware timestamp | ERROR |
| PRO-008 | end_datetime | Must contain a valid timestamp when populated | ERROR |
| PRO-009 | start_datetime, end_datetime | End datetime must not precede start datetime | ERROR |
| PRO-010 | reason_code | Must contain a valid JSON array when populated | ERROR |
| PRO-011 | reason_reference | Must contain a valid JSON array when populated | ERROR |
| PRO-012 | status | Records entered in error are excluded from analytical loading | ERROR |
| PRO-013 | end_datetime | Completed procedures without an end timestamp require review | WARNING |

### Allowed Procedure Status Values

- preparation
- in-progress
- not-done
- on-hold
- stopped
- completed
- entered-in-error
- unknown

### Conditional Rules

- Missing optional procedure reasons remain null.
- End datetime must be equal to or later than start datetime.
- Completed procedures without end timestamps generate a warning.
- Non-completed procedures must not be counted as completed procedures in analytics.

### Clinical Relationship Consistency Validation

The patient associated with each clinical resource must
match the patient associated with its referenced encounter.

| Resource | Records Validated | Patient Mismatches | Unresolved Encounters | Status |
|---|---:|---:|---:|---|
| Observation | 60,184 | 0 | 0 | PASS |
| Condition | 4,017 | 0 | 0 | PASS |
| Procedure | 19,245 | 0 | 0 | PASS |
| **Total** | **83,446** | **0** | **0** | **PASS** |

#### Findings

- All clinical resources reference existing encounters.
- All referenced encounters belong to the correct patient.
- No patient relationship mismatches were detected.
- No unresolved encounter references were detected.

**Validation Result:** PASSED

## Financial Data Quality Profiling

### Resources Evaluated

- Claim
- ExplanationOfBenefit

### Financial Profiling Results

| Validation Metric | Claim | ExplanationOfBenefit |
|---|---:|---:|
| Total Records | 14,016 | 14,016 |
| Missing Amounts | 0 | 0 |
| Invalid Amounts | 0 | 0 |
| Negative Amounts | 0 | 0 |
| Zero Amounts | 0 | 6,468 |
| Missing Currencies | 0 | 0 |
| Incomplete Amount-Currency Pairs | 0 | 0 |
| Currency | USD | USD |

### Key Findings

- All monetary amounts are valid finite decimal values.
- All financial records contain currency information.
- All financial records use USD.
- No negative monetary amounts were detected.
- All Claim records contain positive total amounts.
- Approximately 46.15% of ExplanationOfBenefit records
  contain zero payment amounts.

### Preliminary Validation Decisions

- Monetary amounts will be processed using Python Decimal.
- PostgreSQL NUMERIC will be used for monetary columns.
- Invalid monetary values will be classified as errors.
- Incomplete amount-currency pairs will be classified as errors.
- Negative monetary amounts will require further review.
- Zero payment amounts will not automatically be rejected.

### Overall Status

Initial financial profiling: PASSED

Zero-payment relationship investigation: PENDING

## Claim Validation Rules

| Rule ID | Validation Rule | Severity |
|---|---|---|
| CLM-001 | Claim ID must be present and a valid UUID | ERROR |
| CLM-002 | Claim ID must be unique within the Claim table | ERROR |
| CLM-003 | Patient reference must resolve to an accepted Patient record | ERROR |
| CLM-004 | Status must contain a supported value | ERROR |
| CLM-005 | Claim type must contain valid coding information | ERROR |
| CLM-006 | Claim use must contain a supported value | ERROR |
| CLM-007 | Created datetime must be present and valid | ERROR |
| CLM-008 | Billing period dates must be valid when populated | ERROR |
| CLM-009 | Billing period end must not precede its start | ERROR |
| CLM-010 | Total amount must be a finite decimal when populated | ERROR |
| CLM-011 | Total amount and currency must be populated together | ERROR |
| CLM-012 | Currency must belong to the configured currency list | ERROR |
| CLM-013 | Negative total amounts require investigation | WARNING |
| CLM-014 | Zero total amounts require investigation | WARNING |
| CLM-015 | JSON array fields must contain valid JSON arrays | ERROR |
| CLM-016 | Records marked entered-in-error must be excluded from Silver | ERROR |

## ExplanationOfBenefit Validation Rules

| Rule ID | Validation Rule | Severity |
|---|---|---|
| EOB-001 | EOB ID must be present and a valid UUID | ERROR |
| EOB-002 | EOB ID must be unique within the EOB table | ERROR |
| EOB-003 | Patient reference must resolve to an accepted Patient record | ERROR |
| EOB-004 | Claim reference must resolve to an accepted Claim record | ERROR |
| EOB-005 | EOB patient must match the referenced Claim patient | ERROR |
| EOB-006 | Status must contain a supported value | ERROR |
| EOB-007 | Claim type must contain valid coding information | ERROR |
| EOB-008 | Claim use must contain a supported value | ERROR |
| EOB-009 | Outcome must contain a supported value | ERROR |
| EOB-010 | Created datetime must be present and valid | ERROR |
| EOB-011 | Billing period dates must be valid when populated | ERROR |
| EOB-012 | Billing period end must not precede its start | ERROR |
| EOB-013 | Payment amount must be a finite decimal when populated | ERROR |
| EOB-014 | Payment amount and currency must be populated together | ERROR |
| EOB-015 | Currency must belong to the configured currency list | ERROR |
| EOB-016 | Negative payment amounts require investigation | WARNING |
| EOB-017 | JSON array fields must contain valid JSON arrays | ERROR |
| EOB-018 | Records marked entered-in-error must be excluded from Silver | ERROR |
| EOB-019 | Processing outcome of error requires investigation | WARNING |

## Zero-Payment Investigation

### Validation Results

| Claim Category | Positive Payment | Zero Payment | Total |
|---|---:|---:|---:|
| Non-prescription | 7,548 | 0 | 7,548 |
| Prescription | 0 | 6,468 | 6,468 |
| **Total** | **7,548** | **6,468** | **14,016** |

### Findings

- All ExplanationOfBenefit records reference existing Claims.
- All prescription claims have zero-payment EOB records.
- All non-prescription claims have positive-payment EOB records.
- Zero payments represent an observed dataset pattern rather
  than an automatic data quality failure.

### Business Rules

- Zero-payment EOB records are permitted.
- Negative amounts are flagged for investigation.
- Monetary values are preserved without rounding during extraction.
- Python Decimal is used for monetary validation.
- PostgreSQL NUMERIC is used for monetary storage.
- Claim and EOB patient relationships must be consistent.
- One-to-one Claim and EOB cardinality is an observed dataset
  characteristic, not a universal FHIR constraint.

### Scope

These validation rules are designed for the project's Silver
layer and are not a complete FHIR conformance specification.

**Zero-Payment Investigation Status:** PASSED

## Financial Date Validation Results

| Validation Check | Claim | ExplanationOfBenefit |
|---|---:|---:|
| Total Records | 14,016 | 14,016 |
| Invalid or Missing Created Timestamps | 0 | 0 |
| Invalid Billing Start | 0 | 0 |
| Invalid Billing End | 0 | 0 |
| Invalid Billing Periods | 0 | 0 |

### Categorical Validation

| Resource | Field | Observed Value | Records |
|---|---|---|---:|
| Claim | Status | active | 14,016 |
| Claim | Use | claim | 14,016 |
| ExplanationOfBenefit | Status | active | 14,016 |
| ExplanationOfBenefit | Use | claim | 14,016 |
| ExplanationOfBenefit | Outcome | complete | 14,016 |

### Findings

- All required creation timestamps are valid.
- No invalid populated billing timestamps were detected.
- No billing period chronological inconsistencies were detected.
- All observed categorical values are supported.

**Validation Status:** PASSED

