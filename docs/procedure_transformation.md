# Procedure Resource Transformation

## 1. Overview

The Procedure transformation pipeline converts staged
FHIR Procedure resources into validated relational
Silver records.

## 2. Input Datasets

- `data/staging/Procedure.csv`
- `data/silver/patients.csv`
- `data/silver/encounters.csv`

## 3. Output Datasets

| Dataset | Records | Columns |
|---|---:|---:|
| procedures.csv | 19,245 | 15 |
| procedures_rejected.csv | 0 | 18 |
| procedures_warnings.csv | 0 | 7 |

## 4. Transformation Results

| Metric | Result |
|---|---:|
| Source records | 19,245 |
| Accepted records | 19,245 |
| Rejected records | 0 |
| Validation errors | 0 |
| Validation warnings | 0 |
| Acceptance rate | 100% |

## 5. Procedure Status Distribution

| Status | Records |
|---|---:|
| Completed | 19,245 |

Procedures entered in error are excluded from
analytical loading.

## 6. Optional Field Completeness

| Field | Populated | Missing |
|---|---:|---:|
| location_reference | 19,245 | 0 |
| location_name | 19,245 | 0 |
| reason_code | 2,118 | 17,127 |
| reason_reference | 6,877 | 12,368 |

Missing optional fields remain null.

## 7. Validation Rules

- Validate required source fields.
- Validate UUID format and uniqueness.
- Resolve Patient and Encounter references.
- Verify Patient-Encounter consistency.
- Validate Procedure statuses.
- Validate clinical coding arrays.
- Validate timezone-aware timestamps.
- Verify that end timestamps do not precede start timestamps.
- Preserve optional clinical reasons and locations.

Completed Procedures without an end timestamp
generate a warning.

## 8. Referential Integrity

| Metric | Result |
|---|---:|
| Matched Patient references | 19,245 |
| Matched Encounter references | 19,245 |
| Patient-Encounter mismatches | 0 |
| Orphaned references | 0 |
| Invalid procedure periods | 0 |

## 9. Reusable Transformation Design

The Procedure transformation reuses the following
functions from the Condition transformation module:

- `resolve_clinical_references()`
- `validate_clinical_coding()`
- `run_clinical_pipeline()`

This reduces duplicated transformation orchestration,
error handling, reconciliation and output generation logic.

## 10. Negative Validation Tests

The following deliberate validation tests passed:

- Invalid Procedure status.
- Excluded Procedure status.
- Invalid clinical coding.
- Invalid chronological period.
- Unresolved Encounter reference.
- Missing end timestamp warning.

## 11. Independent Verification

All 19,245 Silver records were independently compared
against their original staging records.

Verification covered all 15 mapped fields, including:

- Primary key uniqueness.
- Foreign key integrity.
- Source lineage.
- Clinical coding accuracy.
- Procedure reasons.
- Location information.
- Timestamp conversion.
- Clinical relationship accuracy.

All independent verification checks passed.

## 12. Execution

```powershell
python -m scripts.transform_procedures
```

## 13. Current Limitations

- Silver datasets are currently stored as CSV files.
- Location references are preserved but not resolved.
- Individual clinical reason references are preserved
  but not independently resolved.
- External clinical terminology validation has not
  been implemented.

## 14. Completion Status

Completed successfully.