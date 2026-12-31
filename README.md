# Healthcare FHIR Pipeline

## Project Overview

An end-to-end healthcare data engineering pipeline that
extracts, transforms, validates, and loads synthetic FHIR
healthcare data into PostgreSQL for analytics and reporting.

## Source Dataset

- Source: Synthea
- Format: FHIR JSON
- Number of files: 114
- Total data size: 483.25 MiB
- Data classification: Synthetic healthcare data

## Technology Stack

- Python
- Pandas
- NumPy
- PostgreSQL
- Power BI
- Git
- Pytest
## Source Data Discovery

The Bronze dataset was explored using a reusable Python script
that processes FHIR JSON bundles individually, aggregates
resource counts, identifies unique patient IDs, handles
file-level exceptions, and performs record count reconciliation.

| Metric | Value |
|---|---:|
| Source JSON files | 114 |
| Dataset size | 483.25 MiB |
| Total FHIR entries | 161,528 |
| Distinct resource types | 24 |
| Unique patient IDs | 112 |
| Core resource entries | 119,138 |
| Failed files | 0 |
| Unclassified entries | 0 |
| Batch reconciliation | Passed |

### Resource Inventory

The resource inventory is available in
`docs/resource_inventory.csv`.

### Execution

Process a sample of 10 files:

    python scripts/explore_json.py --limit 10

Process the complete dataset:

    python scripts/explore_json.py

## Bronze to Staging Extraction

Implemented a reusable two-pass Python extraction pipeline
to process Synthea FHIR JSON bundles.

### Extraction Features

- Recursive JSON dictionary flattening.
- JSON serialization of nested arrays.
- Dynamic schema discovery.
- Resource-based CSV generation.
- File-by-file processing.
- Source data lineage tracking.
- Exception handling.
- Independent record count reconciliation.

### Extraction Results

| Metric | Value |
|---|---:|
| Source files | 114 |
| Source entries | 161,528 |
| Staging records | 161,528 |
| Staging tables | 24 |
| Record count difference | 0 |
| Independent reconciliation | Passed |

### Execution

Extract the complete dataset:

    python scripts/json_to_table.py

Verify staging tables:

    python scripts/verify_staging.py

## Staging Data Profiling

Developed a reusable Python data profiling solution to assess
the completeness, uniqueness, cardinality and observed data
types of all staging tables.

### Profiling Results

| Metric | Value |
|---|---:|
| Tables profiled | 24 |
| Records profiled | 161,528 |
| Table columns profiled | 413 |
| Missing resource IDs | 0 |
| Duplicate resource IDs within tables | 0 |
| Mixed-type columns detected | 0 |
| Completely empty columns | 0 |

### Profiling Reports

- docs/column_profile.csv
- docs/resource_id_profile.csv
- docs/data_type_profile.csv

### Key Findings

- All resource IDs are populated and unique within their
  respective tables.
- Several fields have high missing-value percentages due to
  optional or alternative FHIR attributes.
- No mixed-type columns were detected by the profiling logic.
- Further business and FHIR validation is required.

### Execution

Profile all staging tables:

    python scripts/profile_data.py

Profile an individual resource:

    python scripts/profile_data.py --resource Patient

## Source-to-Target Mapping and Data Dictionary

Designed the target analytical data model for seven core
FHIR resource types based on source data profiling.

### Target Resources

| Resource | Source records |
| --- | ---: |
| Patient | 112 |
| Encounter | 7,548 |
| Observation | 60,184 |
| Condition | 4,017 |
| Procedure | 19,245 |
| Claim | 14,016 |
| ExplanationOfBenefit | 14,016 |
| **Total** | **119,138** |

### Design Features

- Source-to-target field mappings.
- Proposed PostgreSQL data types.
- Primary and foreign key definitions.
- Nullable and required field definitions.
- JSON array preservation.
- Source data lineage.
- Financial amount and currency handling.
- Referential integrity assessment.

### Documentation

- `docs/source_to_target_mapping.md`
- `docs/data_dictionary.md`

### Reference Assessment Results

- All tested Patient references resolved successfully.
- All tested Encounter references resolved successfully.
- All EOB Claim references resolved successfully.
- No Patient mismatches between linked Claims and EOB records.

## Day 6 - Data Quality Rules and Relational Design

**Status:** Completed

### Objectives

- Define general and resource-specific validation rules.
- Establish error and warning severity classifications.
- Validate cross-resource relationship consistency.
- Investigate financial data quality patterns.
- Create centralized validation configuration.
- Design the initial Silver layer relational model.

### Validation Results

| Validation Category | Result |
|---|---|
| Clinical relationship consistency | PASSED |
| Claim patient references | PASSED |
| EOB patient and Claim references | PASSED |
| Financial amount validation | PASSED |
| Currency completeness | PASSED |
| Financial date validation | PASSED |
| Zero-payment investigation | COMPLETED |
| Configuration syntax and loading | PASSED |
| Entity relationship design | COMPLETED |

### Key Findings

- 83,446 clinical relationships were checked successfully.
- No patient-encounter mismatches were detected.
- No unresolved clinical encounter references were detected.
- 28,032 financial resource records were profiled.
- All monetary amounts were valid finite decimal values.
- 6,468 zero-payment records were associated with
  prescription claims.
- Seven core resources were configured for Silver validation.

### Deliverables

- `docs/data_quality_rules.md`
- `config/validation_rules.json`
- `docs/entity_relationship_diagram.md`

### Next Phase

Implement reusable Python transformation and validation
functions to produce validated Silver layer datasets and
rejected records for investigation.

## Day 7 - Week 1 Review and Checkpoint

**Status:** Completed

### Activities Completed

- Verified Bronze file counts and dataset size.
- Established SHA-256 file integrity baseline.
- Re-executed FHIR exploration and extraction scripts.
- Verified independent staging reconciliation.
- Confirmed Bronze integrity after pipeline execution.
- Re-executed data profiling.
- Verified configuration compatibility.
- Reviewed source-to-target mappings and relational design.

### Deliverable

- `docs/week_1_checkpoint.md`

### Outcome

Week 1 successfully established the foundation for
Silver layer transformation and automated validation.

## Day 8 - Reusable Validation Framework

**Status:** Completed

### Objectives

- Implement reusable validation functions.
- Load centralized validation configuration.
- Standardize validation issue reporting.
- Implement error and warning handling.
- Support common resource data quality checks.

### Implemented Capabilities

- Required field validation.
- UUID and duplicate ID validation.
- Date and timestamp validation.
- Chronological validation.
- Categorical value validation.
- Integer, Boolean and decimal validation.
- Monetary amount and currency validation.
- Common resource validation.

### Integration Test Results

| Metric | Result |
|---|---:|
| Synthetic test records | 4 |
| Accepted records | 1 |
| Rejected records | 3 |
| Validation issues | 9 |
| Reconciliation | PASSED |
| Integration assertions | PASSED |

### Deliverables

- `scripts/validation_rules.py`
- `docs/validation_module.md`

### Next Phase

Transform Patient staging records into validated Silver
datasets and capture rejected records in the Verify layer.

## Day 9 - Patient Resource Transformation

**Status:** Completed

### Activities

- Implemented the Patient transformation pipeline.
- Integrated reusable validation functions.
- Extracted official Patient names.
- Extracted selected address information.
- Standardized demographic fields.
- Validated multiple-birth representations.
- Generated Silver, rejection and warning datasets.
- Performed independent record and lineage reconciliation.

### Transformation Results

| Metric | Result |
|---|---:|
| Source records | 112 |
| Accepted records | 112 |
| Rejected records | 0 |
| Warning records | 0 |
| Silver columns | 14 |
| Acceptance rate | 100% |
| Independent reconciliation | PASSED |

### Deliverables

- `scripts/transform_patients.py`
- `docs/patient_transformation.md`

### Next Phase

Encounter resource transformation and Patient
reference resolution.

## Day 10 - Encounter Resource Transformation

**Status:** Completed

### Activities

- Implemented Encounter transformation.
- Built a validated Silver Patient reference lookup.
- Resolved Patient foreign keys.
- Validated Encounter statuses and classifications.
- Validated encounter timestamps and chronology.
- Preserved nested clinical JSON arrays.
- Generated Silver, rejection and warning datasets.
- Performed independent relationship and lineage validation.

### Transformation Results

| Metric | Result |
|---|---:|
| Source records | 7,548 |
| Accepted records | 7,548 |
| Rejected records | 0 |
| Warning records | 0 |
| Matched Patient foreign keys | 7,548 |
| Orphaned Encounters | 0 |
| Patient relationship mismatches | 0 |
| Acceptance rate | 100% |
| Independent verification | PASSED |

### Deliverables

- `scripts/transform_encounters.py`
- `docs/encounter_transformation.md`

### Next Phase

Observation resource transformation, including Patient
and Encounter reference resolution and clinical
result representation.

## Day 11 - Observation Resource Transformation

**Status:** Completed

### Activities

- Implemented Observation resource transformation.
- Resolved Patient and Encounter references.
- Validated Patient-Encounter relationship consistency.
- Transformed numeric, coded and textual results.
- Normalized nested Observation components.
- Preserved exact numeric precision.
- Generated Silver, rejected and warning datasets.
- Performed independent source and relationship verification.

### Transformation Results

| Metric | Result |
|---|---:|
| Source Observations | 60,184 |
| Accepted Observations | 60,184 |
| Accepted components | 25,622 |
| Total Silver records generated | 85,806 |
| Rejected Observations | 0 |
| Validation warnings | 0 |
| Orphaned components | 0 |
| Acceptance rate | 100% |
| Independent verification | PASSED |

### Deliverables

- `scripts/transform_observations.py`
- `docs/observation_transformation.md`
- Updated source-to-target mapping
- Updated data dictionary
- Updated entity relationship diagram

### Next Phase

Continue transforming additional core FHIR resources
into validated relational Silver datasets.

## Day 12 - Condition and Procedure Transformation

**Status:** Completed

### Activities

- Implemented Condition and Procedure transformations.
- Created reusable clinical transformation functions.
- Validated Patient and Encounter foreign keys.
- Validated clinical statuses and coding structures.
- Validated clinical timestamps and chronology.
- Preserved optional clinical fields.
- Generated Silver, rejection and warning datasets.
- Performed independent source-to-target verification.

### Transformation Results

| Metric | Condition | Procedure |
|---|---:|---:|
| Source records | 4,017 | 19,245 |
| Accepted records | 4,017 | 19,245 |
| Rejected records | 0 | 0 |
| Validation errors | 0 | 0 |
| Validation warnings | 0 | 0 |
| Acceptance rate | 100% | 100% |
| Independent verification | PASSED | PASSED |

### Deliverables

- `scripts/transform_conditions.py`
- `scripts/transform_procedures.py`
- `docs/condition_transformation.md`
- `docs/procedure_transformation.md`
- Updated data dictionary
- Updated data quality rules

### Next Phase

Transform Claim and ExplanationOfBenefit resources,
including financial amounts, currencies, billing periods
and Claim relationships.

## Day 13 - Claim and ExplanationOfBenefit Transformation

**Status:** Completed

### Activities

- Implemented Claim and ExplanationOfBenefit transformations.
- Created reusable financial validation functions.
- Implemented reusable financial pipeline execution.
- Resolved Patient and Claim relationships.
- Validated billing periods and financial amounts.
- Preserved exact monetary precision.
- Preserved nested clinical and financial information.
- Generated Silver, rejected and warning datasets.
- Performed independent financial reconciliation.

### Transformation Results

| Metric | Claim | ExplanationOfBenefit |
|---|---:|---:|
| Source records | 14,016 | 14,016 |
| Accepted records | 14,016 | 14,016 |
| Rejected records | 0 | 0 |
| Validation errors | 0 | 0 |
| Validation warnings | 0 | 0 |
| Acceptance rate | 100% | 100% |
| Independent verification | PASSED | PASSED |

### Financial Reconciliation

- Total claimed charges: USD 21,882,466.81
- Exact recorded payment total: USD 17023715.88800000058655
- Claim financial variance: 0
- EOB financial variance: 0
- Zero-payment EOB records: 6,468

### Deliverables

- `scripts/transform_claims.py`
- `scripts/transform_explanation_of_benefits.py`
- `docs/claim_transformation.md`
- `docs/explanation_of_benefit_transformation.md`
- Updated data dictionary

### Silver Transformation Inventory

| Dataset | Records |
|---|---:|
| Patients | 112 |
| Encounters | 7,548 |
| Observations | 60,184 |
| Observation components | 25,622 |
| Conditions | 4,017 |
| Procedures | 19,245 |
| Claims | 14,016 |
| ExplanationOfBenefit | 14,016 |
| Total | 144,760 |

All seven core FHIR resource transformations are complete.

The Silver layer contains 119,138 source-resource records
and 25,622 derived Observation component records.

### Next Phase

Perform Week 2 reconciliation, deliberate negative
validation testing and pipeline reproducibility verification.

## Day 14 - Week 2 Reconciliation and Quality Assurance

**Status:** Completed

### Activities

- Verified Bronze source file integrity using SHA-256.
- Reconciled all 24 staging resource datasets.
- Implemented independent Silver reconciliation.
- Verified primary keys, foreign keys and source lineage.
- Performed independent financial reconciliation.
- Implemented automated regression tests using pytest.
- Verified pipeline reproducibility.

### Quality Results

| Metric | Result |
|---|---:|
| Bronze files verified | 114 |
| Staging resources | 161,528 |
| Accepted Silver resources | 119,138 |
| Derived Observation components | 25,622 |
| Total Silver records | 144,760 |
| Acceptance rate | 100% |
| Rejected records | 0 |
| Warning records | 0 |
| Orphaned references | 0 |
| Financial variance | 0 |
| Automated tests passed | 12/12 |
| Reproducibility differences | 0 |

### Deliverables

- `scripts/verify_silver.py`
- `tests/test_silver_validation.py`
- `docs/week_2_quality_report.md`

### Next Phase

Implement PostgreSQL relational database integration
and load the validated Silver datasets.

## Day 15 - Final Relational Data Model

**Status:** Completed

### Activities

- Verified PostgreSQL connectivity and schema permissions.
- Reconciled Silver schemas against the data dictionary.
- Finalized PostgreSQL data types and nullability.
- Designed primary and foreign key constraints.
- Designed composite relationship constraints.
- Established index strategy and parent-first loading order.
- Finalized the entity relationship diagram.

### Database Readiness Results

| Metric | Result |
|---|---:|
| Tables | 8 |
| Columns | 134 |
| Records assessed | 144,760 |
| Populated values verified | 2,098,618 |
| Missing mandatory values | 0 |
| Invalid typed values | 0 |
| Composite relationships verified | 97,462 |
| Composite relationship violations | 0 |
| Check constraint violations | 0 |

### Deliverables

- `docs/entity_relationship_diagram.md`
- Updated `docs/data_dictionary.md`

### Next Phase

Create PostgreSQL tables, primary keys, foreign keys,
check constraints and supporting indexes.

## Day 16 - PostgreSQL Database Schema Implementation

**Status:** Completed

### Activities

- Created eight PostgreSQL relational tables.
- Implemented primary, foreign, unique and check constraints.
- Implemented composite patient relationship constraints.
- Created supporting database indexes.
- Verified database column definitions independently.
- Verified exact key and index definitions.
- Executed database constraint enforcement tests.
- Rolled back all synthetic test records.

### Database Implementation Results

| Metric | Result |
|---|---:|
| Database tables | 8 |
| Database columns | 134 |
| Primary keys | 8 |
| Foreign keys | 11 |
| Unique constraints | 2 |
| Check constraints | 69 |
| Total constraints | 90 |
| Total indexes | 20 |
| Constraint rejection tests | 18/18 |
| Financial acceptance tests | 2/2 |
| Remaining test records | 0 |

### Deliverables

- `sql/create_tables.sql`
- `scripts/verify_database_schema.py`
- `scripts/test_database_constraints.py`
- `docs/database_schema.md`

### Next Phase

Implement reusable PostgreSQL connectivity, transactional
bulk loading and Silver-to-database reconciliation.

## Day 17 - Transactional PostgreSQL Bulk Loading

**Status:** Completed

### Activities

- Implemented reusable PostgreSQL connectivity.
- Implemented Silver data type conversion.
- Developed parameterized bulk insertion.
- Loaded eight relational tables in dependency order.
- Implemented automatic commit and rollback.
- Verified individual committed database records.
- Reconciled exact financial totals.
- Tested database and application failure rollback.

### Loading Results

| Metric | Result |
|---|---:|
| Tables loaded | 8 |
| Silver records | 144,760 |
| Database records | 144,760 |
| Matching records | 144,760 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |
| Financial variance | 0 |
| Rollback scenarios passed | 2/2 |
| Retained test records | 0 |

### Deliverables

- `scripts/database.py`
- `scripts/load.py`
- `scripts/verify_database_data.py`
- `scripts/test_database_loading.py`
- `docs/database_loading.md`

### Next Phase

Implement idempotent database loading using
PostgreSQL ON CONFLICT and upsert operations.

### Day 18: PostgreSQL Upserts and Idempotency

- Implemented transactional PostgreSQL upserts.
- Implemented primary and composite conflict key handling.
- Introduced temporary staging tables.
- Implemented insert, update, and unchanged record classification.
- Implemented NULL-safe change detection.
- Preserved existing records during partial dataset processing.
- Integrated financial reconciliation into upsert transactions.
- Passed nine upsert integration test scenarios.
- Verified idempotency across two complete upsert executions.
- Independently reconciled all 144,760 database records.
- Confirmed zero missing, unexpected, or mismatched records.

#### Execute PostgreSQL Upserts

```powershell
python -m scripts.load --execute --upsert --batch-size 500
```

#### Run Upsert Integration Tests

```powershell
python -m scripts.test_database_upserts
```

#### Results

| Metric | Result |
|---|---:|
| Tables processed | 8 |
| Records verified | 144760 |
| Duplicate records introduced | 0 |
| Data mismatches | 0 |
| Integration scenarios passed | 9 |
| Idempotency verification | PASSED |
| Financial reconciliation | PASSED |

Detailed documentation:
[PostgreSQL Upserts and Idempotency](docs/database_upserts.md)

### Day 19: Incremental Ingestion and Source File Tracking

- Created a dedicated PostgreSQL operational metadata schema.
- Implemented least-privilege source tracking permissions.
- Implemented SHA-256 source file fingerprinting.
- Implemented new, modified, unchanged, retry, and missing
  file classifications.
- Implemented processing attempt and checkpoint management.
- Implemented failed checkpoint preservation and retry logic.
- Implemented PostgreSQL advisory locking.
- Implemented live Bronze-to-Staging reconciliation.
- Integrated incremental execution with existing Silver
  transformations and transactional PostgreSQL upserts.
- Passed 30 incremental integration checks.
- Successfully registered 114 source file checkpoints.
- Verified that repeat execution skips all unchanged files.
- Independently reconciled all 144760 healthcare records.

#### Incremental File Assessment

```powershell
python -m scripts.incremental
```

#### Execute Incremental Processing

```powershell
python -m scripts.run_incremental --execute --batch-size 500
```

#### Integration Testing

```powershell
python -m scripts.test_incremental
```

#### Results

| Metric | Result |
|---|---:|
| Source files tracked | 114 |
| Successful checkpoints | 114 |
| Failed checkpoints | 0 |
| Unchanged files skipped | 114 |
| Integration checks passed | 30 |
| Staging records verified | 161528 |
| PostgreSQL records verified | 144760 |
| Incremental idempotency | PASSED |
| Financial reconciliation | PASSED |

Detailed documentation:
[Incremental Ingestion](docs/incremental_ingestion.md)

### Day 20: Pipeline Orchestration, Logging and Automation

- Implemented a centralized pipeline command-line interface.
- Implemented structured JSONL execution logging.
- Generated unique pipeline run identifiers.
- Implemented stage-level status and duration tracking.
- Implemented successful, skipped, and failed execution handling.
- Implemented non-interactive PostgreSQL authentication.
- Implemented PowerShell-based automated execution.
- Implemented sanitized failure logging and exit code propagation.
- Passed 21 orchestration tests.
- Passed 33 combined regression tests.
- Passed 30 incremental integration checks.
- Preserved all 114 successful source processing checkpoints.
- Successfully verified the existing healthcare database.

#### Centralized Pipeline Execution

```powershell
python -m scripts.pipeline --mode assess
python -m scripts.pipeline --mode execute
python -m scripts.pipeline --mode verify
```

#### Automated Pipeline Execution

```powershell
powershell.exe -NoProfile -File .\scripts\run_pipeline.ps1 -Mode execute
```

#### Orchestration Testing

```powershell
python -m pytest -v scripts/test_pipeline.py
```

#### Results

| Metric | Result |
|---|---:|
| Orchestration tests | 21 passed |
| Combined regression tests | 33 passed |
| Incremental integration checks | 30 passed |
| Source checkpoints preserved | 114 |
| Healthcare records verified | 144760 |
| Automated execution | PASSED |
| Overall verification | PASSED |

Detailed documentation:
[Pipeline Orchestration](docs/pipeline_orchestration.md)

### Day 21: End-to-End Integration Testing and Quality Assurance

- Passed 94 regression checks and integration scenarios.
- Created an isolated PostgreSQL QA database and workspace.
- Executed the complete pipeline against an empty database.
- Successfully verified all 22 processing stages.
- Independently reconciled 144760 healthcare records.
- Verified incremental idempotency in the QA environment.
- Executed a controlled invalid source failure scenario.
- Verified successful checkpoint preservation during failure.
- Recovered the failed source through incremental retry.
- Verified 160 byte-identical source and generated files
  across the existing and QA environments.
- Preserved all original healthcare records and source
  processing checkpoints.
- Completed Week 3 quality assurance.

#### Final Week 3 Results

| Metric | Result |
|---|---:|
| Healthcare tables | 8 |
| Database constraints | 90 |
| Database indexes | 20 |
| Healthcare records | 144760 |
| Regression checks | 94 passed |
| Full QA processing stages | 22 passed |
| Matching source and output files | 160 |
| Recovered source files | 1 |
| Remaining failed source files | 0 |
| Financial reconciliation | PASSED |
| Week 3 quality assurance | COMPLETED |

Detailed report:
[Week 3 Quality Assurance](docs/week_3_quality_report.md)

## Gold Layer Dimensional Modeling

The Gold layer implements a PostgreSQL fact constellation
schema for healthcare analytics and business intelligence.

### Implementation Summary

- 5 dimension tables
- 7 fact tables
- 97 columns
- 85 relational and validation constraints
- 45 indexes
- Independent Gold schema verification
- Successful Silver pipeline regression testing

The Gold layer is isolated within the `fhir_gold` schema.

All Gold tables have been created and structurally verified.
Data population will be implemented in the next development phase.

For dimensional modeling details, see
[Gold Data Model](docs/gold_data_model.md).

### Gold Transformation Results

- 31709 dimension records
- 144648 fact records
- 176357 total Gold records
- 144760 independently reconciled Silver records
- Zero missing, unexpected or mismatched records
- Exact financial reconciliation
- Identical SHA-256 table fingerprints across repeat runs

For implementation details, see
[Gold Transformation and Validation](docs/gold_transformation_and_validation.md).


### Gold CSV Export

In addition to PostgreSQL analytical tables, the pipeline
supports exporting the Gold dataset to CSV files.

Run:

    python -m scripts.export_gold

The export produces 12 CSV files containing 176357 records,
with record count validation, financial reconciliation,
SHA-256 fingerprints and an export manifest.

Generated healthcare data files are excluded from Git.

## Power BI Healthcare Analytics

The reporting layer provides three interactive Power BI pages:

- Healthcare Overview
- Clinical Analytics
- Financial Analytics

### Reporting Summary

- 12 imported Gold tables
- 176357 analytical records
- 21 active dimensional relationships
- 12 validated DAX KPI measures
- Dedicated read-only PostgreSQL reporting account
- Independent SQL dashboard reconciliation

See [Power BI Reporting](docs/power_bi_reporting.md)
for implementation and validation details.

## Automated Data Quality Testing

The pipeline includes a consolidated quality verification
workflow covering:

- Automated regression testing.
- Source and Silver data integrity.
- Gold schema and record reconciliation.
- Clinical and claim dimension accuracy.
- CSV manifest and SHA-256 verification.
- Independent CSV-to-PostgreSQL content comparison.
- Reporting account access controls.
- Financial reconciliation.

### Run Quality Verification

```powershell
powershell.exe -NoProfile -File .\scripts\run_quality_checks.ps1
```

### Validation Results

| Metric | Result |
|---|---:|
| Regression tests passed | 33 |
| Quality verification stages passed | 5/5 |
| Silver records reconciled | 144,760 |
| Gold CSV records verified | 176,357 |
| Additional Gold quality checks passed | 10 |
| Writable reporting tables | 0 |
| Overall quality status | PASSED |

See [Automated Data Quality Testing](docs/automated_data_quality_testing.md)
for detailed validation results.
## Rejected Record Reprocessing

The pipeline supports controlled reprocessing of rejected
Claim records with:

- Explicit correction requests.
- Source lineage preservation.
- Duplicate prevention.
- Financial reconciliation.
- Repeatable recovery outputs.
- Reprocessing audit reports.
- 10 automated recovery regression tests.

See [Rejected Record Reprocessing](docs/rejected_record_reprocessing.md)
for implementation details and validation results.