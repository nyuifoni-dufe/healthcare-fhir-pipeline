# Gold Layer Transformation and Validation

## 1. Overview

The Gold transformation process converts validated PostgreSQL
Silver records into analytical dimension and fact tables.

## 2. Coding Inventory

| Metric | Result |
|---|---:|
| Profiled coding records | 137100 |
| Records with multiple codings | 531 |
| Missing first codes | 0 |
| Missing first coding systems | 0 |

The first coding in each FHIR coding array is selected for
reporting. Alternative codings remain available in Silver.

## 3. Dimension Population

| Dimension | Records |
|---|---:|
| dim_patient | 112 |
| dim_date | 30925 |
| dim_encounter_type | 5 |
| dim_clinical_code | 664 |
| dim_claim_type | 3 |
| Total | 31709 |

The calendar dimension covers the complete event date range
using UTC calendar dates.

Existing dimension keys are retained during repeat execution.

## 4. Fact Population

| Fact Table | Records |
|---|---:|
| fact_encounters | 7548 |
| fact_observations | 60184 |
| fact_observation_components | 25622 |
| fact_conditions | 4017 |
| fact_procedures | 19245 |
| fact_claims | 14016 |
| fact_eob | 14016 |
| Total | 144648 |

Total Gold layer records: 176357.

## 5. Transactional Refresh

The Gold refresh executes the following stages:

1. Begin a repeatable-read transaction.
2. Acquire the Gold refresh lock.
3. Populate or update dimensions.
4. Remove the previous fact snapshot.
5. Populate all seven fact tables.
6. Execute independent data reconciliation.
7. Commit the validated Gold snapshot.

SQL errors or reconciliation failures prevent the
transaction from committing.

## 6. Transformation Techniques

- Common table expressions
- JSONB coding extraction
- Dimension surrogate key mapping
- UTC calendar date conversion
- Continuous calendar generation
- Duration and patient age calculations
- Conditional result classification
- Dimension upserts
- Transactional fact snapshot refresh

## 7. Independent Record Reconciliation

| Metric | Result |
|---|---:|
| Silver records | 144760 |
| Reconciled Gold records | 144760 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |

The reconciliation includes all seven fact tables and
the patient dimension.

Record and attribute reconciliation: PASSED.

Date dimension validation: PASSED.

## 8. Financial Reconciliation

| Measure | Silver | Gold | Variance |
|---|---:|---:|---:|
| Claim amount (USD) | 21882466.81 | 21882466.81 | 0 |
| EOB payment (USD) | 17023715.88800000058655 | 17023715.88800000058655 | 0 |

Financial reconciliation: PASSED.

## 9. Repeat-Run Content Verification

SHA-256 fingerprints are generated from the logical
contents of each Gold table before and after refreshing.

| Metric | Result |
|---|---:|
| Original Gold tables | 12 |
| Final Gold tables | 12 |
| Fingerprint differences | 0 |

Repeat-run content verification: PASSED.

## 10. Implementation Scripts

- sql/profile_gold_codings.sql
- sql/load_gold_dimensions.sql
- sql/load_gold_facts.sql
- sql/refresh_gold.sql
- sql/verify_gold_data.sql
- sql/fingerprint_gold.sql

## 11. Current Limitations

- Fact loading uses a full snapshot refresh.
- Obsolete classification dimension members are retained.
- Identity sequence advancement is not fingerprinted.
- Classification display labels require additional
  independent validation.
- Gold refresh currently runs separately from the
  centralized Silver pipeline.

## 12. Implementation Status

Gold transformation, population, reconciliation and
repeat-run content verification are complete.

The analytical dataset is ready for Power BI development.

## 13. Gold CSV Export

The Gold layer supports both PostgreSQL analytical tables
and validated CSV file exports.

PostgreSQL remains the authoritative Gold data source.

### Export Execution

    python -m scripts.export_gold

### Implementation Features

- Read-only PostgreSQL transactions
- Consistent database snapshots
- Deterministic primary key ordering
- UTF-8 CSV exports
- Header and record count validation
- Exact decimal financial reconciliation
- SHA-256 file fingerprints
- Export manifest generation

### Export Validation Results

| Metric | Result |
|---|---:|
| CSV files exported | 12 |
| Dimension records | 31709 |
| Fact records | 144648 |
| Total exported records | 176357 |
| Repeat-run fingerprint differences | 0 |
| Verified manifest files | 12 |
| Database records modified | 0 |

Overall CSV export verification: PASSED.

### Storage and Governance

Generated CSV files and the export manifest are stored
in data/gold/ and excluded from Git version control.

The CSV files represent a point-in-time snapshot and must
be regenerated after each Gold refresh.

Files are published individually after validation, with
the manifest published last. Publication of the entire
directory is not atomic.